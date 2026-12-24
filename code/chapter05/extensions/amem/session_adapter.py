"""Separate session protocol: exact-response replay and audited decimal-index conversion."""
import argparse
import json
import os
from pathlib import Path
import shutil

import durable_build
import prepare_session
import qa_protocol
import stage_ledger
from connection_types import canonicalize
from protocol import sha, write

base = durable_build.base
SOURCES = ('session_adapter.py', 'connection_types.py')


def prepare(folder, source):
    folder, source = Path(folder).resolve(), Path(source).resolve()
    old, _, _ = durable_build.verify(source)
    if old.get('selection', {}).get('kind') != 'complete_first_session':
        raise ValueError('Expected a retained first-session construction')
    # Verify immutable receipts before copying any successful or failed history.
    attempts = sorted((source / 'notes').glob('*/stages/*/*'))
    for attempt in attempts:
        stage_ledger.verify_attempt(attempt, base.read(attempt / 'request.json'))
    if not attempts:
        raise ValueError('No recorded requests to replay')
    prepare_session.prepare(folder, old['model'], old['output_cap'])
    memory, qa = folder / 'memory', folder / 'qa'
    if base.read(memory / 'records.json') != base.read(source / 'records.json'):
        raise ValueError('Source histories differ')
    replay = folder / 'replay'
    for attempt in attempts:
        shutil.copytree(attempt, replay / attempt.relative_to(source / 'notes'))
    policy = {'kind': 'explicit_decimal_connection_conversion',
              'source_plan_sha256': sha(source / 'plan.json'),
              'replay_sha256': {p.relative_to(replay).as_posix(): sha(p) for p in replay.rglob('*') if p.is_file()},
              'rule': 'Convert only canonical decimal strings to supplied integer neighbor indices. Keep raw responses unchanged.',
              'resampling': False}
    write(folder / 'adaptation.json', policy)
    def finalize(path, value):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf8')
    plan = base.read(memory / 'plan.json')
    plan['adaptation_sha256'] = sha(folder / 'adaptation.json')
    plan['adaptations'].append(policy['rule'])
    for name in SOURCES:
        shutil.copyfile(base.HERE / name, memory / 'source' / name)
        plan['source_hashes'][name] = sha(base.HERE / name)
    finalize(memory / 'plan.json', plan)
    finalize(memory / 'ready.json', {'plan_sha256': sha(memory / 'plan.json')})
    qplan = base.read(qa / 'plan.json')
    qplan['construction_plan_sha256'] = sha(memory / 'plan.json')
    qplan['construction_adaptation'] = policy['kind']
    for name in SOURCES:
        shutil.copyfile(base.HERE / name, qa / 'source' / name)
        qplan['source_sha256'][name] = sha(base.HERE / name)
    finalize(qa / 'plan.json', qplan)
    finalize(qa / 'ready.json', {'plan_sha256': sha(qa / 'plan.json')})
    return {'imported_attempts': len(attempts), 'api_calls': 0, 'records': plan['records'],
            'scope': 'New adapted protocol; original construction and raw responses remain unchanged.'}


def execute(folder, values, max_notes=1, live=False):
    folder = Path(folder).resolve()
    memory = folder / 'memory'
    plan, _, _ = durable_build.verify(memory)
    if sha(folder / 'adaptation.json') != plan['adaptation_sha256']:
        raise ValueError('Adaptation policy changed')
    policy = base.read(folder / 'adaptation.json')
    for name, expected in policy['replay_sha256'].items():
        path = (folder / 'replay' / name).resolve()
        if not path.is_relative_to((folder / 'replay').resolve()) or sha(path) != expected:
            raise ValueError('Replay evidence changed')
    original_check = stage_ledger.check_response
    original_ledger = durable_build.StageLedger

    def converted_response(attempt, schema):
        if 'should_evolve' not in schema['json_schema']['schema']['properties']:
            return original_check(attempt, schema)
        request = base.read(attempt / 'request.json')
        content = base.read(attempt / 'response.json')['choices'][0]['content']
        # Parsing and other schema errors still stop; no invented defaults or content repairs.
        converted, changes = canonicalize(json.loads(content), schema['json_schema']['schema'], request['messages'][-1]['content'])
        target = attempt.parents[2] / 'normalizations' / attempt.parent.name / attempt.name / 'conversion.json'
        record = {'raw_response_sha256': sha(attempt / 'response.json'), 'changes': changes, 'value': converted}
        if target.exists():
            if base.read(target) != record:
                raise ValueError('Normalization record changed')
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            write(target, record)
        return json.dumps(converted, ensure_ascii=False)

    class ReplayLedger(original_ledger):
        def __init__(self, values, stages, output_cap, attempt_limit=2):
            imported = folder / 'replay' / stages.parent.name / 'stages'
            if imported.exists() and not stages.exists():
                shutil.copytree(imported, stages)
            super().__init__(values, stages, output_cap, attempt_limit)

    stage_ledger.check_response = converted_response
    durable_build.StageLedger = ReplayLedger
    try:
        return durable_build.execute(memory, values, max_notes=max_notes, live=live)
    finally:
        stage_ledger.check_response = original_check
        durable_build.StageLedger = original_ledger


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'execute'))
    parser.add_argument('folder', type=Path)
    parser.add_argument('--source', type=Path)
    parser.add_argument('--max-notes', type=int, default=1)
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    if args.command == 'prepare':
        if args.source is None:
            parser.error('--source is required')
        result = prepare(args.folder, args.source)
    else:
        from dotenv import load_dotenv
        load_dotenv(base.HERE / '.env', override=False)
        values = {k: os.getenv(k, '') for k in ('LLM_MODEL_ID', 'LLM_BASE_URL', 'LLM_API_KEY')}
        result = execute(args.folder, values, args.max_notes, args.run)
    print(json.dumps(result, ensure_ascii=False))
