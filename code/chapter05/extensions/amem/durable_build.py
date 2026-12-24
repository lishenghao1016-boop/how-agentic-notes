"""Original memory construction with explicitly bounded, recorded stage recovery.

Keeps build_memory.py's zero-retry protocol and previous runs unchanged. This
separate protocol replays only successful exact requests and allows at most two
HTTP attempts per stage, including any imported first attempt.
"""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import shutil
from urllib.parse import urlsplit

import build_memory as base
from checkpoint import restore_checkpoint, save_checkpoint
from probe import state
from protocol import sha, write
from stage_ledger import StageLedger, read, seal

EXTRA_SOURCES = ('durable_build.py', 'stage_ledger.py')


def prepare(folder, model, output_cap=4096):
    result = base.prepare(folder, model, output_cap)
    for name in EXTRA_SOURCES:
        shutil.copyfile(base.HERE / name, folder / 'source' / name)
    write(folder / 'recovery_policy.json', {
        'schema_version': 1, 'attempt_limit_per_stage': 2,
        'maximum_http_attempts': result['maximum_calls'] * 2,
        'retry_within_invocation': False, 'resume_requires_explicit_run': True,
        'sources': {n: sha(base.HERE / n) for n in EXTRA_SOURCES}})
    write(folder / 'recovery_ready.json', {'policy_sha256': sha(folder / 'recovery_policy.json')})
    return {**result, 'maximum_http_attempts': result['maximum_calls'] * 2}


def verify(folder):
    if (folder / '.running').exists() or (folder / 'importing.json').exists():
        raise ValueError('Original process or interruption must be checked first')
    plan = read(folder / 'plan.json')
    if read(folder / 'ready.json')['plan_sha256'] != sha(folder / 'plan.json'):
        raise ValueError('Frozen plan changed')
    if sha(folder / 'records.json') != plan['records_sha256']:
        raise ValueError('History changed')
    policy = read(folder / 'recovery_policy.json')
    if sha(folder / 'recovery_policy.json') != read(folder / 'recovery_ready.json')['policy_sha256']:
        raise ValueError('Recovery policy changed')
    for name, digest in {**plan['source_hashes'], **policy['sources']}.items():
        if sha(base.HERE / name) != digest or sha(folder / 'source' / name) != digest:
            raise ValueError('Implementation changed: ' + name)
    notes = sorted((folder / 'notes').iterdir()) if (folder / 'notes').exists() else []
    completed = []
    for index, note in enumerate(notes):
        if not note.is_dir() or note.name != f'{index:04d}':
            raise ValueError('Nonsequential note directory')
        commit = note / 'commit.json'
        if commit.exists():
            for name, digest in read(commit)['evidence'].items():
                path = (note / name).resolve()
                if not path.is_relative_to(note.resolve()) or sha(path) != digest:
                    raise ValueError('Committed note changed')
            completed.append(note)
        elif index != len(notes) - 1 or (note / 'checkpoint').exists():
            raise ValueError('Uncertain commit or skipped note')
    return plan, policy, completed


def import_first_failure(folder, source):
    """Narrow migration: retain the first failed note of a zero-commit old run."""
    plan, _, completed = verify(folder)
    if completed or (folder / 'notes').exists() or (source / '.running').exists():
        raise ValueError('Migration requires an empty destination and a stopped source')
    old_plan = read(source / 'plan.json')
    if read(source / 'ready.json')['plan_sha256'] != sha(source / 'plan.json'):
        raise ValueError('Source plan changed')
    for key in ('model', 'output_cap', 'records_sha256', 'environment', 'source_hashes'):
        if plan[key] != old_plan[key]:
            raise ValueError('Migration protocol differs: ' + key)
    if sha(source / 'records.json') != old_plan['records_sha256']:
        raise ValueError('Source history changed')
    for name, digest in old_plan['source_hashes'].items():
        if sha(source / 'source' / name) != digest:
            raise ValueError('Source implementation changed')
    steps = sorted((source / 'steps').iterdir())
    if len(steps) != 1 or steps[0].name != '0000':
        raise ValueError('Only the first zero-commit failed note can be imported')
    step = steps[0]
    result = read(step / 'result.json')
    if result['status'] != 'failed' or (step / 'checkpoint').exists():
        raise ValueError('Expected a retained failure without a checkpoint')
    for name, digest in read(step / 'evidence.json').items():
        path = (step / name).resolve()
        if not path.is_relative_to(step.resolve()) or sha(path) != digest:
            raise ValueError('Source failure evidence changed')
    from stage_ledger import retryable
    if not result['calls'] or not retryable(result['calls'][-1]):
        raise ValueError('Only terminal transport failures can be recovered')
    if read(step / 'input.json') != read(folder / 'records.json')[0]:
        raise ValueError('Source note input differs')
    if [e['stage'] for e in result['calls']] != ['note_analysis', 'evolution'][:len(result['calls'])]:
        raise ValueError('Source has an unexpected stage sequence')
    write(folder / 'importing.json', {'source_plan_sha256': sha(source / 'plan.json')})
    note = folder / 'notes/0000'
    note.mkdir(parents=True)
    shutil.copytree(step, folder / 'imported_failure')
    for event in result['calls']:
        source_attempt = step / event['folder']
        target = note / 'stages' / event['stage'] / '00'
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source_attempt, target)
        seal(target)
    shutil.copyfile(source / 'connection.json', folder / 'connection.json')
    write(folder / 'import.json', {'source_plan_sha256': sha(source / 'plan.json'),
        'source_evidence_sha256': sha(step / 'evidence.json'),
        'count_imported_attempts_toward_limit': True,
        'imported_calls': len(result['calls'])})
    (folder / 'importing.json').unlink()
    return {'imported_calls': len(result['calls']), 'api_calls': 0}


def execute(folder, values, max_notes=1, live=False):
    plan, policy, committed = verify(folder)
    records = read(folder / 'records.json')
    if max_notes < 1:
        raise ValueError('max-notes must be positive')
    selected = records[len(committed):len(committed) + max_notes]
    if not live or not selected:
        return {'written': len(committed), 'remaining': len(records) - len(committed),
                'maximum_new_calls_this_invocation': len(selected) * 2, 'api_calls': 0}
    if base.environment() != plan['environment'] or values.get('LLM_MODEL_ID') != plan['model']:
        raise ValueError('Model or environment differs from frozen plan')
    if not values.get('LLM_API_KEY') or not values.get('LLM_BASE_URL'):
        raise ValueError('Configure the three LLM variables')
    url = urlsplit(values['LLM_BASE_URL'])
    if url.scheme != 'https' or not url.netloc or url.username or url.password or url.query or url.fragment:
        raise ValueError('Expected HTTPS API root without credentials or query')
    endpoint = hashlib.sha256(values['LLM_BASE_URL'].rstrip('/').encode()).hexdigest()
    if (folder / 'connection.json').exists() and read(folder / 'connection.json')['endpoint_sha256'] != endpoint:
        raise ValueError('Endpoint differs from original execution')
    with (folder / '.running').open('x') as lock:
        lock.write(str(os.getpid()))
    try:
        if not (folder / 'connection.json').exists():
            write(folder / 'connection.json', {'endpoint_sha256': endpoint})
        original = base.load_original(repair_missing_re=True)
        retriever = original.SimpleEmbeddingRetriever
        original.SimpleEmbeddingRetriever = lambda model_name: retriever(str(base.HERE / 'models/all-MiniLM-L6-v2'))
        router = base.ControllerRouter()
        original.OpenAIController = lambda *a, **k: router
        system = original.AgenticMemorySystem(model_name=str(base.HERE / 'models/all-MiniLM-L6-v2'),
            llm_backend='openai', llm_model=plan['model'], api_key=values['LLM_API_KEY'])
        identity = {'plan_sha256': sha(folder / 'plan.json'),
                    'recovery_policy_sha256': sha(folder / 'recovery_policy.json')}
        if committed:
            restore_checkpoint(system, committed[-1] / 'checkpoint', identity, original.MemoryNote)
        written, new_calls, failed = len(committed), 0, None
        for record in selected:
            note = folder / 'notes' / f'{written:04d}'
            trials = note / 'trials'
            trials.mkdir(parents=True, exist_ok=True)
            existing = sorted(trials.iterdir())
            if any(p.name != f'{i:02d}' or not (p / 'result.json').exists() for i, p in enumerate(existing)):
                raise ValueError('Interrupted note execution; inspect before continuing')
            trial = trials / f'{len(existing):02d}'
            trial.mkdir()
            write(trial / 'input.json', record)
            write(trial / 'before.json', state(system))
            ledger = StageLedger(values, note / 'stages', plan['output_cap'], policy['attempt_limit_per_stage'])
            router.current = ledger
            result = {'source_id': record['source_id'], 'status': 'failed'}
            with (trial / 'stdout.txt').open('x', encoding='utf8') as log, contextlib.redirect_stdout(log):
                try:
                    identifier = system.add_note(record['content'], time=record['time'])
                    if ledger.failed or len(ledger.events) != 2:
                        raise RuntimeError('Incomplete original note protocol')
                    save_checkpoint(system, note / 'checkpoint', identity)
                    result.update(status='completed', note_id=identifier, evo_cnt=system.evo_cnt)
                except Exception as exc:
                    result['exception_type'] = type(exc).__name__
            write(trial / 'after.json', state(system))
            result.update(events=ledger.events, new_http_attempts=ledger.new_calls)
            write(trial / 'result.json', result)
            new_calls += ledger.new_calls
            if result['status'] == 'completed':
                write(note / 'commit.json', {'source_id': record['source_id'],
                    'evidence': {p.relative_to(note).as_posix(): sha(p) for p in note.rglob('*') if p.is_file()}})
                written += 1
            else:
                failed = record['source_id']
            print(json.dumps({'record': record['source_id'], 'status': result['status'],
                              'new_http_attempts': ledger.new_calls}), flush=True)
            if failed:
                break
        return {'written': written, 'remaining': len(records) - written,
                'new_http_attempts': new_calls, 'failed_record': failed,
                'construction_complete': written == len(records)}
    finally:
        (folder / '.running').unlink()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'execute', 'import-first-failure'))
    parser.add_argument('folder', type=Path)
    parser.add_argument('--source', type=Path)
    parser.add_argument('--model')
    parser.add_argument('--output-cap', type=int, default=4096)
    parser.add_argument('--max-notes', type=int, default=1)
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(base.HERE / '.env', override=False)
    values = {k: os.getenv(k, '') for k in ('LLM_MODEL_ID', 'LLM_BASE_URL', 'LLM_API_KEY')}
    if args.command == 'prepare':
        result = prepare(args.folder, args.model or values['LLM_MODEL_ID'], args.output_cap)
    elif args.command == 'import-first-failure':
        if not args.source:
            parser.error('--source is required')
        result = import_first_failure(args.folder, args.source)
    else:
        result = execute(args.folder, values, args.max_notes, args.run)
    print(json.dumps(result, ensure_ascii=False))
