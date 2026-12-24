"""Controlled diagnostic: old notes with/without absorbed information, fixed index/query."""
import argparse
from copy import copy, deepcopy
import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import original_qa
import qa_run
import stage_ledger
from protocol import sha, write
from transport import call

HERE = Path(__file__).resolve().parent
import sys
sys.path.insert(0, str(HERE.parents[2]))
from materials import ROOT as RESOURCE_ROOT, resource_path

SOURCE = RESOURCE_ROOT/'chapter05/extensions/amem/recorded_cases/official_pet_topic_literal_20261009_v1'
CONDITIONS = ('before_update', 'after_update')


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def verify_source():
    resource_path('chapter05/extensions/amem/recorded_cases/official_pet_topic_literal_20261009_v1')
    for name,digest in read(SOURCE/'archive_sha256.json').items():
        if sha(SOURCE/name) != digest:
            raise ValueError('Frozen topic evidence changed')
    return read(SOURCE/'qa/plan.json')


def paired_states(before, after, old_vectors, new_vectors):
    """Keep the same five rows; only their context/tags may differ."""
    if len(before['notes']) != 5 or len(after['notes']) != 6:
        raise ValueError('Expected the five/six-note checkpoints')
    if before['indexed_texts'] != after['indexed_texts'][:5] or not np.array_equal(old_vectors,new_vectors[:5]):
        raise ValueError('Index changed; this would mix two interventions')
    updated = deepcopy(before)
    changes = []
    for i,(old,new) in enumerate(zip(before['notes'],after['notes'][:5])):
        fields = {key for key in old if old[key] != new[key]}
        if set(old) != set(new) or not fields.issubset({'context','tags'}):
            raise ValueError('A field outside context/tags changed')
        updated['notes'][i]['context'] = new['context']
        updated['notes'][i]['tags'] = deepcopy(new['tags'])
        changes.append({'row':i,'fields':sorted(fields)})
    return {'before_update':deepcopy(before),'after_update':updated},changes


class FixedQuery:
    def __init__(self,text):
        self.text = text
    def get_completion(self,*args,**kwargs):
        return self.text


class PromptReady(Exception):
    pass


def prepare(folder):
    folder = Path(folder).resolve()
    if folder.exists():
        raise FileExistsError('Use a fresh diagnostic directory')
    plan = verify_source()
    before = read(SOURCE/'memory/notes/0004/checkpoint/state.json')
    after = read(SOURCE/'memory/notes/0005/checkpoint/state.json')
    old_vectors = np.load(SOURCE/'memory/notes/0004/checkpoint/vectors.npy',allow_pickle=False)
    new_vectors = np.load(SOURCE/'memory/notes/0005/checkpoint/vectors.npy',allow_pickle=False)
    states,changes = paired_states(before,after,old_vectors,new_vectors)
    question = read(SOURCE/'qa/questions.json')[0]
    query_response = read(SOURCE/'qa/answers/conv-47-q69-r1/query/response.json')['choices'][0]['content']
    system = qa_run.load_memory(SOURCE/'qa',read(SOURCE/'qa/bound.json'))
    folder.mkdir()
    write(folder/'intervention.json',{'changed_fields':['context','tags'], 'changes':changes,
        'excluded_raw_message':'D1:16','query_response':query_response,
        'scope':'Diagnostic removes D1:16 from both current views; preserves its prior update only in one. '
                'Not natural pruning, a full no-evolution run, or a method score.'})
    write(folder/'question.json',question)
    for condition in CONDITIONS:
        target = folder/condition
        target.mkdir()
        state = states[condition]
        clone = copy(system)
        clone.memories = {}
        for values in state['notes']:
            note = type(next(iter(system.memories.values()))).__new__(type(next(iter(system.memories.values()))))
            vars(note).update(deepcopy(values))
            clone.memories[note.id] = note
        clone.retriever = copy(system.retriever)
        clone.retriever.corpus = state['indexed_texts'][:]
        clone.retriever.document_ids = state['document_ids'].copy()
        clone.retriever.embeddings = old_vectors.copy()
        def retrieve(text,k):
            indices = clone.retriever.search(text,k)
            context = clone.find_related_memories_raw(text,k)
            write(target/'retrieval.json',{'query':text,'k':k,'indices':[int(i) for i in indices],
                                          'raw_context':context})
            return context
        class PrepareAnswer:
            def get_completion(self,prompt,response_format,temperature=0.7):
                request = stage_ledger.request_for({'LLM_MODEL_ID':plan['model']},prompt,
                                                  response_format,temperature,plan['output_cap'])
                request.update(response_format={'type':'json_object'},thinking={'type':'disabled'})
                write(target/'prepared_request.json',request)
                raise PromptReady()
        proxy = SimpleNamespace(memories=clone.memories,find_related_memories_raw=retrieve)
        try:
            original_qa.answer_from_memory(proxy,question['question'],question['category'],
                FixedQuery(query_response),PrepareAnswer(),retrieve_k=5)
        except PromptReady:
            pass
        write(target/'state.json',state)
        np.save(target/'vectors.npy',old_vectors,allow_pickle=False)
    a,b = (read(folder/c/'retrieval.json') for c in CONDITIONS)
    if a['indices'] != b['indices'] or a['query'] != b['query']:
        raise ValueError('Query or retrieval order changed')
    write(folder/'plan.json',{'model':plan['model'],'maximum_new_http_calls':2,
        'original_query_replayed':True,'source_archive_sha256':sha(SOURCE/'archive_sha256.json'),
        'source_code_sha256':{p.name:sha(p) for p in (HERE/Path(__file__).name,HERE/'original_qa.py',HERE/'transport.py')},
        'files_sha256':{p.relative_to(folder).as_posix():sha(p) for p in folder.rglob('*') if p.is_file()},
        'reference_used_in_requests':False})
    return {'api_calls':0,'maximum_new_http_calls':2,'same_query_and_index_order':True,'changes':changes}


def verify(folder):
    folder = Path(folder).resolve()
    plan = read(folder/'plan.json')
    verify_source()
    if plan['source_archive_sha256'] != sha(SOURCE/'archive_sha256.json'):
        raise ValueError('Source archive changed')
    for name,digest in plan['source_code_sha256'].items():
        if sha(HERE/name) != digest:
            raise ValueError('Diagnostic implementation changed')
    for name,digest in plan['files_sha256'].items():
        path = (folder/name).resolve()
        if not path.is_relative_to(folder) or sha(path) != digest:
            raise ValueError('Frozen diagnostic input changed')
    return folder,plan


def execute(folder,values,live=False):
    folder,plan = verify(folder)
    if not live:
        return {'api_calls':0,'maximum_new_http_calls':sum(not (folder/c/'response').exists() for c in CONDITIONS)}
    if values.get('LLM_MODEL_ID') != plan['model'] or not values.get('LLM_API_KEY'):
        raise ValueError('Provide the frozen model ID and API key')
    if values.get('LLM_BASE_URL','').rstrip('/') != 'https://api.deepseek.com':
        raise ValueError('This diagnostic freezes the official DeepSeek endpoint')
    outcomes = {}
    for condition in CONDITIONS:
        target = folder/condition
        if (target/'response').exists():
            raise ValueError('A recorded condition is not resampled')
        result = call(read(target/'prepared_request.json'),values,target/'response')
        outcome = {'transport':result}
        if result['status'] == 'completed':
            text = read(target/'response/response.json')['choices'][0]['content']
            try:
                parsed = json.loads(text)
                outcome['format_valid'] = isinstance(parsed,dict) and set(parsed)=={'answer'} and isinstance(parsed['answer'],str)
                if outcome['format_valid']:
                    outcome['answer'] = parsed['answer']
            except ValueError:
                outcome['format_valid'] = False
        write(target/'outcome.json',outcome)
        outcomes[condition] = outcome
    write(folder/'outcomes.json',outcomes)
    return outcomes


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=('prepare','execute'))
    parser.add_argument('folder',type=Path)
    parser.add_argument('--run',action='store_true')
    args = parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(HERE/'.env',override=False)
    values = {k:os.getenv(k,'') for k in ('LLM_MODEL_ID','LLM_API_KEY','LLM_BASE_URL')}
    result = prepare(args.folder) if args.command=='prepare' else execute(args.folder,values,args.run)
    print(json.dumps(result,ensure_ascii=False,indent=2))
