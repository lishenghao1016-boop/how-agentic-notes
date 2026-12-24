"""Download the fixed base model or the published Feya LoRA adapter."""
import argparse
import hashlib
import json
from pathlib import Path


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trained', action='store_true', help='Download the selected LoRA adapter instead of the base')
    parser.add_argument('--source', choices=('huggingface', 'modelscope'), default='huggingface', help='Download source for the base model or trained adapter')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    output = args.output or Path('models/writer' if args.trained else 'models/base')
    if args.trained:
        spec = json.loads(Path(__file__).with_name('trained_model.json').read_text(encoding='utf-8'))
    else:
        spec = {'repo': 'Qwen/Qwen3-4B-Instruct-2507',
                'revision': 'cdbee75f17c01a7cc42f958dc650907174af0554'}
    output.mkdir(parents=True, exist_ok=True)
    receipt = output / 'download-source.json'
    if receipt.exists() and json.loads(receipt.read_text(encoding='utf-8')) != spec:
        parser.error('This directory contains another model revision; choose a new directory.')
    # Existing base downloads from the earlier downloader may be resumed.
    if args.trained and not receipt.exists() and any(output.iterdir()):
        parser.error('Use an empty directory for the adapter, separate from the base model.')
    receipt.write_text(json.dumps(spec, indent=2), encoding='utf-8')
    if args.source == 'modelscope':
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from model_assets import download_modelscope, download_base_modelscope
        if args.trained:
            download_modelscope(spec['repo'], spec['files'], output)
        else:
            download_base_modelscope(spec, output)
    else:
        from huggingface_hub import snapshot_download
        snapshot_download(spec['repo'], revision=spec['revision'], local_dir=output,
                          allow_patterns=list(spec['files']) if args.trained else
                          ['*.json', '*.safetensors', '*.txt', '*.jinja', 'LICENSE', 'README.md'])
    if args.trained:
        for name, expected in spec['files'].items():
            path = (output / name).resolve()
            if not path.is_relative_to(output.resolve()) or not path.is_file() or digest(path) != expected:
                raise RuntimeError(f'Download verification failed: {name}')
    print(json.dumps({'repo': spec['repo'], 'revision': spec['revision'],
                      'output': str(output.resolve()), 'source': args.source,
                      'kind': 'adapter' if args.trained else 'base'}, indent=2))


if __name__ == '__main__':
    main()
