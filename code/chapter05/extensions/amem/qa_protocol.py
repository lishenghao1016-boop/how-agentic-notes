"""Freeze open questions separately from labels, then bind a complete memory.

Construction may continue after question preparation. A snapshot can only be
bound once every source record has a verified committed note in source order.
"""
import json
from pathlib import Path
import shutil

import build_memory as base
import durable_build
from checkpoint import validate
from protocol import sha, write

HERE = base.HERE
SOURCES = tuple(dict.fromkeys((*base.SOURCES, *durable_build.EXTRA_SOURCES,
    'original_qa.py', 'qa_protocol.py', 'qa_run.py', 'analyze_qa.py', 'upstream/A-mem/test_advanced.py')))


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def prepare(folder, construction, model, output_cap=8192, repeats=2, retrieve_k=10):
    folder, construction = folder.resolve(), construction.resolve()
    if not folder.is_relative_to((HERE / 'work').resolve()):
        raise ValueError('Use a new directory below work/')
    if not model or any(type(x) is not int or x < 1 for x in (output_cap, repeats, retrieve_k)):
        raise ValueError('Provide a model and positive integer limits')
    build, policy, _ = durable_build.verify(construction)
    dataset = HERE.parent / 'data/raw/locomo10.json'
    if sha(dataset) != base.SOURCE_SHA or build['source_sha256'] != base.SOURCE_SHA:
        raise ValueError('Dataset differs from construction')
    sample = read(dataset)[build['source_index']]
    if sample['sample_id'] != build['sample_id']:
        raise ValueError('Conversation identity differs')
    questions, labels = [], {}
    for i, qa in enumerate(sample['qa']):
        if qa['category'] not in (1, 2, 3, 4):
            continue
        identifier = f"{sample['sample_id']}-q{i}"
        questions.append({'id': identifier, 'question': qa['question'], 'category': qa['category']})
        labels[identifier] = {'answer': qa['answer'], 'evidence': qa['evidence']}
    folder.mkdir(parents=True, exist_ok=False)
    for name in SOURCES:
        target = folder / 'source' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HERE / name, target)
    write(folder / 'questions.json', questions)
    write(folder / 'labels.json', labels)
    plan = {'kind': 'original_open_qa', 'split': 'development', 'sample_id': sample['sample_id'],
        'construction': str(construction), 'construction_plan_sha256': sha(construction / 'plan.json'),
        'recovery_policy_sha256': sha(construction / 'recovery_policy.json'),
        'model': model, 'output_cap': output_cap, 'repeats': repeats, 'retrieve_k': retrieve_k,
        'questions': len(questions), 'maximum_http_calls': len(questions)*repeats*2,
        'automatic_retries': 0, 'environment': base.environment(),
        'questions_sha256': sha(folder / 'questions.json'), 'labels_sha256': sha(folder / 'labels.json'),
        'source_sha256': {name: sha(HERE / name) for name in SOURCES},
        'scope': 'All categories 1-4 in one existing development conversation, original query and answer '
                 'methods. Category 5 excluded. Repeats are not independent questions. No ablation or paper score claim.'}
    write(folder / 'plan.json', plan)
    write(folder / 'ready.json', {'plan_sha256': sha(folder / 'plan.json')})
    return {'questions': len(questions), 'maximum_http_calls': plan['maximum_http_calls'], 'api_calls': 0}


def verify(folder):
    plan = read(folder / 'plan.json')
    if sha(folder / 'plan.json') != read(folder / 'ready.json')['plan_sha256']:
        raise ValueError('QA plan changed')
    for name in ('questions', 'labels'):
        if sha(folder / (name+'.json')) != plan[name+'_sha256']:
            raise ValueError('Frozen '+name+' changed')
    for name, digest in plan['source_sha256'].items():
        if sha(HERE / name) != digest or sha(folder / 'source' / name) != digest:
            raise ValueError('QA implementation changed: '+name)
    return plan


def complete_snapshot(construction, plan):
    """Validate actual notes, not just a progress counter or final filename."""
    import numpy as np
    build, _, commits = durable_build.verify(construction)
    if sha(construction / 'plan.json') != plan['construction_plan_sha256'] or \
            sha(construction / 'recovery_policy.json') != plan['recovery_policy_sha256']:
        raise ValueError('Construction identity changed')
    records = read(construction / 'records.json')
    if len(commits) != len(records) or len(records) != build['records'] or not records:
        raise ValueError(f'Complete construction required: {len(commits)}/{len(records)} committed')
    final = commits[-1] / 'checkpoint'
    manifest = read(final / 'manifest.json')
    identity = {'plan_sha256': plan['construction_plan_sha256'],
                'recovery_policy_sha256': plan['recovery_policy_sha256']}
    if manifest['identity'] != identity or set(manifest['files']) != {'state.json', 'vectors.npy'}:
        raise ValueError('Checkpoint identity differs')
    for name, digest in manifest['files'].items():
        if sha(final / name) != digest:
            raise ValueError('Checkpoint changed')
    state = read(final / 'state.json')
    validate(state, np.load(final / 'vectors.npy', allow_pickle=False))
    if len(state['notes']) != len(records):
        raise ValueError('Checkpoint does not contain every record')
    for record, note, commit in zip(records, state['notes'], commits):
        if read(commit / 'commit.json')['source_id'] != record['source_id'] or \
                note['content'] != record['content'] or note['timestamp'] != record['time']:
            raise ValueError('Source record and note mapping differs')
    return final, identity


def bind(folder):
    plan = verify(folder)
    if (folder / 'bound.json').exists() or (folder / 'memory').exists():
        raise ValueError('Memory already bound or interrupted copy; inspect before continuing')
    final, identity = complete_snapshot(Path(plan['construction']), plan)
    shutil.copytree(final, folder / 'memory')
    files = {p.name: sha(p) for p in (folder / 'memory').iterdir() if p.is_file()}
    if any(sha(final / name) != digest for name, digest in files.items()):
        raise ValueError('Snapshot copy differs')
    write(folder / 'bound.json', {'identity': identity, 'files': files,
        'source_checkpoint_manifest_sha256': sha(final / 'manifest.json')})
    write(folder / 'bound_ready.json', {'bound_sha256': sha(folder / 'bound.json')})
    return {'memory_bound': True, 'api_calls': 0}


def verify_bound(folder):
    if not (folder / 'bound.json').exists():
        raise ValueError('Bind a verified complete memory before QA execution')
    if not (folder / 'bound_ready.json').exists() or \
            sha(folder / 'bound.json') != read(folder / 'bound_ready.json')['bound_sha256']:
        raise ValueError('Bound snapshot changed or copy interrupted')
    bound = read(folder / 'bound.json')
    for name, digest in bound['files'].items():
        if name not in ('manifest.json', 'state.json', 'vectors.npy') or sha(folder / 'memory' / name) != digest:
            raise ValueError('Bound memory changed')
    if set(bound['files']) != {'manifest.json', 'state.json', 'vectors.npy'}:
        raise ValueError('Incomplete bound memory')
    plan = verify(folder)
    expected = {'plan_sha256': plan['construction_plan_sha256'],
                'recovery_policy_sha256': plan['recovery_policy_sha256']}
    if bound['identity'] != expected:
        raise ValueError('Bound memory identity differs')
    return bound
