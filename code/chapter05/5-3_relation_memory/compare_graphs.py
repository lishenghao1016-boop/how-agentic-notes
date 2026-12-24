"""Compare two frozen graph snapshots and their actual model inputs; zero API calls."""
import argparse
import json
from pathlib import Path
import tempfile

import tiktoken

from experiment import graph_report
from inspect_paths import compare
from protocol import environment, read, sha, write
from retrieval import pair, select


def rebuild_snapshot(folder, snapshot):
    """Replay only files present at that checkpoint, excluding later requests."""
    recorded = read(snapshot)
    hashes = read(folder / 'manifest.json')
    for name, digest in recorded['evidence_sha256'].items():
        if name in hashes and hashes[name] != digest:
            raise ValueError('Snapshot conflicts with the frozen manifest')
        hashes[name] = digest
    with tempfile.TemporaryDirectory(prefix='relation-snapshot-') as temporary:
        destination = Path(temporary).resolve()
        if not destination.is_relative_to(Path(tempfile.gettempdir()).resolve()):
            raise ValueError('Unexpected temporary directory')
        for name, digest in hashes.items():
            source, target = (folder / name).resolve(), (destination / name).resolve()
            if not source.is_relative_to(folder.resolve()) or not target.is_relative_to(destination):
                raise ValueError('Snapshot path escapes its directory')
            if sha(source) != digest:
                raise ValueError('Snapshot evidence changed: ' + name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
        (destination / 'attempts').mkdir(exist_ok=True)
        if environment()['packages'] != read(destination / 'plan.json')['environment']['packages']:
            raise ValueError('Use the frozen dependency versions')
        # Stored JSON represents the selector's tuple edges as arrays.
        rebuilt = json.loads(json.dumps(graph_report(destination, allow_partial=True)))
        for name, value in rebuilt.items():
            if name != 'source_run' and recorded.get(name) != value:
                raise ValueError('Snapshot summary differs from raw evidence: ' + name)
    return recorded


def compare_snapshots(folder, before, after, budget=1024):
    if type(budget) is not int or budget <= 0:
        raise ValueError('Use a positive integer input budget')
    old, new = (rebuild_snapshot(folder, path) for path in (before, after))
    data, plan = read(folder / 'dataset.json'), read(folder / 'plan.json')
    if old['dataset_sha256'] != new['dataset_sha256']:
        raise ValueError('Compare snapshots of the same dataset')
    encoder = tiktoken.get_encoding('cl100k_base')
    old_edges, new_edges = ({pair(*edge) for edge in graph['edges']} for graph in (old, new))
    rows = []
    for question in data['questions']:
        readings = [select(data['history'], question['question'], sorted(edges),
                           plan['model'], encoder, budget) for edges in (old_edges, new_edges)]
        first, second = readings
        if first['roots'] != second['roots']:
            raise ValueError('Reading roots changed')
        rows.append({'question_id': question['id'], 'question': question['question'],
            'group': question['group'], 'before': first, 'after': second,
            'request_changed': first['request'] != second['request'],
            'selection_trace_changed': first['selection_trace'] != second['selection_trace'],
            **compare(first, second, question['evidence'])})
    return {'api_calls': 0, 'budget': budget, 'questions': len(rows),
        'before_sha256': sha(before), 'after_sha256': sha(after),
        'analysis_source_sha256': {n: sha(Path(__file__).with_name(n)) for n in
            ('compare_graphs.py', 'inspect_paths.py', 'retrieval.py', 'experiment.py', 'protocol.py', 'linking.py')},
        'before_graph': {'attempts': old['attempts'], 'pending': old['pending'], 'edges': len(old_edges)},
        'after_graph': {'attempts': new['attempts'], 'pending': new['pending'], 'edges': len(new_edges)},
        'added_edges': sorted(new_edges - old_edges), 'removed_edges': sorted(old_edges - new_edges),
        'changed_requests': sum(r['request_changed'] for r in rows),
        'changed_selection_traces': sum(r['selection_trace_changed'] for r in rows),
        'gained_annotated_sources_questions': sum(bool(r['added_annotated_sources']) for r in rows),
        'lost_annotated_sources_questions': sum(bool(r['removed_annotated_sources']) for r in rows),
        'complete_before': sum(r['complete_before'] for r in rows),
        'complete_after': sum(r['complete_after'] for r in rows), 'rows': rows,
        'scope': 'All fixed questions, same selector and budget. Changed graph or input does not establish answer quality. '
                 'Identical requests can still produce different model answers. No new model calls.'}


def save_comparison(folder, before, after, output, budget=1024):
    if output.exists() or output.resolve().is_relative_to(folder.resolve()):
        raise ValueError('Use a fresh output path outside the frozen run')
    result = compare_snapshots(folder, before, after, budget)
    output.parent.mkdir(parents=True, exist_ok=True)
    write(output, result)
    return {k: result[k] for k in ('api_calls', 'questions', 'changed_requests',
                                  'complete_before', 'complete_after')}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--before', type=Path, required=True)
    parser.add_argument('--after', type=Path, required=True)
    parser.add_argument('--budget', type=int, default=1024)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(save_comparison(args.folder, args.before, args.after, args.output, args.budget)))
