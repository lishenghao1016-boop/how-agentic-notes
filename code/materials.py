"""Locate and verify the shared learning resources; never download during an experiment."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / 'resources'
VERSION = '2026.12.03-r2'
MANIFEST_SHA256 = '98139099d0d91009bc664e6034bf84d6c65014fe80f2ae99a4b5d39262d8525f'


def resource_path(relative):
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT.resolve()):
        raise ValueError('资源路径必须位于 resources 目录内')
    if not path.exists():
        raise FileNotFoundError(
            f'缺少配套材料：{path}\n'
            '请按 code/MATERIALS.md 下载统一资源包，将 resources 解压到与 code 同级的位置。')
    return path


def verify():
    manifest_path = resource_path('MANIFEST.json')
    if hashlib.sha256(manifest_path.read_bytes()).hexdigest() != MANIFEST_SHA256:
        raise ValueError('材料清单与代码版本不一致，请按 code/MATERIALS.md 下载对应版本。')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    failures = []
    for item in manifest['files']:
        path = ROOT / item['path']
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
            failures.append(item['path'])
    if failures:
        raise ValueError('材料缺失或内容变化：\n' + '\n'.join(failures))
    print(f"材料准备完成：版本 {VERSION}，已校验 {len(manifest['files'])} 个文件。")


if __name__ == '__main__':
    try:
        verify()
    except (FileNotFoundError, ValueError) as error:
        raise SystemExit(str(error)) from None
