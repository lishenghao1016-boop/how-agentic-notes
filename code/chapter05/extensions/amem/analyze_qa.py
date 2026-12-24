"""Review recorded open QA without treating unavailable responses as wrong answers."""
import argparse
import json
from pathlib import Path

import qa_protocol as protocol
from qa_run import jobs
from protocol import sha, write


def recorded_plan(folder):
    """Validate archived data without requiring an obsolete program checkout."""
    root = folder.parent.resolve()
    manifest = protocol.read(root / 'archive_sha256.json')
    required = {'qa/plan.json', 'qa/ready.json', 'qa/questions.json', 'qa/labels.json'}
    if not required.issubset(manifest):
        raise ValueError('Recorded QA materials are incomplete')
    for name, digest in manifest.items():
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file() or sha(path) != digest:
            raise ValueError('Recorded materials changed: ' + name)
    plan = protocol.read(folder / 'plan.json')
    if sha(folder / 'plan.json') != protocol.read(folder / 'ready.json')['plan_sha256']:
        raise ValueError('Recorded QA plan changed')
    for name in ('questions', 'labels'):
        if sha(folder / (name + '.json')) != plan[name + '_sha256']:
            raise ValueError('Recorded ' + name + ' changed')
    return plan


def analyze(folder, *, recorded=False):
    plan = recorded_plan(folder) if recorded else protocol.verify(folder)
    labels = protocol.read(folder / 'labels.json')
    rows, fingerprints = [], {}
    calls = completed = valid = unknown = tokens = 0
    for identifier, question in jobs(folder, plan):
        target = folder / 'answers' / identifier
        if not target.exists():
            continue
        evidence = target / 'evidence.json'
        if not evidence.exists():
            raise ValueError('Uncertain interrupted question; inspect before analysis')
        for name, digest in protocol.read(evidence).items():
            path = (target / name).resolve()
            if not path.is_relative_to(target.resolve()) or sha(path) != digest:
                raise ValueError('Recorded answer evidence changed')
            fingerprints[path.relative_to(folder).as_posix()] = digest
        result = protocol.read(target / 'result.json')
        if protocol.read(target / 'question.json') != question:
            raise ValueError('Attempt does not match the frozen question')
        stages = {}
        for stage in ('query', 'answer'):
            stage_dir = target / stage
            if not stage_dir.exists():
                continue
            request = protocol.read(stage_dir / 'request.json')
            if (stage_dir / 'wire_request.json').exists() and protocol.read(stage_dir / 'wire_request.json') != request:
                raise ValueError('Recorded request differs from actual request')
            receipt = protocol.read(stage_dir / 'transport_result.json')
            stages[stage] = receipt
            calls += 1
            usage = (receipt.get('usage') or {}).get('total_tokens')
            if type(usage) is int:
                tokens += usage
            else:
                unknown += 1
        completed += result['status'] == 'completed'
        valid += result.get('format_valid') is True
        rows.append({'job': identifier, **question, 'reference': labels[question['id']],
            'result': result, 'stages': stages,
            'retrieval': protocol.read(target / 'retrieval.json') if (target / 'retrieval.json').exists() else None})
    return {'kind': 'original_open_qa_partial', 'attempted_questions': len(rows),
        'complete_questions': completed, 'format_valid_answers': valid,
        'pending_questions': plan['questions']*plan['repeats']-len(rows),
        'http_attempts': calls, 'known_total_tokens': tokens, 'unknown_usage_calls': unknown,
        'rows': rows, 'evidence_sha256': fingerprints,
        'scope': 'Inspect actual query, retrieved context, reference and answer together. '
                 'Completion and valid JSON are not answer correctness. No paper metrics or method ranking.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = analyze(args.folder)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write(args.output, result)
    print(json.dumps({k: v for k, v in result.items() if k not in ('rows', 'evidence_sha256')}))
