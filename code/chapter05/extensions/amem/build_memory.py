"""Build the pinned original memory system over one complete development history.

This entry runs the construction stage, not paper QA or a quality evaluation.
Successful note boundaries can resume; a failed or interrupted note cannot.
"""
import argparse
import contextlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
from urllib.request import urlopen

from checkpoint import restore_checkpoint, save_checkpoint
from prepare_assets import HERE, prepare as verify_assets
from probe import RecordingController, state
from protocol import sha, write
from runtime import load_original

SOURCE_SHA = '79fa87e90f04081343b8c8debecb80a9a6842b76a7aa537dc9fdf651ea698ff4'
SOURCE_URL = ('https://raw.githubusercontent.com/snap-research/locomo/'
              '3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376/data/locomo10.json')
SOURCES = ('build_memory.py', 'checkpoint.py', 'probe.py', 'runtime.py',
           'transport.py', 'protocol.py', 'prepare_assets.py', 'assets.lock.json',
           'pyproject.toml', 'uv.lock', 'requirements.txt',
           'upstream/A-mem/memory_layer.py', 'upstream/A-mem/load_dataset.py')


class ControllerRouter:
    """Let the original system use the current note's bounded recorder."""
    current = None

    def get_completion(self, *args, **kwargs):
        if self.current is None:
            raise RuntimeError('No active note recorder')
        return self.current.get_completion(*args, **kwargs)


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def environment():
    return {'python': sys.version.split()[0], 'packages': {
        name: importlib.metadata.version(name) for name in
        ('numpy', 'sentence-transformers', 'torch', 'transformers', 'httpx', 'jsonschema')}}


def original_loader():
    spec = importlib.util.spec_from_file_location(
        'amem_pinned_dataset', HERE / 'upstream/A-mem/load_dataset.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their defining module.
    spec.loader.exec_module(module)
    return module


def prepare(folder, model, output_cap=4096):
    folder = folder.resolve()
    if not folder.is_relative_to((HERE / 'work').resolve()):
        raise ValueError('Use a new directory below work/')
    if not model or output_cap < 1:
        raise ValueError('Provide an explicit model and positive output cap')
    verify_assets()
    source = HERE.parent / 'data/raw/locomo10.json'
    if source.exists():
        payload = source.read_bytes()
    else:
        with urlopen(SOURCE_URL, timeout=60) as response:
            payload = response.read()
    import hashlib
    if hashlib.sha256(payload).hexdigest() != SOURCE_SHA:
        raise ValueError('Public dataset checksum differs')
    sample = json.loads(payload)[6]  # Existing development split, not held-out data.
    conversation = original_loader().parse_conversation(sample['conversation'])
    records = []
    for session in conversation.sessions.values():
        for turn in session.turns:
            records.append({'source_id': turn.dia_id, 'time': session.date_time,
                            'content': 'Speaker ' + turn.speaker + 'says : ' + turn.text})
    if len({r['source_id'] for r in records}) != len(records) or not records:
        raise ValueError('History must contain unique source records')
    folder.mkdir(parents=True, exist_ok=False)
    for name in SOURCES:
        target = folder / 'source' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HERE / name, target)
    write(folder / 'records.json', records)
    plan = {'stage': 'original_memory_construction', 'sample_id': sample['sample_id'],
            'source_index': 6, 'split': 'development', 'source_url': SOURCE_URL,
            'source_sha256': SOURCE_SHA, 'records': len(records),
            'sessions': len(conversation.sessions), 'model': model,
            'output_cap': output_cap, 'original_output_cap': 1000,
            'maximum_calls': 2 * len(records), 'automatic_retries': 0,
            'environment': environment(), 'records_sha256': sha(folder / 'records.json'),
            'source_hashes': {name: sha(HERE / name) for name in SOURCES},
            'adaptations': ['Supply the missing re import at runtime.',
                'Recorded HTTP controller preserves original prompts, schemas and temperature.',
                'Explicit output cap; original default is 1000.',
                'Use the pinned local embedding model also during consolidation.',
                'Checkpoint complete state after each successful note; stop on any failed note.'],
            'scope': 'Full development-history construction. Questions and labels are absent; '
                     'query rewriting and answer evaluation are separate, not yet run.'}
    write(folder / 'plan.json', plan)
    write(folder / 'ready.json', {'plan_sha256': sha(folder / 'plan.json')})
    return {'records': len(records), 'maximum_calls': plan['maximum_calls'], 'api_calls': 0}


def verify(folder):
    if (folder / '.running').exists():
        raise ValueError('Run is active or interrupted; inspect the original process')
    if read(folder / 'ready.json')['plan_sha256'] != sha(folder / 'plan.json'):
        raise ValueError('Frozen plan changed')
    plan = read(folder / 'plan.json')
    if plan['records_sha256'] != sha(folder / 'records.json'):
        raise ValueError('Frozen history changed')
    for name, digest in plan['source_hashes'].items():
        if sha(HERE / name) != digest or sha(folder / 'source' / name) != digest:
            raise ValueError('Frozen implementation changed: ' + name)
    steps = sorted((folder / 'steps').glob('*')) if (folder / 'steps').exists() else []
    for index, step in enumerate(steps):
        if step.name != f'{index:04d}' or not (step / 'result.json').exists():
            raise ValueError('Interrupted or nonsequential note; do not resubmit')
        result = read(step / 'result.json')
        if result['status'] != 'completed':
            raise ValueError('Failed note retained; no automatic retry or skipped record')
        for name, digest in read(step / 'evidence.json').items():
            if sha(step / name) != digest:
                raise ValueError('Saved note evidence changed')
    return plan, steps


def execute(folder, values, max_notes=1, live=False):
    plan, steps = verify(folder)
    records = read(folder / 'records.json')
    if max_notes < 1:
        raise ValueError('max-notes must be positive')
    selected = records[len(steps):len(steps) + max_notes]
    if not live:
        return {'written': len(steps), 'remaining': len(records) - len(steps),
                'maximum_new_calls': 2 * len(selected), 'api_calls': 0}
    if not selected:
        return {'written': len(steps), 'remaining': 0, 'api_calls': 0}
    if environment() != plan['environment']:
        raise ValueError('Runtime differs from prepared environment')
    if not all(values.get(k) for k in ('LLM_MODEL_ID', 'LLM_API_KEY', 'LLM_BASE_URL')):
        raise ValueError('Configure the three LLM environment variables')
    if values['LLM_MODEL_ID'] != plan['model']:
        raise ValueError('Model differs from frozen plan')
    from urllib.parse import urlsplit
    import hashlib
    url = urlsplit(values['LLM_BASE_URL'])
    if url.scheme != 'https' or not url.netloc or url.username or url.password or url.query or url.fragment:
        raise ValueError('Expected HTTPS API root without credentials, query or fragment')
    endpoint = hashlib.sha256(values['LLM_BASE_URL'].rstrip('/').encode()).hexdigest()
    connection = folder / 'connection.json'
    if connection.exists() and read(connection)['endpoint_sha256'] != endpoint:
        raise ValueError('Endpoint differs from first execution')
    with (folder / '.running').open('x') as stream:
        stream.write(str(os.getpid()))
    try:
        if not connection.exists():
            write(connection, {'endpoint_sha256': endpoint})
        original = load_original(repair_missing_re=True)
        retriever_type = original.SimpleEmbeddingRetriever
        original.SimpleEmbeddingRetriever = lambda model_name: retriever_type(
            str(HERE / 'models/all-MiniLM-L6-v2'))
        router = ControllerRouter()
        original.OpenAIController = lambda *a, **k: router
        system = original.AgenticMemorySystem(
            model_name=str(HERE / 'models/all-MiniLM-L6-v2'), llm_backend='openai',
            llm_model=plan['model'], api_key=values['LLM_API_KEY'])
        identity = {'plan_sha256': sha(folder / 'plan.json')}
        if steps:
            restore_checkpoint(system, steps[-1] / 'checkpoint', identity, original.MemoryNote)
        written, calls, failure = len(steps), 0, None
        for record in selected:
            step = folder / 'steps' / f'{written:04d}'
            step.mkdir(parents=True, exist_ok=False)
            write(step / 'input.json', record)
            write(step / 'before.json', state(system))
            controller = RecordingController(values, step, limit=2, output_cap=plan['output_cap'])
            router.current = controller
            result = {'source_id': record['source_id'], 'status': 'failed'}
            with (step / 'stdout.txt').open('x', encoding='utf8') as log, contextlib.redirect_stdout(log):
                try:
                    identifier = system.add_note(record['content'], time=record['time'])
                    if controller.failed or len(controller.calls) != 2:
                        raise RuntimeError('Incomplete note protocol; do not commit fallback metadata')
                    save_checkpoint(system, step / 'checkpoint', identity)
                    result.update(status='completed', note_id=identifier,
                                  note_count=len(system.memories), evo_cnt=system.evo_cnt)
                except Exception as exc:
                    result['exception_type'] = type(exc).__name__
            write(step / 'after.json', state(system))
            result['calls'] = controller.calls
            calls += len(controller.calls)
            write(step / 'result.json', result)
            write(step / 'evidence.json', {p.relative_to(step).as_posix(): sha(p)
                  for p in step.rglob('*') if p.is_file()})
            print(json.dumps({'record': record['source_id'], 'status': result['status']}), flush=True)
            if result['status'] != 'completed':
                failure = record['source_id']
                break
            written += 1
        return {'written': written, 'remaining': len(records) - written,
                'new_api_calls': calls, 'failed_record': failure,
                'construction_complete': written == len(records)}
    finally:
        (folder / '.running').unlink()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'execute'))
    parser.add_argument('folder', type=Path)
    parser.add_argument('--model')
    parser.add_argument('--output-cap', type=int, default=4096)
    parser.add_argument('--max-notes', type=int, default=1)
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(HERE / '.env', override=False)
    values = {k: os.getenv(k, '') for k in ('LLM_MODEL_ID', 'LLM_BASE_URL', 'LLM_API_KEY')}
    result = (prepare(args.folder, args.model or values['LLM_MODEL_ID'], args.output_cap)
              if args.command == 'prepare' else execute(args.folder, values, args.max_notes, args.run))
    print(json.dumps(result, ensure_ascii=False))
