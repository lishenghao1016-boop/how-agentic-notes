"""Inspect how neighbor slots displace evidence at the frozen input budget.

Posthoc input-only diagnostic. Does not call the model, modify frozen graphs,
or attach the old answer to newly assembled inputs.
"""
import argparse
from pathlib import Path

import tiktoken

from experiment import verify
from protocol import read, sha, write
from retrieval import select


def inspect(folder, question_id, record_id, output):
    if output.exists() or output.resolve().is_relative_to(folder.resolve()):
        raise ValueError('Use a fresh output outside the frozen run')
    plan = verify(folder)
    if plan['stage'] != 'answers' or plan['neighbors_per_seed'] != 2:
        raise ValueError('Expected the frozen two-neighbor answer experiment')
    data, graphs = read(folder / 'dataset.json'), read(folder / 'graphs.json')
    question = next(q for q in data['questions'] if q['id'] == question_id)
    record = next(r for r in data['history'] if r['id'] == record_id)
    encoder = tiktoken.get_encoding('cl100k_base')
    cells = []
    for condition in ('automatic', 'rewired'):
        for neighbors in (0, 1, 2):
            inp = select(data['history'], question['question'], graphs[condition], plan['model'],
                         encoder, plan['budget'], plan['seeds'], neighbors)
            reference = 'content' if neighbors == 0 else condition
            if neighbors in (0, 2):
                frozen = read(folder / 'inputs' / f'{question_id}-{reference}.json')
                assert all(inp[k] == frozen[k] for k in inp)
            trace = next(t for t in inp['selection_trace'] if t['id'] == record_id)
            cells.append({'condition': condition, 'neighbors_per_seed': neighbors,
                'selected_record_present': record_id in inp['selected_ids'],
                'record_selection_trace': trace,
                **{k: v for k, v in inp.items() if k != 'ranking'}})
    write(output, {'kind': 'posthoc_neighbor_budget_diagnostic', 'api_calls': 0,
        'question': question, 'record_inspected': record, 'budget': plan['budget'],
        'seeds': plan['seeds'], 'cells': cells,
        'frozen_zero_and_two_neighbor_inputs_verified': True,
        'scope': 'Neighbor quota changes with graph, roots, ranker and input cap held fixed within each graph. '
                 'This changes selected text, not measured answer quality. Old answers are not reused for new inputs.',
        'source_sha256': {n: sha(Path(__file__).with_name(n)) for n in
                          ('inspect_neighbor_budget.py', 'experiment.py', 'retrieval.py', 'protocol.py')},
        'evidence_sha256': {n: sha(folder / n) for n in
            ('plan.json', 'manifest.json', 'graphs.json', 'dataset.json',
             f'inputs/{question_id}-content.json', f'inputs/{question_id}-automatic.json',
             f'inputs/{question_id}-rewired.json')}})
    return [{'condition': c['condition'], 'neighbors_per_seed': c['neighbors_per_seed'],
             'record_present': c['selected_record_present'], 'input_estimate': c['input_estimate'],
             'record_trace': c['record_selection_trace']} for c in cells]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--question', required=True)
    parser.add_argument('--record', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    import json
    print(json.dumps(inspect(args.folder, args.question, args.record, args.output), ensure_ascii=False))
