"""Reapply the audited checker to saved predictions. No new model calls."""
import argparse
import json
from pathlib import Path
from common import load,grade


def main(path,split):
    root=Path(path);stories={s['id']:s for s in load(split)}
    rows=[json.loads(x) for x in (root/'predictions.jsonl').read_text(encoding='utf-8').splitlines()]
    for r in rows:
        s=stories[r['conversation']];t=s['turns'][r['turn']]
        g=grade(r['output']['text'],s,t,r['input']['existing_memory'])
        if not r['output']['finished']:g['passed']=False;g['errors'].append('incomplete_request')
        r['audited_grade']=g
    summary={'checker':'v2: permits unchanged reaffirmation and the ambiguous dev style request',
        'turns':len(rows),'passed':sum(x['audited_grade']['passed'] for x in rows),
        'all_turns_passed':sum(all(x['audited_grade']['passed'] for x in rows if x['conversation']==sid)
                               for sid in {x['conversation'] for x in rows})}
    (root/'audited.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    (root/'audited_predictions.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('path');p.add_argument('--split',default='dev');a=p.parse_args();main(a.path,a.split)
