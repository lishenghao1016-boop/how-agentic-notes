"""Explain reading changes against an immutable graph snapshot, without API calls."""
import argparse
import json
from pathlib import Path

import tiktoken
from protocol import read, sha, write
from retrieval import pair, select


def compare(before, after, evidence):
    old, new, gold = set(before['selected_ids']), set(after['selected_ids']), set(evidence)
    return {
        'added_ids': sorted(new - old), 'removed_ids': sorted(old - new),
        'added_annotated_sources': sorted((new - old) & gold),
        'removed_annotated_sources': sorted((old - new) & gold),
        'complete_before': gold <= old, 'complete_after': gold <= new,
        'input_estimate_before': before['input_estimate'],
        'input_estimate_after': after['input_estimate'],
    }


def inspect(folder, snapshot, question_id, budget=1024):
    graph, data = read(snapshot), read(folder / 'dataset.json')
    if graph.get('stage') != 'links':
        raise ValueError('Expected a graph report')
    if graph['dataset_sha256'] != sha(folder / 'dataset.json'):
        raise ValueError('Graph snapshot and source data differ')
    # Only read snapshot evidence. New attempts may be appended during execution.
    for name, expected in graph['evidence_sha256'].items():
        path = (folder / name).resolve()
        if not path.is_relative_to(folder.resolve()) or sha(path) != expected:
            raise ValueError('Snapshot evidence changed')
    for name in ('retrieval.py', 'protocol.py'):
        if sha(Path(__file__).with_name(name)) != sha(folder / 'source' / name):
            raise ValueError('Reading code differs from frozen experiment')
    q = next((q for q in data['questions'] if q['id'] == question_id), None)
    if q is None:
        raise ValueError('Unknown question')
    model = read(folder / 'plan.json')['model']
    encoder = tiktoken.get_encoding('cl100k_base')
    edges = {pair(*edge) for edge in graph['edges']}
    def reading(chosen_edges):
        return select(data['history'], q['question'], sorted(chosen_edges), model, encoder, budget)
    content, automatic = reading([]), reading(edges)
    used = sorted({pair(t['id'], t['parent']) for t in automatic['selection_trace']
                   if t['accepted'] and t['reason'] == 'neighbor'})
    removals = []
    for edge in used:
        alternative = reading(edges - {edge})
        removals.append({'removed_edge': edge, 'reading': alternative,
                         'change_from_automatic': compare(automatic, alternative, q['evidence'])})
    records = {r['id']: r for r in data['history']}
    return {
        'api_calls': 0, 'snapshot_sha256': sha(snapshot),
        'source_sha256': {n: sha(Path(__file__).with_name(n))
                          for n in ('inspect_paths.py', 'retrieval.py', 'protocol.py')},
        'graph_partial': graph['partial'], 'graph_pending_batches': graph['pending'],
        'question': q, 'budget': budget,
        'annotated_records': [records[i] for i in q['evidence']],
        'content': content, 'automatic': automatic,
        'change_from_content': compare(content, automatic, q['evidence']),
        'one_edge_removals': removals,
        'scope': 'Each removal independently starts from the same snapshot. Only edges that admitted '
                 'a neighbor are tested. Effects concern this selector and budget, not answer quality '
                 'or a universal classification of useful edges. Evidence labels are used for reporting only.',
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    parser.add_argument('--graph', type=Path, required=True)
    parser.add_argument('--question', required=True)
    parser.add_argument('--budget', type=int, default=1024)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.resolve().is_relative_to(args.folder.resolve()):
        parser.error('Use a new report outside the frozen run')
    report = inspect(args.folder, args.graph, args.question, args.budget)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write(args.output, report)
    print(json.dumps({'question': args.question, 'change': report['change_from_content'],
                      'edges_tested': len(report['one_edge_removals'])}, ensure_ascii=False))
