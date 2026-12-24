"""Real model evaluation; failed/truncated requests remain failures. Never falls back."""
import argparse
import copy
import hashlib
import json
import os
import time
from pathlib import Path
from common import HERE,load,payload,messages,grade,apply,rule_writer,fewshot_messages


def evaluate(args):
    if args.env_file:
        for line in Path(args.env_file).read_text(encoding='utf-8-sig').splitlines():
            key,sep,value=line.partition('=')
            if sep and key.strip() in ('LLM_BASE_URL','LLM_API_KEY','LLM_MODEL'):
                os.environ.setdefault(key.strip(),value.strip().strip('\"').strip("'"))
    out=Path(args.output);out.mkdir(parents=True,exist_ok=False)
    stories=load(args.split)
    if args.limit:stories=stories[:args.limit]
    local=None
    if args.backend=='local':
        from model import LocalModel
        local=LocalModel(args.model,args.adapter)
    records=[];memories=[copy.deepcopy(s['initial']) for s in stories];histories=[[] for s in stories]
    started=time.time()
    for turn_index in range(max(len(s['turns']) for s in stories)):
        for start in range(0,len(stories),args.batch_size):
            indexes=[i for i in range(start,min(start+args.batch_size,len(stories))) if turn_index<len(stories[i]['turns'])]
            inputs=[]
            for i in indexes:
                t=stories[i]['turns'][turn_index];histories[i].append(t['text'])
                inputs.append(payload(stories[i],t,memories[i],histories[i]))
            if local:outputs=local.generate([(fewshot_messages(p) if args.fewshot else messages(p)) for p in inputs])
            elif args.backend=='rule':outputs=[{'text':rule_writer(p),'finished':True} for p in inputs]
            else:
                import httpx
                outputs=[]
                for p in inputs:
                    stamp=time.perf_counter()
                    try:
                        response=httpx.post(os.environ['LLM_BASE_URL'].rstrip('/')+'/chat/completions',
                            headers={'Authorization':'Bearer '+os.environ['LLM_API_KEY']},
                            json={'model':os.environ['LLM_MODEL'],'messages':messages(p),'temperature':0,
                                  'max_tokens':1400,'thinking':{'type':'disabled'}},timeout=90)
                        if response.status_code!=200:raise RuntimeError(f'HTTP {response.status_code}')
                        raw=response.json();choice=raw['choices'][0]
                        outputs.append({'text':choice['message']['content'],'finished':choice['finish_reason']=='stop',
                                        'usage':raw.get('usage'),'seconds':time.perf_counter()-stamp})
                    except Exception as exc:
                        outputs.append({'text':'','finished':False,'error_type':type(exc).__name__,
                                        'seconds':time.perf_counter()-stamp})
            for i,p,r in zip(indexes,inputs,outputs):
                s=stories[i];t=s['turns'][turn_index];g=grade(r['text'],s,t,memories[i])
                if not r['finished']:g['passed']=False;g['errors'].append('incomplete_or_failed_request')
                record={'conversation':s['id'],'turn':turn_index,'domain':s['domain'],'input':p,'output':r,'grade':g}
                records.append(record)
                with (out/'predictions.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(record,ensure_ascii=False)+'\n')
                update=g['items'] if args.rollout and r['finished'] else ([] if args.rollout else t['target']['items'])
                memories[i]=apply(memories[i],update)
            print(json.dumps({'completed':len(records),'passed':sum(r['grade']['passed'] for r in records)},ensure_ascii=False),flush=True)
    by_kind={}
    for stage in range(5):
        rows=[r for r in records if stories[[s['id'] for s in stories].index(r['conversation'])]['turns'][r['turn']]['check']['turn']==stage]
        by_kind[str(stage)]={'passed':sum(r['grade']['passed'] for r in rows),'total':len(rows)}
    summary={'backend':args.backend,'model':args.model if local else (os.environ.get('LLM_MODEL') if args.backend=='api' else 'literal_rules'),
             'adapter':args.adapter,'fewshot':args.fewshot,'split':args.split,'rollout':args.rollout,'conversations':len(stories),
             'turns':len(records),'passed':sum(r['grade']['passed'] for r in records),
             'all_turns_passed':sum(all(r['grade']['passed'] for r in records if r['conversation']==s['id']) for s in stories),
             'by_stage':by_kind,'seconds':time.time()-started,
             'data_sha256':hashlib.sha256((HERE/'data'/f'{args.split}.jsonl').read_bytes()).hexdigest(),
             'warning':'受控模板对话；自动语义检查较窄，须人工检查误判。单步模式使用正确前序记忆，不等于连续运行成绩。'}
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--backend',choices=['rule','local','api'],required=True)
    p.add_argument('--model');p.add_argument('--adapter');p.add_argument('--split',choices=['dev','test'],default='dev')
    p.add_argument('--output',required=True);p.add_argument('--batch-size',type=int,default=8)
    p.add_argument('--limit',type=int);p.add_argument('--rollout',action='store_true')
    p.add_argument('--env-file',help='Private local API configuration; never copy into the data or run directory')
    p.add_argument('--fewshot',action='store_true',help='Four fixed training examples; use with the local baseline')
    evaluate(p.parse_args())
