"""Response-only SFT with LoRA; select on generated dev candidates, never test loss."""
import argparse
import copy
import hashlib
import json
import math
import random
import time
from pathlib import Path
import torch
from peft import LoraConfig,get_peft_model
from torch.utils.data import DataLoader
from transformers import AutoModelForCausalLM,AutoTokenizer,get_cosine_schedule_with_warmup
from common import HERE,examples,load,payload,messages,apply,grade
from model import LocalModel


def collate(rows,pad):
    width=max(len(x['input_ids']) for x in rows)
    return {k:torch.tensor([r[k]+[(-100 if k=='labels' else (0 if k=='attention_mask' else pad))]*(width-len(r[k])) for r in rows])
            for k in ('input_ids','attention_mask','labels')}


def validation(model,tokenizer,destination):
    wrapper=LocalModel.__new__(LocalModel);wrapper.model=model;wrapper.tokenizer=tokenizer
    model.eval();tokenizer.padding_side='left'
    rows=[]
    for s in load('dev'):
        memory=copy.deepcopy(s['initial']);history=[]
        for t in s['turns']:
            history.append(t['text'])
            rows.append((s,t,copy.deepcopy(memory),messages(payload(s,t,memory,history))))
            memory=apply(memory,t['target']['items'])
    evaluated=[]
    for start in range(0,len(rows),8):
        chunk=rows[start:start+8]
        for (s,t,m,_),r in zip(chunk,wrapper.generate([x[3] for x in chunk])):
            g=grade(r['text'],s,t,m)
            if not r['finished']:g['passed']=False;g['errors'].append('truncated')
            evaluated.append({'conversation':s['id'],'stage':t['check']['turn'],'output':r,'grade':g})
    from prepare_newfacts import data,prompt
    from transfer_cases import check
    if (HERE/'data/newfacts_dev.jsonl').exists():
        added=data('dev')
        for start in range(0,len(added),8):
            for c,r in zip(added[start:start+8],wrapper.generate([prompt(x) for x in added[start:start+8]])):
                g=check(c,r['text'])
                if not r['finished']:g['passed']=False
                evaluated.append({'conversation':c['id'],'stage':5,'output':r,'grade':g})
    destination.write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in evaluated),encoding='utf-8')
    tokenizer.padding_side='right';model.train()
    stages=sorted({x['stage'] for x in evaluated})
    return {'passed':sum(x['grade']['passed'] for x in evaluated),'total':len(evaluated),
            'by_stage':{str(i):sum(x['grade']['passed'] for x in evaluated if x['stage']==i) for i in stages},
            'stage_totals':{str(i):sum(x['stage']==i for x in evaluated) for i in stages}}


def main(a):
    out=Path(a.output);out.mkdir(parents=True,exist_ok=False)
    random.seed(a.seed);torch.manual_seed(a.seed);torch.cuda.manual_seed_all(a.seed)
    torch.backends.cuda.matmul.allow_tf32=True
    tokenizer=AutoTokenizer.from_pretrained(a.model,padding_side='right');tokenizer.pad_token=tokenizer.eos_token
    data=[]
    pairs=list(examples('train'))
    if (HERE/'data/newfacts_train.jsonl').exists():
        from prepare_newfacts import data as extra_data,prompt
        pairs.extend((prompt(r),r['target']) for r in extra_data('train'))
    for msgs,target in pairs:
        prefix=tokenizer.apply_chat_template(msgs,tokenize=True,add_generation_prompt=True)
        full=tokenizer.apply_chat_template(msgs+[{'role':'assistant','content':json.dumps(target,ensure_ascii=False)}],tokenize=True)
        if full[:len(prefix)]!=prefix:raise ValueError('Chat template does not preserve the generation prefix')
        if len(full)>a.max_length:raise ValueError(f'Sample requires {len(full)} tokens; no silent truncation')
        data.append({'input_ids':full,'attention_mask':[1]*len(full),'labels':[-100]*len(prefix)+full[len(prefix):]})
    model=AutoModelForCausalLM.from_pretrained(a.model,torch_dtype=torch.bfloat16,attn_implementation='sdpa').to('cuda')
    model=get_peft_model(model,LoraConfig(r=16,lora_alpha=32,lora_dropout=.05,bias='none',task_type='CAUSAL_LM',
                                        target_modules=['q_proj','k_proj','v_proj','o_proj','gate_proj','up_proj','down_proj']))
    model.config.use_cache=False;model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant':False})
    model.print_trainable_parameters()
    loader=DataLoader(data,batch_size=a.batch_size,shuffle=True,collate_fn=lambda r:collate(r,tokenizer.pad_token_id))
    optimizer=torch.optim.AdamW([p for p in model.parameters() if p.requires_grad],lr=a.lr,weight_decay=.01)
    scheduler=get_cosine_schedule_with_warmup(optimizer,10,a.steps)
    manifest=vars(a)|{'training_examples':len(data),'max_sample_tokens':max(len(x['input_ids']) for x in data),
        'data_sha256':{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in (HERE/'data').glob('*.jsonl') if 'test' not in f.name},
        'selection':'Generated dev candidate pass rate; stop at >=95% with every stage >=90%, or two non-improving evaluations.'}
    (out/'config.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    best=-1;stale=0;step=0;micro=0;loss_sum=0;start=time.time();optimizer.zero_grad();model.train()
    while step<a.steps:
        for batch in loader:
            batch={k:v.to('cuda') for k,v in batch.items()}
            loss=model(**batch).loss
            if not torch.isfinite(loss):raise RuntimeError('Non-finite loss')
            (loss/a.accumulation).backward();loss_sum+=loss.item();micro+=1
            if micro%a.accumulation:continue
            torch.nn.utils.clip_grad_norm_(model.parameters(),1.0);optimizer.step();scheduler.step();optimizer.zero_grad();step+=1
            record={'step':step,'loss':loss_sum/a.accumulation,'lr':scheduler.get_last_lr()[0],'seconds':time.time()-start}
            loss_sum=0
            with (out/'training.jsonl').open('a') as f:f.write(json.dumps(record)+'\n')
            if step%10==0:print(json.dumps(record),flush=True)
            if step%a.eval_every==0 or step==a.steps:
                model.gradient_checkpointing_disable();model.config.use_cache=True
                score=validation(model,tokenizer,out/f'dev-step-{step}.jsonl')
                print(json.dumps({'step':step,'dev':score}),flush=True)
                with (out/'validation.jsonl').open('a') as f:f.write(json.dumps({'step':step,**score})+'\n')
                if score['passed']>best:
                    best=score['passed'];stale=0
                    model.save_pretrained(out/'best');tokenizer.save_pretrained(out/'best')
                    (out/'best.json').write_text(json.dumps({'step':step,**score},indent=2))
                else:stale+=1
                model.config.use_cache=False
                model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant':False})
                enough=(score['passed']>=math.ceil(score['total']*.95) and
                        all(n/score['stage_totals'][stage]>=.9 for stage,n in score['by_stage'].items()))
                if enough or stale>=2:
                    (out/'complete.json').write_text(json.dumps({'step':step,'reason':'dev_early_stop','seconds':time.time()-start}))
                    return
            if step>=a.steps:break
    (out/'complete.json').write_text(json.dumps({'step':step,'reason':'step_budget','seconds':time.time()-start}))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--model',required=True);p.add_argument('--output',required=True)
    p.add_argument('--steps',type=int,default=180);p.add_argument('--eval-every',type=int,default=60)
    p.add_argument('--batch-size',type=int,default=4);p.add_argument('--accumulation',type=int,default=4)
    p.add_argument('--lr',type=float,default=1e-4);p.add_argument('--max-length',type=int,default=2048)
    p.add_argument('--seed',type=int,default=20261130)
    main(p.parse_args())
