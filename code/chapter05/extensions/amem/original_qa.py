"""Inject saved memory and recording controllers into the pinned original QA class.

This is an adapter, not a completed experiment runner. The caller must separately
freeze the question split and verify complete memory construction before scoring.
No top-level evaluator imports, NLTK downloads, or global model initialization.
"""
import ast
import json
from pathlib import Path
from types import SimpleNamespace

from protocol import sha

HERE = Path(__file__).resolve().parent
ENTRY = 'upstream/A-mem/test_advanced.py'


def _load_agent_class():
    lock = json.loads((HERE / 'assets.lock.json').read_text(encoding='utf8'))
    asset = next(a for a in lock['files'] if a['path'] == ENTRY)
    path = HERE / ENTRY
    if sha(path) != asset['digest']:
        raise ValueError('Original QA source changed')
    tree = ast.parse(path.read_text(encoding='utf8'), filename=str(path))
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'advancedMemAgent']
    if len(classes) != 1:
        raise ValueError('Expected the pinned original agent class')
    module = ast.Module(body=classes, type_ignores=[])
    namespace = {'__name__': 'pinned_original_qa', 'json': json}
    exec(compile(module, str(path), 'exec'), namespace)
    return namespace['advancedMemAgent']


def answer_from_memory(system, question, category, query_controller, answer_controller, retrieve_k=10):
    """Use unchanged original methods for open-answer categories 1 through 4.

    Controllers implement get_completion(prompt, response_format, temperature).
    Only the retrieval method is bound to the supplied memory system; neither its
    model controller nor its saved state is replaced. The original constructor
    is skipped because both memory and model controllers already exist.
    """
    if type(category) is not int or category not in (1, 2, 3, 4):
        raise ValueError('Only open-answer categories 1 through 4; no label-based options')
    if not isinstance(question, str) or not question.strip():
        raise ValueError('Provide a nonempty question')
    if type(retrieve_k) is not int or retrieve_k < 1 or not system.memories:
        raise ValueError('Provide nonempty memory and a positive retrieval count')
    agent_type = _load_agent_class()
    agent = agent_type.__new__(agent_type)
    agent.memory_system = SimpleNamespace(
        find_related_memories_raw=system.find_related_memories_raw,
        llm_controller=SimpleNamespace(llm=answer_controller))
    agent.retriever_llm = SimpleNamespace(llm=query_controller)
    agent.retrieve_k = retrieve_k
    # Categories 1-4 never consult a reference answer or the category-5 setting.
    return agent.answer_question(question, category, answer='')
