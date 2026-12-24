"""One entry point; each stage remains readable as its own Python program."""
import subprocess
import sys
from pathlib import Path

COMMANDS={'prepare':'prepare_data.py','check-data':'check_data.py','download':'download_model.py','baseline':'evaluate.py',
          'train':'train.py','evaluate':'evaluate.py','serve':'serve.py','transfer':'transfer_cases.py'}

if __name__=='__main__':
    if len(sys.argv)<2 or sys.argv[1] not in COMMANDS:
        print('用法：python run.py {prepare|check-data|download|baseline|train|evaluate|serve|transfer} [对应参数]')
        raise SystemExit(0 if len(sys.argv)<2 else 2)
    raise SystemExit(subprocess.call([sys.executable,str(Path(__file__).with_name(COMMANDS[sys.argv[1]])),*sys.argv[2:]],
                                    cwd=Path(__file__).parent))
