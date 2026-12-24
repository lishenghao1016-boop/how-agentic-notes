"""Replay exact topic responses with explicit literal neighbor-index conversion."""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import shutil

import nonthinking_adapter as base
from connection_types import canonicalize as decimal_indices
from protocol import sha, write

SOURCE = Path(__file__).name
RULE = 'Accept a canonical decimal integer or exact memory index:N referring to a supplied neighbor; no content repair or resampling.'


def canonicalize(value, schema, prompt):
    converted = deepcopy(value)
    originals = {}
    for i, index in enumerate(converted.get('suggested_connections', [])):
        if isinstance(index, str) and re.fullmatch(r'memory index:(0|[1-9][0-9]*)', index):
            originals[f'suggested_connections/{i}'] = index
            converted['suggested_connections'][i] = index.split(':')[1]
    result, changes = decimal_indices(converted, schema, prompt)
    for change in changes:
        change['before'] = originals.get(change['path'], change['before'])
    return result, changes


def prepare(folder, source):
    folder, source = Path(folder).resolve(), Path(source).resolve()
    base.verify(source)
    old, _, _ = base.base.session_adapter.durable_build.verify(source / 'memory')
    if old.get('selection', {}).get('kind') != 'complete_pet_app_topic':
        raise ValueError('Expected the fixed six-turn topic')
    attempts = sorted((source / 'memory/notes').glob('*/stages/*/*'))
    for attempt in attempts:
        base.base.stage_ledger.verify_attempt(attempt, base.base.prepare_topic.base.read(attempt / 'request.json'))
    base.prepare(folder, old['model'], old['output_cap'])
    if (folder/'memory/records.json').read_bytes() != (source/'memory/records.json').read_bytes():
        raise ValueError('Source histories differ')
    for attempt in attempts:
        shutil.copytree(attempt, folder/'replay'/attempt.relative_to(source/'memory/notes'))
    policy = base.base.prepare_topic.base.read(folder/'adaptation.json')
    policy.update(kind='explicit_literal_neighbor_index_conversion', rule=RULE,
                  source_plan_sha256=sha(source/'memory/plan.json'),
                  replay_sha256={p.relative_to(folder/'replay').as_posix():sha(p)
                                 for p in (folder/'replay').rglob('*') if p.is_file()})
    (folder/'adaptation.json').write_text(json.dumps(policy, indent=2), encoding='utf8')
    for part in ('memory', 'qa'):
        path = folder/part/'plan.json'
        plan = base.base.prepare_topic.base.read(path)
        field = 'source_hashes' if part == 'memory' else 'source_sha256'
        shutil.copyfile(base.base.HERE/SOURCE, folder/part/'source'/SOURCE)
        plan[field][SOURCE] = sha(base.base.HERE/SOURCE)
        if part == 'memory':
            plan['adaptation_sha256'] = sha(folder/'adaptation.json')
            plan['adaptations'].append(RULE)
        else:
            plan['construction_plan_sha256'] = sha(folder/'memory/plan.json')
            plan['construction_adaptation'] = policy['kind']
        path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf8')
        (folder/part/'ready.json').write_text(json.dumps({'plan_sha256':sha(path)}), encoding='utf8')
    return {'imported_attempts':len(attempts), 'new_api_calls':0, 'rule':RULE}


def verify(folder):
    folder = base.verify(folder)
    policy = base.base.prepare_topic.base.read(folder/'adaptation.json')
    if policy['kind'] != 'explicit_literal_neighbor_index_conversion' or policy['rule'] != RULE:
        raise ValueError('Literal conversion policy differs')
    for part in ('memory','qa'):
        plan = base.base.prepare_topic.base.read(folder/part/'plan.json')
        field = 'source_hashes' if part == 'memory' else 'source_sha256'
        if plan[field].get(SOURCE) != sha(base.base.HERE/SOURCE) or sha(folder/part/'source'/SOURCE) != sha(base.base.HERE/SOURCE):
            raise ValueError('Literal converter differs from frozen implementation')
    return folder


def execute(folder, values, live=False):
    folder = verify(folder)
    original = base.base.session_adapter.canonicalize
    base.base.session_adapter.canonicalize = canonicalize
    try:
        return base.execute(folder, values, live=live)
    finally:
        base.base.session_adapter.canonicalize = original


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'execute', 'bind', 'answer'))
    parser.add_argument('folder', type=Path)
    parser.add_argument('--source', type=Path)
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(base.base.HERE/'.env', override=False)
    values = {k:os.getenv(k,'') for k in ('LLM_MODEL_ID','LLM_API_KEY','LLM_BASE_URL')}
    if args.command == 'prepare':
        if args.source is None:
            parser.error('--source is required')
        result = prepare(args.folder,args.source)
    elif args.command == 'execute':
        result = execute(args.folder,values,args.run)
    elif args.command == 'bind':
        result = base.bind(verify(args.folder))
    else:
        result = base.answer(verify(args.folder),values,args.run)
    print(json.dumps(result,ensure_ascii=False))
