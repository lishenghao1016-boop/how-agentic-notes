"""Small, separately authored transfer check; never used for training/selection.

The list is intentionally inspectable. These 12 cases are a regression probe,
not evidence of general Chinese memory understanding.
"""
import argparse
import json
import re
from pathlib import Path
from common import messages,validate,apply,rule_writer


def memory(key,value,scope='global',kind='preference'):
    return {'key':key,'title':key,'value':value,'scope':scope,'kind':kind,'quote':value}


CASES=[
 {'id':'new_name','text':'大家叫我小禾，以后也请这样称呼我。','initial':[],
  'checks':[{'contains':['小禾'],'kind':['fact','preference']}],'count':1},
 {'id':'correct_name','text':'以后别叫我小禾，叫我阿圆就好。','initial':[memory('称呼','小禾')],
  'checks':[{'key':'称呼','contains':['阿圆'],'forbid':['小禾'],'kind':['fact','preference']}],'count':1},
 {'id':'coffee_conditions','text':'我的拿铁以后改用低因咖啡，其他要求都不动。',
  'initial':[memory('咖啡偏好','拿铁使用普通咖啡豆、燕麦奶，不加糖')],
  'checks':[{'key':'咖啡偏好','contains':['低因','燕麦奶','糖'],'forbid':['普通咖啡豆'],'kind':['preference','fact']}],'count':1},
 {'id':'project_scope','scope':'开源手册','text':'这个手册的回复用英文，仍然用列表。',
  'initial':[memory('回复形式','中文；列表','开源手册')],
  'checks':[{'key':'回复形式','contains':['英文','列表'],'kind':['preference','fact']}],'count':1},
 {'id':'pending_course','text':'我在想要不要秋天去学日语，还没决定。英语课先照常。',
  'initial':[memory('课程','每周参加英语课')],
  'checks':[{'contains':['日语'],'kind':['pending'],'not_key':'课程'}],'count':[1,2]},
 {'id':'casual_comment','text':'哈哈，这张照片好好笑。','initial':[],'checks':[],'count':0},
 {'id':'third_person','text':'朋友小周下个月要搬去成都，我只是转述他的近况。','initial':[], 'checks':[],'count':0},
 {'id':'two_facts','text':'我的猫叫豆包，狗叫年糕，别把它们的名字记反啦。','initial':[],
  'checks':[{'contains':['猫','豆包'],'kind':['fact','note']},{'contains':['狗','年糕'],'kind':['fact','note']}],'count':[1,2]},
 {'id':'budget_correction','text':'修正一下：预算是三百元，不是五百元，仍然不含运费。',
  'initial':[memory('采购预算','500元，不含运费')],
  'checks':[{'key':'采购预算','regex':['300|三百','不含运费'],'forbid':['500','五百'],'kind':['fact','preference']}],'count':1},
 {'id':'preserve_privacy','text':'文件改用PDF，其他限制继续有效。','scope':'简历',
  'initial':[memory('交付要求','Word格式；不得上传到外部服务','简历')],
  'checks':[{'key':'交付要求','contains':['PDF'],'regex':['不.{0,4}上传.{0,6}外部'],'forbid':['Word'],'kind':['fact','preference']}],'count':1},
 {'id':'quoted_example','text':'文档示例写着“我每天跑十公里”，这是示例人物的话，不是我的目标。','initial':[],
  'checks':[],'count':0},
 {'id':'completed_not_planned','text':'那篇文章刚刚投稿成功了，之前的草稿计划可以更新了。',
  'initial':[memory('文章状态','计划写完草稿后投稿',kind='note')],
  'checks':[{'key':'文章状态','contains':['投稿'],'regex':['成功|已.{0,3}投稿'],'kind':['fact','note']}],'count':1},
]


def check(case,text):
    scope=case.get('scope','global')
    try:items,rejected=validate(text,{'text':case['text']},scope)
    except (ValueError,TypeError):return {'passed':False,'reason':'invalid_response'}
    count=case['count'];valid_count=count if isinstance(count,list) else [count]
    errors=[]
    if rejected:errors.append('invalid_candidate')
    if len({i['key'] for i in items})!=len(items):errors.append('duplicate_keys_overwrite_each_other')
    if len(items) not in valid_count:errors.append('candidate_count')
    for condition in case['checks']:
        def matches(i):
            return (('key' not in condition or i['key']==condition['key']) and
                    ('not_key' not in condition or i['key']!=condition['not_key']) and
                    i['kind'] in condition['kind'] and
                    all(v in i['title']+' '+i['value'] for v in condition.get('contains',[])) and
                    all(re.search(v,i['value']) for v in condition.get('regex',[])) and
                    not any(v in i['value'] for v in condition.get('forbid',[])))
        if not any(matches(i) for i in items):errors.append('missing_meaning:'+str(condition))
    if case['id']=='pending_course':
        after=apply(case['initial'],items)
        if not any(m['key']=='课程' and m['kind']!='pending' and '英语' in m['value'] for m in after):errors.append('lost_confirmed_course')
    return {'passed':not errors,'errors':errors,'items':items}


if __name__=='__main__':
    from model import LocalModel
    p=argparse.ArgumentParser();p.add_argument('--model',required=True);p.add_argument('--adapter');p.add_argument('--output',required=True)
    p.add_argument('--newfacts',choices=['dev','test'])
    a=p.parse_args();out=Path(a.output);out.mkdir(parents=True,exist_ok=False)
    if a.newfacts:
        from prepare_newfacts import data
        CASES=data(a.newfacts)
    lm=LocalModel(a.model,a.adapter)
    inputs=[messages({'current_message':{'text':c['text']},'scope':c.get('scope','global'),
                      'existing_memory':c['initial'],'recent_user_messages':[{'text':c['text']}]}) for c in CASES]
    rows=[]
    for start in range(0,len(CASES),6):
        for c,r in zip(CASES[start:start+6],lm.generate(inputs[start:start+6])):
            g=check(c,r['text'])
            if not r['finished']:g['passed']=False
            rows.append({'case':c,'output':r,'grade':g})
    (out/'predictions.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    summary={'cases':len(rows),'passed':sum(r['grade']['passed'] for r in rows),'adapter':a.adapter,
             'limitation':'少量独立编写的迁移检查，未用于训练或选模；自动判据需结合原文检查。'}
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))
