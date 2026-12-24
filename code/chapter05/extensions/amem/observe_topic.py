"""检查已保存的笔记变化、索引与问答依据；此命令不调用模型。"""
import argparse
import json
from pathlib import Path
import numpy as np

import analyze_qa
from protocol import write


def observe(folder):
    folder = Path(folder).resolve()
    records = json.loads((folder/'memory/records.json').read_text(encoding='utf8'))
    stages = []
    previous = None
    for i, record in enumerate(records):
        note = folder/'memory/notes'/f'{i:04d}'
        if not (note/'commit.json').exists():
            raise ValueError('Expected all selected messages committed')
        state = json.loads((note/'checkpoint/state.json').read_text(encoding='utf8'))
        vectors = np.load(note/'checkpoint/vectors.npy',allow_pickle=False)
        if len(state['notes']) != i+1 or state['notes'][i]['content'] != record['content']:
            raise ValueError('Checkpoint differs from selected source')
        changes = []
        if previous:
            old, old_vectors = previous
            for j, old_note in enumerate(old['notes']):
                new_note = state['notes'][j]
                if old_note['id'] != new_note['id']:
                    raise ValueError('Note identities changed')
                fields = [f for f in ('context','keywords','tags','links') if old_note[f] != new_note[f]]
                if fields:
                    changes.append({'source_id':records[j]['source_id'],'changed_fields':fields,
                                    'indexed_text_unchanged':old['indexed_texts'][j] == state['indexed_texts'][j],
                                    'vector_row_unchanged':bool(np.array_equal(old_vectors[j],vectors[j]))})
        stages.append({'source_id':record['source_id'],'committed_notes':i+1,
                       'evolution_count':state['evo_cnt'],'changes_to_old_notes':changes})
        previous = (state,vectors)
    qa = analyze_qa.analyze(folder/'qa', recorded=(folder/'archive_sha256.json').is_file())
    if qa['complete_questions'] != 1:
        raise ValueError('Expected one complete original question')
    row = qa['rows'][0]
    context = row['retrieval']['raw_context']
    occurrences = {r['source_id']:context.count(r['content']) for r in records}
    return {'api_calls':0,'construction_stages':stages,
            'question':row['question'],'query':row['retrieval']['query'],
            'retrieved_source_occurrences':occurrences,'reference':row['reference'],
            'actual_answer':row['result'].get('answer'),'qa_http_attempts':qa['http_attempts'],
            'scope':'Read existing real responses and checkpoints. No new answer or method ranking.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    result = observe(args.folder)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    write(args.output,result)
    print(json.dumps(result,ensure_ascii=False,indent=2))
