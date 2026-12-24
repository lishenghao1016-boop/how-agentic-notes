"""Append-only model stages with exact-request replay and bounded recovery.

One invocation sends at most one new request per stage. A later invocation may
recover a terminal transport failure, within the frozen total attempt limit.
"""
import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator

from protocol import sha, write
from transport import call


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def request_for(values, prompt, schema, temperature, output_cap):
    return {'model': values['LLM_MODEL_ID'], 'messages': [
        {'role': 'system', 'content': 'You must respond with a JSON object.'},
        {'role': 'user', 'content': prompt}], 'response_format': schema,
        'temperature': temperature, 'max_tokens': output_cap}


def check_response(attempt, schema):
    response = read(attempt / 'response.json')
    content = response['choices'][0]['content']
    cleaned = re.sub(r'^```json\s*|\s*```$', '', content, flags=re.MULTILINE).strip()
    parsed = json.loads(cleaned)
    Draft202012Validator(schema['json_schema']['schema']).validate(parsed)
    return content


def seal(attempt):
    """Seal completed local recording, excluding the seal itself."""
    write(attempt / 'evidence.json', {p.name: sha(p) for p in attempt.iterdir()
          if p.is_file() and p.name != 'evidence.json'})


def verify_attempt(attempt, request):
    for name, digest in read(attempt / 'evidence.json').items():
        if Path(name).name != name or sha(attempt / name) != digest:
            raise ValueError('Stage evidence changed')
    if read(attempt / 'request.json') != request:
        raise ValueError('Refuse to replay a different request')
    if (attempt / 'wire_request.json').exists() and read(attempt / 'wire_request.json') != request:
        raise ValueError('Sent request differs from the recorded request')


def retryable(result):
    return (result.get('status') in ('transport_error', 'http_error')
            and result.get('retryable_transport') is True)


class StageLedger:
    def __init__(self, values, folder, output_cap, attempt_limit=2):
        self.values, self.folder = values, Path(folder)
        self.output_cap, self.attempt_limit = output_cap, attempt_limit
        self.events, self.failed = [], False
        self.new_calls = 0

    def get_completion(self, prompt, response_format, temperature=0.7):
        if self.failed or len(self.events) >= 2:
            raise RuntimeError('No further stage after failure or exhausted note protocol')
        props = response_format['json_schema']['schema']['properties']
        stage = 'evolution' if 'should_evolve' in props else 'note_analysis'
        expected = ('note_analysis', 'evolution')[len(self.events)]
        if stage != expected:
            self.failed = True
            raise ValueError('Unexpected original stage order')
        request = request_for(self.values, prompt, response_format, temperature, self.output_cap)
        stage_dir = self.folder / stage
        attempts = sorted(stage_dir.iterdir()) if stage_dir.exists() else []
        try:
            if len(attempts) > self.attempt_limit:
                raise ValueError('Recorded attempts exceed frozen limit')
            for index, attempt in enumerate(attempts):
                if not attempt.is_dir() or attempt.name != f'{index:02d}' or not (attempt / 'evidence.json').exists():
                    raise ValueError('Uncertain or nonsequential request; do not resubmit')
                verify_attempt(attempt, request)
                result = read(attempt / 'transport_result.json')
                if result['status'] == 'completed':
                    if index != len(attempts) - 1:
                        raise ValueError('Unexpected attempts after successful response')
                    content = check_response(attempt, response_format)
                    self.events.append({'stage': stage, 'mode': 'replayed',
                        'attempt': attempt.name, 'response_sha256': sha(attempt / 'response.json')})
                    return content
                if not retryable(result):
                    raise ValueError('Response failure is not a recoverable transport failure')
            if len(attempts) >= self.attempt_limit:
                raise ValueError('Frozen transport attempt limit exhausted')
            stage_dir.mkdir(parents=True, exist_ok=True)
            attempt = stage_dir / f'{len(attempts):02d}'
            self.new_calls += 1
            result = call(request, self.values, attempt)
            seal(attempt)
            self.events.append({'stage': stage, 'mode': 'requested',
                'attempt': attempt.name, 'status': result['status']})
            if result['status'] != 'completed':
                raise RuntimeError('Model stage failed; retain evidence and stop this invocation')
            return check_response(attempt, response_format)
        except Exception:
            self.failed = True
            raise
