"""Prepare evidence-linked answer review; never infer semantic correctness from F1."""
import argparse
from collections import Counter
from pathlib import Path

from experiment import answer_report
from protocol import read, sha, write
from retrieval import CONDITIONS


def assemble_review(report, data, public_answers):
    records = {r['id']: r for r in data['history']}
    questions = {q['id']: q for q in data['questions']}
    groups, conditions = {}, {}
    for row in report['rows']:
        q = questions[row['question_id']]
        grade = row.get('grade', {})
        parsed = grade.get('parsed') if grade.get('format_valid') else None
        selected = set(row['selected_ids'])
        cited = set(parsed['evidence']) if parsed else set()
        cell = {
            'task_id': row['id'], 'condition': row['condition'], 'status': row['status'],
            'input_estimate': row['input_estimate'],
            'selected_records': [records[i] for i in row['selected_ids']],
            'missing_annotated_records': [records[i] for i in q['evidence'] if i not in selected],
            'raw_public_answer': public_answers.get(row['id']),
            'grade': grade,
            # A known dataset ID is still unavailable if it was not in this input.
            'available_cited_records': [records[i] for i in row['selected_ids'] if i in cited],
            'unavailable_citations': sorted(cited - selected),
            'semantic_review': None,
        }
        key = (q['id'], row['repeat'])
        group = groups.setdefault(key, {'question': q, 'repeat': row['repeat'], 'conditions': {}})
        if row['condition'] in group['conditions']:
            raise ValueError('Duplicate question/repeat/condition')
        group['conditions'][row['condition']] = cell
    paired = []
    for group in groups.values():
        cells = group['conditions']
        if set(cells) != set(CONDITIONS):
            raise ValueError('Missing planned condition')
        # An invalid answer stays in the completed-response pair; do not select it out.
        group['complete_response_pair'] = all(c['status'] == 'completed' for c in cells.values())
        group['all_formats_valid'] = all(c['grade'].get('format_valid', False) for c in cells.values())
        if group['complete_response_pair']:
            paired.append(group)
    for condition in CONDITIONS:
        cells = [g['conditions'][condition] for g in groups.values()]
        conditions[condition] = {
            'planned': len(cells), 'statuses': dict(Counter(c['status'] for c in cells)),
            'completed_with_invalid_format': sum(c['status'] == 'completed' and
                not c['grade'].get('format_valid', False) for c in cells),
            'completed_with_unavailable_citations': sum(c['status'] == 'completed' and
                bool(c['unavailable_citations']) for c in cells),
        }
    return {
        'api_calls': 0, 'question_repeats': len(groups),
        'complete_response_pairs': len(paired),
        'paired_task_ids': [g['conditions'][c]['task_id'] for g in paired for c in CONDITIONS],
        'conditions': conditions, 'groups': list(groups.values()),
        'returned_usage': report['returned_usage'],
        'attempts_with_unknown_usage': report['attempts_with_unknown_usage'],
        'review_order': ['Check missing source records before reading the answer.',
            'Check each claim against the actual cited input, including date, person and scope.',
            'Distinguish unsupported claims, missing claims, abstention and format failures.',
            'Compare the same question and repeat; keep invalid formats in completed pairs.'],
        'scope': 'Annotated coverage and lexical F1 are diagnostics, not semantic judgments. '
                 'Available citation IDs do not establish that cited text supports the claim. '
                 'Unannotated evidence can still be relevant. No automatic semantic labels are assigned.',
    }


def create_review(folder, output, allow_partial=False):
    if output.exists() or output.resolve().is_relative_to(folder.resolve()):
        raise ValueError('Use a fresh report path outside the frozen run')
    report = answer_report(folder)  # Rebuild input, check frozen sources and actual requests.
    if report['pending'] and not allow_partial:
        raise ValueError('Pending answers remain; use --allow-partial for inspection')
    answers = {}
    for row in report['rows']:
        path = folder / 'attempts' / row['id'] / 'response.json'
        if path.exists():
            choices = read(path).get('choices', [])
            answers[row['id']] = choices[0].get('content') if choices else None
    result = assemble_review(report, read(folder / 'dataset.json'), answers)
    result.update({'partial': bool(report['pending']), 'pending': report['pending'],
        'source_sha256': {name: sha(Path(__file__).with_name(name)) for name in
            ('review_answers.py', 'experiment.py', 'retrieval.py', 'protocol.py')},
        'evidence_sha256': report['evidence_sha256']})
    output.parent.mkdir(parents=True, exist_ok=True)
    write(output, result)
    return {k: result[k] for k in ('api_calls', 'pending', 'question_repeats', 'complete_response_pairs')}


if __name__ == '__main__':
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--allow-partial', action='store_true')
    args = parser.parse_args()
    print(json.dumps(create_review(args.folder, args.output, args.allow_partial)))
