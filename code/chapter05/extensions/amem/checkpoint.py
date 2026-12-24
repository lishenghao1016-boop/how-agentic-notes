"""Experimental JSON/NumPy checkpoints for the pinned original memory system.

Preserve note order, positional links, indexed text, vectors and evolution count.
Restoring is not reindexing. Identity hashes detect accidental mixing of versions;
they are not signatures and do not authenticate an untrusted checkpoint.
"""
import json
from pathlib import Path

import numpy as np

from protocol import sha, write


NOTE_FIELDS = {'content', 'id', 'keywords', 'links', 'importance_score',
               'retrieval_count', 'timestamp', 'last_accessed', 'context',
               'evolution_history', 'category', 'tags'}


def validate(state, vectors):
    notes, texts = state['notes'], state['indexed_texts']
    size = len(notes)
    ids = [n['id'] for n in notes]
    if not size or len(texts) != size or len(set(ids)) != size:
        raise ValueError('Expected one indexed row per unique note')
    if state['row_note_ids'] != ids:
        raise ValueError('Vector row order differs from note order')
    if vectors.ndim != 2 or vectors.shape[0] != size or vectors.shape[1] != 384:
        raise ValueError('Expected one 384-dimensional vector per note')
    if vectors.dtype != np.float32 or not np.isfinite(vectors).all():
        raise ValueError('Expected finite float32 vectors')
    for note in notes:
        if set(note) != NOTE_FIELDS:
            raise ValueError('Unexpected note fields')
        if not isinstance(note['id'], str) or not isinstance(note['content'], str):
            raise ValueError('Expected text note identifiers and content')
        if any(type(i) is not int or not 0 <= i < size for i in note['links']):
            raise ValueError('Connection index outside the saved note list')
    if not all(isinstance(t, str) for t in texts):
        raise ValueError('Expected indexed text strings')
    for text, index in state['document_ids'].items():
        if type(index) is not int or not 0 <= index < size or texts[index] != text:
            raise ValueError('Indexed text map does not match rows')
    if state['document_ids'] != {text: i for i, text in enumerate(texts)}:
        raise ValueError('Incomplete indexed text map')
    if type(state['evo_cnt']) is not int or state['evo_cnt'] < 0:
        raise ValueError('Invalid evolution count')
    if type(state['evo_threshold']) is not int or state['evo_threshold'] < 1:
        raise ValueError('Invalid evolution threshold')


def save_checkpoint(system, folder, identity):
    folder = Path(folder)
    if folder.exists():
        raise FileExistsError('Use a fresh checkpoint directory')
    notes = [vars(n) for n in system.memories.values()]
    state = {'schema_version': 1, 'notes': notes,
             'row_note_ids': [n['id'] for n in notes],
             'indexed_texts': list(system.retriever.corpus),
             'document_ids': system.retriever.document_ids,
             'evo_cnt': system.evo_cnt, 'evo_threshold': system.evo_threshold}
    vectors = np.asarray(system.retriever.embeddings)
    validate(state, vectors)
    staging = folder.with_name(folder.name + '.partial')
    staging.mkdir(parents=True, exist_ok=False)
    write(staging / 'state.json', state)
    np.save(staging / 'vectors.npy', vectors, allow_pickle=False)
    write(staging / 'manifest.json', {'schema_version': 1, 'identity': identity,
          'files': {n: sha(staging / n) for n in ('state.json', 'vectors.npy')}})
    staging.rename(folder)


def restore_checkpoint(system, folder, identity, note_type):
    folder = Path(folder)
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    if manifest['schema_version'] != 1 or manifest['identity'] != identity:
        raise ValueError('Checkpoint implementation or model identity differs')
    if set(manifest['files']) != {'state.json', 'vectors.npy'}:
        raise ValueError('Unexpected checkpoint files')
    for name, expected in manifest['files'].items():
        if sha(folder / name) != expected:
            raise ValueError('Checkpoint content changed: ' + name)
    state = json.loads((folder / 'state.json').read_text(encoding='utf-8'))
    if state.get('schema_version') != 1:
        raise ValueError('Unknown state schema')
    vectors = np.load(folder / 'vectors.npy', allow_pickle=False)
    validate(state, vectors)
    memories = {}
    for value in state['notes']:
        # Loading existing state must not invoke note analysis or reset defaults.
        note = note_type.__new__(note_type)
        note.__dict__.update(value)
        memories[note.id] = note
    # No mutation of the destination until every file and invariant has passed.
    system.memories = memories
    system.retriever.corpus = state['indexed_texts']
    system.retriever.document_ids = state['document_ids']
    system.retriever.embeddings = vectors
    system.evo_cnt, system.evo_threshold = state['evo_cnt'], state['evo_threshold']
