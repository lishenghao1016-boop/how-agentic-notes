"""Run the original query/retrieval/answer path over a frozen complete memory."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from checkpoint import restore_checkpoint
from original_qa import answer_from_memory
import qa_protocol as protocol
from protocol import sha, write
from transport import call


class Recorder:
    def __init__(self, folder, values, cap):
        self.folder, self.values, self.cap = folder, values, cap
        self.called = False

    def get_completion(self, prompt, response_format, temperature=0.7):
        if self.called:
            raise RuntimeError('Each original stage permits one HTTP attempt')
        self.called = True
        request = {'model': self.values['LLM_MODEL_ID'], 'messages': [
            {'role': 'system', 'content': 'You must respond with a JSON object.'},
            {'role': 'user', 'content': prompt}], 'response_format': response_format,
            'temperature': temperature, 'max_tokens': self.cap}
        result = call(request, self.values, self.folder)
        if result['status'] != 'completed':
            raise RuntimeError('Incomplete model response; retained without retry')
        # Preserve original query fallback. Schema compliance is diagnosed after
        # generation; a format defect must not silently cause a new sample.
        return protocol.read(self.folder / 'response.json')['choices'][0]['content']


def load_memory(folder, bound):
    original = protocol.base.load_original(repair_missing_re=True)
    system = original.AgenticMemorySystem.__new__(original.AgenticMemorySystem)
    system.retriever = original.SimpleEmbeddingRetriever(str(protocol.HERE / 'models/all-MiniLM-L6-v2'))
    system.memories = {}
    restore_checkpoint(system, folder / 'memory', bound['identity'], original.MemoryNote)
    return system


def run_question(system, question, folder, values, plan):
    folder.mkdir(parents=True, exist_ok=False)
    write(folder / 'question.json', question)
    query = Recorder(folder / 'query', values, plan['output_cap'])
    answer = Recorder(folder / 'answer', values, plan['output_cap'])
    def retrieve(text, k):
        context = system.find_related_memories_raw(text, k=k)
        write(folder / 'retrieval.json', {'query': text, 'k': k, 'raw_context': context})
        return context
    proxy = SimpleNamespace(memories=system.memories, find_related_memories_raw=retrieve)
    result = {'status': 'failed'}
    with (folder / 'stdout.txt').open('x', encoding='utf8') as stream, contextlib.redirect_stdout(stream):
        try:
            response, prompt, context = answer_from_memory(proxy, question['question'], question['category'],
                query, answer, retrieve_k=plan['retrieve_k'])
            write(folder / 'answer_text.json', {'response': response, 'prompt': prompt, 'raw_context': context})
            result['status'] = 'completed'
            try:
                value = json.loads(response)
                result['format_valid'] = isinstance(value, dict) and set(value) == {'answer'} and isinstance(value['answer'], str)
                if result['format_valid']:
                    result['answer'] = value['answer']
            except (ValueError, TypeError):
                result['format_valid'] = False
        except Exception as exc:
            result['exception_type'] = type(exc).__name__
    result['http_attempts'] = int(query.called) + int(answer.called)
    write(folder / 'result.json', result)
    write(folder / 'evidence.json', {p.relative_to(folder).as_posix(): sha(p)
        for p in folder.rglob('*') if p.is_file()})
    return result


def jobs(folder, plan):
    questions = protocol.read(folder / 'questions.json')
    return [(f"{question['id']}-r{repeat}", question) for repeat in range(1, plan['repeats']+1)
            for question in questions]


def execute(folder, values, limit=1, live=False):
    plan = protocol.verify(folder)
    if type(limit) is not int or limit < 1:
        raise ValueError('Provide a positive question limit')
    if (folder / '.running').exists():
        raise ValueError('Inspect the original running process or interrupted execution')
    pending = []
    for identifier, question in jobs(folder, plan):
        target = folder / 'answers' / identifier
        if not target.exists():
            pending.append((target, question))
        elif not (target / 'evidence.json').exists():
            raise ValueError('Uncertain interrupted question; inspect before continuing')
        else:
            for name, digest in protocol.read(target / 'evidence.json').items():
                path = (target / name).resolve()
                if not path.is_relative_to(target.resolve()) or sha(path) != digest:
                    raise ValueError('Previous question evidence changed')
    if not live or not pending:
        return {'pending_questions': len(pending), 'maximum_new_http_calls': min(limit, len(pending))*2,
                'memory_bound': (folder / 'bound.json').exists(), 'api_calls': 0}
    bound = protocol.verify_bound(folder)  # Before loading the model or making any request.
    if protocol.base.environment() != plan['environment'] or values.get('LLM_MODEL_ID') != plan['model']:
        raise ValueError('Model or environment differs from the frozen plan')
    url = urlsplit(values.get('LLM_BASE_URL', ''))
    if not values.get('LLM_API_KEY') or url.scheme != 'https' or not url.netloc or url.username or url.password or url.query or url.fragment:
        raise ValueError('Configure a key and HTTPS API root without credentials or query')
    endpoint = hashlib.sha256(values['LLM_BASE_URL'].rstrip('/').encode()).hexdigest()
    connection = folder / 'connection.json'
    if connection.exists() and protocol.read(connection)['endpoint_sha256'] != endpoint:
        raise ValueError('Endpoint differs from the first execution')
    with (folder / '.running').open('x') as lock:
        lock.write(str(os.getpid()))
    attempted = 0
    try:
        if not connection.exists():
            write(connection, {'endpoint_sha256': endpoint})
        system = load_memory(folder, bound)
        for target, question in pending[:limit]:
            result = run_question(system, question, target, values, plan)
            attempted += 1
            print(json.dumps({'question': target.name, **result}), flush=True)
            if result['status'] != 'completed':
                break
        protocol.verify_bound(folder)
        return {'new_question_attempts': attempted, 'pending_questions': len(pending)-attempted}
    finally:
        (folder / '.running').unlink()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'bind', 'execute'))
    parser.add_argument('folder', type=Path)
    parser.add_argument('--construction', type=Path)
    parser.add_argument('--model')
    parser.add_argument('--output-cap', type=int, default=8192)
    parser.add_argument('--repeats', type=int, default=2)
    parser.add_argument('--retrieve-k', type=int, default=10)
    parser.add_argument('--limit', type=int, default=1)
    parser.add_argument('--run', action='store_true')
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(protocol.HERE / '.env', override=False)
    values = {k: os.getenv(k, '') for k in ('LLM_MODEL_ID', 'LLM_BASE_URL', 'LLM_API_KEY')}
    if args.command == 'prepare':
        if args.construction is None:
            parser.error('--construction is required')
        result = protocol.prepare(args.folder, args.construction, args.model or values['LLM_MODEL_ID'],
                                  args.output_cap, args.repeats, args.retrieve_k)
    elif args.command == 'bind':
        result = protocol.bind(args.folder)
    else:
        result = execute(args.folder, values, args.limit, args.run)
    print(json.dumps(result, ensure_ascii=False))
