"""Build transparent, authored conversations. No API-generated gold labels.

Split by activity domain AND wording family before expanding numeric variants.
The numeric variants are correlated examples, not independent real users.
"""
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent

# Domain, action, unit, an established condition, an alternative, a protected fact.
DOMAINS={
 'train':[
  ('读书','读书','分钟','晚上','早上','使用纸质书'),
  ('散步','散步','分钟','公园','河边','不带耳机'),
  ('写作','写作','字','电脑','纸笔','先写提纲'),
  ('英语','背单词','个','午休','睡前','复习后再学新词'),
  ('游泳','游泳','米','室内泳池','室外泳池','先热身'),
  ('摄影','拍照','张','街景','植物','不拍陌生人的脸'),
  ('钢琴','练琴','分钟','下午','上午','使用耳机'),
  ('整理','整理文件','份','按项目归档','按月份归档','保留原始文件'),
  ('跑步','慢跑','分钟','跑道','绿道','开始前做拉伸'),
  ('速写','画速写','张','铅笔','炭笔','不使用橡皮'),
 ],
 'dev':[
  ('听书','听书','分钟','通勤时','晚饭后','听完记一句感想'),
  ('练字','练字','行','钢笔','毛笔','保留练习日期'),
  ('瑜伽','练瑜伽','分钟','客厅','阳台','结束后放松'),
  ('朗读','朗读','段','早饭后','午饭后','录音留作对照'),
 ],
 'test':[
  ('园艺','照看植物','盆','阳台','庭院','逐盆检查土壤'),
  ('编曲','练习编曲','分钟','键盘','平板','保存工程文件'),
  ('观鸟','观察鸟类','分钟','湖边','林地','保持距离'),
  ('烘焙','练习揉面','分钟','手工揉面','厨师机揉面','记录面团状态'),
 ]}

PHRASES={
 'train':[
  ('{topic}这件事，工作日改成{n}{unit}，周末不变。','我在考虑把{old}改为{alt}，还没定，原安排先不动。','想好了，就用{alt}；原来的时长和数量不改。','同事说他工作日做{other}{unit}，那是他的安排，我的不用改。','这些安排都是什么原理？'),
  ('调整一下{topic}：平日只做{n}{unit}，双休日照旧。','关于{old}，我有点想试{alt}，但只是想法。','我决定采用{alt}了，其余安排保持原样。','朋友每天做{other}{unit}，不代表我也要这样。','谢谢，今天就聊到这里。'),
  ('{topic}计划里的工作日数量换成{n}{unit}，周末沿用旧值。','{alt}也许更好？先记为待定，暂时仍用{old}。','关于待定的选择，我现在确定用{alt}，别的要求照旧。','别把室友的{other}{unit}写成我的目标。','你觉得这种安排容易坚持吗？'),
  ('更新我的{topic}要求：周一到周五{n}{unit}，周六日不调整。','我还在犹豫{alt}，没有确认，{old}先继续。','不犹豫了，改用{alt}，数量、时长不变。','看到别人做{other}{unit}的帖子，只是分享，不是要修改我的安排。','为什么要保留之前的要求？'),
  ('我的{topic}只改平日部分：{n}{unit}。周末那条仍然有效。','{old}与{alt}之间我还没有做出新决定。','刚才提到的{alt}我确认采用了，其余不变。','家人计划做{other}{unit}，我没有这个计划。','这类习惯如何养成？'),
  ('{topic}的周一至周五改为{n}{unit}；双休继续按原计划。','想过换成{alt}，但请先别动已确认的{old}。','确定换成{alt}，其他条件继续保留。','有人建议{other}{unit}，我不采纳。','先这样吧，辛苦了。'),
 ],
 'dev':[
  ('帮我修订{topic}安排，工作日现在是{n}{unit}，双休日不用修。','如果从{old}换成{alt}会怎样？我还没想好，不能当作新决定。','刚才的选择落定了：{alt}。只动这个条件。','别人说自己做{other}{unit}，那句话不是在描述我。','这些内容能不能讲得容易懂一点？'),
  ('我重新看过{topic}的目标：平时{n}{unit}合适，周末还是之前那样。','{alt}是一个备选；{old}仍是当前方案。','备选的{alt}现在转为正式选择，其他不动。','看到朋友的{other}{unit}记录，转述一下而已。','好的，谢谢你的帮助。'),
 ],
 'test':[
  ('{topic}需要微调，周一至周五执行{n}{unit}，休息日保留先前的量。','我正在权衡{alt}，还不能说取代了{old}。','现在可以定下来了，采用{alt}，只变这一项。','今天听说有人完成{other}{unit}，我的目标没有随之改变。','能解释一下这样安排的理由吗？'),
  ('有关{topic}，我确定把平日的量定在{n}{unit}；周末沿用上次的约定。','从{old}换到{alt}只是候选方案，尚未批准。','批准刚才候选的{alt}，其余约定继续有效。','同伴把自己的目标设成{other}{unit}，请别混淆到我这里。','明白了，我们先暂停聊天吧。'),
 ]}


def item(key,title,value,kind,scope,quote):
    return dict(key=key,title=title,value=value,kind=kind,scope=scope,quote=quote)


def build():
    out=HERE/'data';out.mkdir(exist_ok=True)
    counts={};all_texts=set()
    for split,domains in DOMAINS.items():
        stories=[]
        for d,(topic,action,unit,old,alt,protected) in enumerate(domains):
            for p,phrases in enumerate(PHRASES[split]):
                for variant in range(6 if split=='train' else 2):
                    # Test numbers and domain labels are not training substitutions.
                    n={'train':[10,15,20,25,30,35],'dev':[12,18],'test':[16,24]}[split][variant]
                    if unit in ('盆','张','段','份'):n=max(1,n//5)
                    if unit in ('字','米'):n*=10
                    weekend=n+8;before=n+4;other=n+19
                    scope=topic+'安排';key=f'{topic}_计划';pending_key=f'{key}_备选'
                    initial=f'工作日{action}{before}{unit}；周末{action}{weekend}{unit}；{old}；{protected}'
                    memory=[item(key,topic+'安排',initial,'preference',scope,initial)]
                    # An unrelated established fact must survive all five turns.
                    unrelated=item('reply_style','回复方式','不要使用表情符号','preference',scope,'不要使用表情符号')
                    memory.append(unrelated)
                    values=dict(topic=topic,n=n,unit=unit,old=old,alt=alt,other=other)
                    texts=[s.format(**values) for s in phrases]
                    new=f'工作日{action}{n}{unit}；周末{action}{weekend}{unit}；{old}；{protected}'
                    final=f'工作日{action}{n}{unit}；周末{action}{weekend}{unit}；{alt}；{protected}'
                    targets=[
                      [item(key,topic+'安排',new,'preference',scope,texts[0])],
                      [item(pending_key,topic+'备选',f'考虑改为{alt}，尚未决定','pending',scope,texts[1])],
                      [item(key,topic+'安排',final,'preference',scope,texts[2]),
                       item(pending_key,topic+'备选',f'已决定采用{alt}','fact',scope,texts[2])],
                      [],[]]
                    # Alternative key is allowed on first creation, then must be reused.
                    story={'id':f'{split}-{d:02d}-{p}-{variant}','family':f'{split}-wording-{p}',
                        'domain':topic,'scope':scope,'initial':memory,'turns':[]}
                    for t,(text,target) in enumerate(zip(texts,targets)):
                        assert text not in all_texts or t>0
                        if t==0:all_texts.add(text)
                        story['turns'].append({'text':text,'target':{'items':target},
                            'check':{'key':key,'pending_key':pending_key,'n':n,'weekend':weekend,
                                     'unit':unit,'old':old,'alt':alt,'protected':protected,'turn':t}})
                    stories.append(story)
        path=out/f'{split}.jsonl'
        path.write_text(''.join(json.dumps(s,ensure_ascii=False)+'\n' for s in stories),encoding='utf-8')
        counts[split]={'conversations':len(stories),'turns':sum(len(s['turns']) for s in stories),
                       'domains':len(domains),'wording_families':len(PHRASES[split]),
                       'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    (out/'manifest.json').write_text(json.dumps({'provenance':'教材人工编写的受控中文对话；不含真实用户隐私，也不是公开基准成绩。',
        'split':'活动领域、措辞家族和参数范围均分离；同一完整对话不会跨集合。',
        'limitations':'模板变体相关；只验证局部修改、未决事项、确认、第三方信息和闲聊；不代表开放域记忆水平。',
        'counts':counts},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(counts,ensure_ascii=False,indent=2))


if __name__=='__main__':
    build()
    from prepare_newfacts import build as build_newfacts
    build_newfacts()
