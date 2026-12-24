"""After selection, evaluate the frozen best adapter and baseline on the same holdout."""
import argparse
import subprocess
import sys
from pathlib import Path

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--model',required=True);p.add_argument('--adapter',required=True)
    p.add_argument('--output',required=True);a=p.parse_args()
    root=Path(a.output);root.mkdir(parents=True,exist_ok=False)
    for variant,adapter in [('base',None),('trained',a.adapter)]:
        for mode in ('single','rollout'):
            command=[sys.executable,'evaluate.py','--backend','local','--model',a.model,'--split','test',
                     '--output',str(root/f'{variant}-{mode}')]
            if adapter:command+=['--adapter',adapter]
            if mode=='rollout':command+=['--rollout']
            subprocess.run(command,check=True)
