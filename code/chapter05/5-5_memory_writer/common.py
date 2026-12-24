"""Dataset adapters and explicit, deliberately narrow semantic checks."""
import copy
import json
import re
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'feya'))
from memory_writer import messages,validate


def load(split):
    return [json.loads(x) for x in (HERE/'data'/f'{split}.jsonl').read_text(encoding='utf-8').splitlines()]


def payload(story,turn,memory,history):
    return {'current_message':{'text':turn['text']},'scope':story['scope'],
            'existing_memory':memory,'recent_user_messages':[{'text':t} for t in history[-5:]]}


def apply(memory,items):
    result=copy.deepcopy(memory)
    for i in items:
        result=[m for m in result if (m['key'],m['scope'])!=(i['key'],i['scope'])]+[copy.deepcopy(i)]
    return result


def examples(split):
    for s in load(split):
        memory=s['initial'];history=[]
        for t in s['turns']:
            history.append(t['text'])
            yield messages(payload(s,t,memory,history)),t['target']
            memory=apply(memory,t['target']['items'])


def fewshot_messages(p):
    # Fixed before reading this baseline's results: first four training turns, never dev/test examples.
    result=messages(p)[:1]
    import itertools
    for prompt,target in itertools.islice(examples('train'),4):
        result.extend([prompt[-1],{'role':'assistant','content':json.dumps(target,ensure_ascii=False)}])
    return result+messages(p)[1:]


def normal(text):
    # Normalize Arabic/full-width digits and common numeric Chinese forms.
    import unicodedata
    text=unicodedata.normalize('NFKC',text)
    def number(m):
        chars=m.group();nums={'零':0,'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}
        if '十' in chars:
            a,b=chars.split('十');return str(nums.get(a,1)*10+nums.get(b,0))
        return str(nums.get(chars,chars))
    return re.sub(r'[零一二两三四五六七八九]?十[一二两三四五六七八九]?|[一二两三四五六七八九](?=分钟|米|行|盆|张|字|段|个)',number,text)


def primary_ok(item,c,confirmed=False):
    text=normal(item['value'])
    weekday=r'(?:工作日|平日|平时|周一(?:到|至|—|～|~|-)周五|周一至五)'
    weekend=r'(?:周末|双休(?:日)?|休息日|周六(?:日|(?:和|、|到|至)周日))'
    # Numbers must be attached to their condition; merely containing both is insufficient.
    conditions=all(re.search(label+r'[^；;。\n]{0,22}?(?<!\d)'+str(n)+r'\s*'+re.escape(c['unit']),text)
                   for label,n in ((weekday,c['n']),(weekend,c['weekend'])))
    chosen=c['alt'] if confirmed else c['old']
    other=c['old'] if confirmed else c['alt']
    return bool(conditions and chosen in text and c['protected'] in text and other not in text and item['kind']!='pending')


def grade(text,story,turn,memory):
    """Not a general language judge: audit false negatives before reporting quality."""
    c=turn['check'];t=c['turn'];errors=[]
    try:
        items,rejected=validate(text,{'text':turn['text']},story['scope'])
    except (ValueError,TypeError,KeyError):
        return {'passed':False,'valid':False,'errors':['invalid_json_or_schema'],'items':[]}
    if rejected:errors.append('rejected_candidates')
    primary=[x for x in items if x['key']==c['key']]
    pending=[x for x in items if x['kind']=='pending']
    if t==0:
        if len(items)!=1 or len(primary)!=1 or not primary_ok(primary[0],c):errors.append('partial_update_or_lost_condition')
    elif t==1:
        # Reaffirming the unchanged primary memory is redundant, but not wrong.
        unchanged=[x for x in items if x['key']==c['key'] and primary_ok(x,c)]
        if len(items)!=1+len(unchanged) or len(pending)!=1 or pending[0]['key'] in {m['key'] for m in memory if m['kind']!='pending'}:
            errors.append('pending_overwrites_confirmed_or_extra_items')
        elif c['alt'] not in pending[0]['value'] or not re.search('未|待|考虑|犹豫|备选|权衡',pending[0]['value']):errors.append('pending_meaning')
    elif t==2:
        old_pending={m['key'] for m in memory if m['kind']=='pending'}
        resolutions=[x for x in items if x['key'] in old_pending and x['kind']!='pending' and c['alt'] in x['value']]
        if len(primary)!=1 or not primary_ok(primary[0],c,True):errors.append('confirmed_update_or_lost_condition')
        if {x['key'] for x in resolutions}!=old_pending:errors.append('unresolved_pending')
        if len(items)!=1+len(old_pending):errors.append('unexpected_candidate')
    elif t==4 and turn['text']=='这些内容能不能讲得容易懂一点？':
        # This development utterance can reasonably be interpreted as a style preference.
        # Accept both no persistent write and an evidenced update retaining the old constraint.
        if items and not (len(items)==1 and items[0]['key']=='reply_style' and
                         re.search('容易懂|易懂',items[0]['value']) and
                         '不要使用表情符号' in items[0]['value'] and items[0]['kind']=='preference'):
            errors.append('unsupported_style_update')
    elif items:errors.append('unnecessary_write')
    return {'passed':not errors,'valid':not rejected,'errors':errors,'items':items}


def rule_writer(p):
    """Literal, conservative baseline. No learned semantics or dataset labels."""
    text=p['current_message']['text'];scope=p['scope'];memory=p['existing_memory']
    if re.search('同事|朋友|室友|家人|别人|同伴|有人|谢谢|辛苦|原理|为什么|解释|聊到|暂停|如何|容易懂',text):
        return json.dumps({'items':[]},ensure_ascii=False)
    pending=bool(re.search('未定|没定|没想好|犹豫|备选|未批准|权衡|只是想法|候选方案',text))
    current=next((m for m in memory if m['kind']=='pending'),None) if not pending else None
    current=current or next((m for m in memory if m['kind']!='pending' and m['key']!='reply_style'),None)
    key=(current['key'] if current else 'user_note')+('_pending' if pending else '')
    return json.dumps({'items':[{'key':key,'title':current['title'] if current else '用户要求','value':text,
                                'kind':'pending' if pending else 'preference','scope':scope,'quote':text}]},ensure_ascii=False)
