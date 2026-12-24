"""Explicit JSON-mode protocol; preserve local schemas and all old plans."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import shutil

import prepare_topic
import session_adapter
import stage_ledger
import qa_protocol
import qa_run
from protocol import sha, write

HERE = prepare_topic.base.HERE
SOURCE = Path(__file__).name
POLICY = {'response_format': {'type': 'json_object'},
          'memory_validation': 'Original local JSON Schema remains mandatory before commit.',
          'qa_validation': 'Original query parsing/fallback and answer format diagnostics unchanged.',
          'scope': 'Explicit JSON output transport adaptation, not server-enforced schema or original protocol.',
          'retry_fallback': False}


def prepare(folder, model, output_cap=8192):
    folder = Path(folder).resolve()
    summary = prepare_topic.prepare(folder, model, output_cap)
    write(folder / 'output_protocol.json', POLICY)
    for part in ('memory', 'qa'):
        plan_path = folder / part / 'plan.json'
        plan = prepare_topic.base.read(plan_path)
        plan['response_protocol_sha256'] = sha(folder / 'output_protocol.json')
        target = folder / part / 'source' / SOURCE
        shutil.copy2(HERE / SOURCE, target)
        field = 'source_hashes' if part == 'memory' else 'source_sha256'
        plan[field][SOURCE] = sha(HERE / SOURCE)
        if part == 'memory':
            plan['adaptations'].append(POLICY['scope'])
        else:
            plan['construction_plan_sha256'] = sha(folder / 'memory/plan.json')
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf8')
        (folder / part / 'ready.json').write_text(json.dumps({'plan_sha256': sha(plan_path)}), encoding='utf8')
    return {**summary, 'response_protocol': POLICY}


def verify(folder):
    folder = Path(folder).resolve()
    if prepare_topic.base.read(folder / 'output_protocol.json') != POLICY:
        raise ValueError('Output policy differs')
    digest = sha(folder / 'output_protocol.json')
    for part in ('memory', 'qa'):
        plan = prepare_topic.base.read(folder / part / 'plan.json')
        if plan.get('response_protocol_sha256') != digest:
            raise ValueError('Output policy is not bound to both plans')
        field = 'source_hashes' if part == 'memory' else 'source_sha256'
        if plan[field].get(SOURCE) != sha(HERE / SOURCE) or sha(folder / part / 'source' / SOURCE) != sha(HERE / SOURCE):
            raise ValueError('Output adapter differs from frozen implementation')
    return folder


@contextlib.contextmanager
def installed():
    original_request = stage_ledger.request_for
    original_recorder = qa_run.Recorder

    def request(values, prompt, schema, temperature, output_cap):
        body = original_request(values, prompt, schema, temperature, output_cap)
        body['response_format'] = {'type': 'json_object'}
        return body

    class Recorder(original_recorder):
        def get_completion(self, prompt, response_format, temperature=0.7):
            if self.called:
                raise RuntimeError('Each original stage permits one HTTP attempt')
            self.called = True
            body = request(self.values, prompt, response_format, temperature, self.cap)
            result = qa_run.call(body, self.values, self.folder)
            if result['status'] != 'completed':
                raise RuntimeError('Incomplete model response; retained without retry')
            return qa_protocol.read(self.folder / 'response.json')['choices'][0]['content']

    stage_ledger.request_for = request
    qa_run.Recorder = Recorder
    try:
        yield
    finally:
        stage_ledger.request_for = original_request
        qa_run.Recorder = original_recorder


def execute(folder, values, max_notes=6, live=False):
    folder = verify(folder)
    with installed():
        return session_adapter.execute(folder, values, max_notes, live)


def bind(folder):
    folder = verify(folder)
    return qa_protocol.bind(folder / 'qa')


def answer(folder, values, live=False):
    folder = verify(folder)
    with installed():
        return qa_run.execute(folder / 'qa', values, limit=1, live=live)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'execute', 'bind', 'answer'))
    parser.add_argument('folder', type=Path)
    parser.add_argument('--model')
    parser.add_argument('--output-cap', type=int, default=8192)
    parser.add_argument('--max-notes', type=int, default=6)
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(HERE / '.env', override=False)
    values = {k: os.getenv(k, '') for k in ('LLM_MODEL_ID', 'LLM_API_KEY', 'LLM_BASE_URL')}
    if args.command == 'prepare':
        if not args.model:
            parser.error('--model is required')
        result = prepare(args.folder, args.model, args.output_cap)
    elif args.command == 'execute':
        result = execute(args.folder, values, args.max_notes, args.run)
    elif args.command == 'bind':
        result = bind(args.folder)
    else:
        result = answer(args.folder, values, args.run)
    print(json.dumps(result, ensure_ascii=False))
