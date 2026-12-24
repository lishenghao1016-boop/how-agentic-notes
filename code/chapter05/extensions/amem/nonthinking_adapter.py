"""Explicit non-thinking condition for the six-turn JSON-output experiment."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import shutil

import json_output_adapter as base
from protocol import sha, write

SOURCE = Path(__file__).name
POLICY = {'thinking': {'type': 'disabled'},
          'scope': 'Separate non-thinking condition; same six turns, question, prompts and local schemas.',
          'fallback': False}


def prepare(folder, model, output_cap=8192):
    folder = Path(folder).resolve()
    summary = base.prepare(folder, model, output_cap)
    write(folder / 'inference_protocol.json', POLICY)
    for part in ('memory', 'qa'):
        path = folder / part / 'plan.json'
        plan = base.prepare_topic.base.read(path)
        plan['inference_protocol_sha256'] = sha(folder / 'inference_protocol.json')
        shutil.copy2(base.HERE / SOURCE, folder / part / 'source' / SOURCE)
        field = 'source_hashes' if part == 'memory' else 'source_sha256'
        plan[field][SOURCE] = sha(base.HERE / SOURCE)
        if part == 'memory':
            plan['adaptations'].append(POLICY['scope'])
        else:
            plan['construction_plan_sha256'] = sha(folder / 'memory/plan.json')
        path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf8')
        (folder / part / 'ready.json').write_text(json.dumps({'plan_sha256': sha(path)}), encoding='utf8')
    return {**summary, 'inference_protocol': POLICY}


def verify(folder):
    folder = base.verify(folder)
    if base.prepare_topic.base.read(folder / 'inference_protocol.json') != POLICY:
        raise ValueError('Inference policy differs')
    for part in ('memory', 'qa'):
        plan = base.prepare_topic.base.read(folder / part / 'plan.json')
        field = 'source_hashes' if part == 'memory' else 'source_sha256'
        if plan.get('inference_protocol_sha256') != sha(folder / 'inference_protocol.json'):
            raise ValueError('Inference policy is not bound to both plans')
        if plan[field].get(SOURCE) != sha(base.HERE / SOURCE) or sha(folder / part / 'source' / SOURCE) != sha(base.HERE / SOURCE):
            raise ValueError('Inference adapter differs from frozen implementation')
    return folder


@contextlib.contextmanager
def installed():
    with base.installed():
        original_request, original_call = base.stage_ledger.request_for, base.qa_run.call
        def request(*args, **kwargs):
            return {**original_request(*args, **kwargs), 'thinking': POLICY['thinking'].copy()}
        def call(body, values, folder):
            return original_call({**body, 'thinking': POLICY['thinking'].copy()}, values, folder)
        base.stage_ledger.request_for, base.qa_run.call = request, call
        try:
            yield
        finally:
            base.stage_ledger.request_for, base.qa_run.call = original_request, original_call


def execute(folder, values, max_notes=6, live=False):
    folder = verify(folder)
    with installed():
        return base.session_adapter.execute(folder, values, max_notes, live)


def bind(folder):
    return base.bind(verify(folder))


def answer(folder, values, live=False):
    folder = verify(folder)
    with installed():
        return base.qa_run.execute(folder / 'qa', values, limit=1, live=live)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'execute', 'bind', 'answer'))
    parser.add_argument('folder', type=Path)
    parser.add_argument('--model')
    parser.add_argument('--output-cap', type=int, default=8192)
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(base.HERE / '.env', override=False)
    values = {k: os.getenv(k, '') for k in ('LLM_MODEL_ID', 'LLM_API_KEY', 'LLM_BASE_URL')}
    if args.command == 'prepare':
        if not args.model:
            parser.error('--model is required')
        result = prepare(args.folder, args.model, args.output_cap)
    elif args.command == 'execute':
        result = execute(args.folder, values, live=args.run)
    elif args.command == 'bind':
        result = bind(args.folder)
    else:
        result = answer(args.folder, values, live=args.run)
    print(json.dumps(result, ensure_ascii=False))
