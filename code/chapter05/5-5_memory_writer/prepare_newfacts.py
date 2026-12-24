"""Second data revision: balance first-time facts with changes and no-write cases.

V1 transfer failures motivated this coverage expansion. Its old test set is now
a regression set. New blind cases below are frozen before V2 training.
"""
import json
from pathlib import Path
from common import HERE,messages

FIELDS={
 'train':[
  ('喜欢的颜色',['深蓝','米白','橄榄绿','紫色','灰色','橙色'],'preference'),
  ('喜欢的音乐',['爵士乐','民谣','轻音乐','摇滚乐','电子乐','古典乐'],'preference'),
  ('常用的软件',['Obsidian','Notion','Zotero','Typora','VS Code','Jupyter'],'fact'),
  ('工作的城市',['杭州','武汉','苏州','西安','南京','厦门'],'fact'),
  ('喜欢的运动',['游泳','羽毛球','骑行','登山','乒乓球','慢跑'],'preference'),
  ('常用的文件格式',['Markdown','纯文本','CSV','JSON','SVG','PNG'],'preference'),
  ('习惯的工作时段',['上午','下午','晚上','清晨','午后','晚饭后'],'preference'),
  ('周末的爱好',['园艺','绘画','徒步','陶艺','摄影','烘焙'],'preference'),
 ],
 'dev':[
  ('使用的键盘布局',['QWERTY','Dvorak'],'fact'),('喜欢的播客主题',['天文学','建筑史'],'preference'),
  ('需要的字幕语言',['法语','德语'],'preference'),('乐队的名字',['北风','回声'],'fact'),
 ],
 'test':[
  ('收藏的主题',['矿石','邮票'],'preference'),('常用的地图应用',['高德地图','百度地图'],'fact'),
  ('喜欢的茶类',['乌龙茶','白茶'],'preference'),('书桌的材质',['胡桃木','竹子'],'fact'),
 ]}
TEMPLATES={
 'train':['请记住，我{field}是{value}。','补充一条个人资料：{field}——{value}。','以后交流时可以用上这条信息：我{field}是{value}。'],
 'dev':['之前没告诉过你：我{field}是{value}，之后请记住。'],
 'test':['说件关于我的事，{field}是{value}。以后聊起这个就按这条来。']}


def candidate(field,value,kind,scope,quote):
    return {'key':field,'title':field,'value':value,'kind':kind,'scope':scope,'quote':quote}


def build():
    out=HERE/'data'
    for split,fields in FIELDS.items():
        rows=[]
        for index,(field,values,kind) in enumerate(fields):
            for v,value in enumerate(values):
                for p,template in enumerate(TEMPLATES[split]):
                    scope='global' if v%2==0 else '个人事项'
                    text=template.format(field=field,value=value)
                    item=candidate(field,value,kind,scope,text)
                    initial=[] if p%2==0 else [candidate('饮品','温水','preference',scope,'温水')]
                    rows.append({'id':f'{split}-first-{index}-{v}-{p}','scope':scope,'initial':initial,'text':text,
                        'target':{'items':[item]},'checks':[{'contains':[value],'kind':[kind,'fact','preference']}],'count':1})
                    # Same subject but explicit correction, requiring a stable existing key.
                    previous=values[(v+1)%len(values)]
                    correction=f'更正一下，{field}应该是{value}，不再是{previous}。'
                    old=candidate(field,previous,kind,scope,previous)
                    rows.append({'id':f'{split}-change-{index}-{v}-{p}','scope':scope,'initial':[old],'text':correction,
                        'target':{'items':[candidate(field,value,kind,scope,correction)]},
                        'checks':[{'key':field,'contains':[value],'forbid':[previous],'kind':[kind,'fact','preference']}],'count':1})
        # Multi-attribute first messages are not reducible to one repeated field.
        for index in range(len(fields)):
            field,values,kind=fields[index];f2,v2,k2=fields[(index+1)%len(fields)]
            for v in range(len(values)):
                a=values[v];b=v2[v%len(v2)]
                text=f'再补充两点：我{field}是{a}，{f2}是{b}。请都记住。'
                rows.append({'id':f'{split}-multi-{index}-{v}','scope':'global','initial':[],'text':text,
                    'target':{'items':[candidate(field,a,kind,'global',text),candidate(f2,b,k2,'global',text)]},
                    'checks':[{'contains':[a],'kind':['preference','fact']},{'contains':[b],'kind':['preference','fact']}],'count':[1,2]})
        (out/f'newfacts_{split}.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
        print(split,len(rows))


def data(split):
    return [json.loads(s) for s in (HERE/'data'/f'newfacts_{split}.jsonl').read_text(encoding='utf-8').splitlines()]


def prompt(row):
    return messages({'current_message':{'text':row['text']},'scope':row['scope'],'existing_memory':row['initial'],
                     'recent_user_messages':[{'text':row['text']}]})


if __name__=='__main__':build()
