# Dosya Yolu: REPO_ROOT/scripts/compare_bilge_tokenizers.py
# Amac: BILGE ve Nemotron yerel tokenizer verimliligini karsilastirir
# Modul - Python Tool
# Version: 0.4.0
# Aciklama: Gelistirme olcumu; model, ag, otomatik aktivasyon yok
# Bagimli Oldugu Katman: Test

import argparse
import hashlib
import json
import re
import stat
import sys
from importlib.metadata import version
from pathlib import Path

MAX_ARTIFACT_BYTES = 64 * 1024 * 1024
MAX_TEXT_BYTES = 16384


# @dev-id NOVA10-BILGE-TOKENIZER-010
# @purpose Load only a previously approved local tokenizer JSON.
# @reason Model vocabularies are not interchangeable; no remote Python code.
def load_tokenizer(path, sha256, *, engine=None):
    path = Path(path)
    if (not path.is_absolute() or path.name != 'tokenizer.json'
            or not isinstance(sha256, str) or not re.fullmatch(r'[0-9a-f]{64}', sha256)):
        raise ValueError('TOKENIZER_ARTIFACT_INVALID')
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400
            or not 1 <= info.st_size <= MAX_ARTIFACT_BYTES):
        raise ValueError('TOKENIZER_ARTIFACT_INVALID')
    with path.open('rb') as stream:
        raw = stream.read(MAX_ARTIFACT_BYTES + 1)
    if len(raw) != info.st_size or hashlib.sha256(raw).hexdigest() != sha256:
        raise ValueError('TOKENIZER_DIGEST_MISMATCH')
    if engine is None:
        from tokenizers import Tokenizer
        if version('tokenizers') == '1.0.0':
            # v1 separates the mutable specification from the compiled engine.
            spec = Tokenizer.from_str(raw.decode('utf-8', errors='strict'))
            spec.truncation = None
            spec.padding = None
            return spec.compile()
        engine = Tokenizer.from_str
    tokenizer = engine(raw.decode('utf-8', errors='strict'))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return tokenizer


# @dev-id NOVA10-BILGE-TOKENIZER-020
# @purpose Compare raw text token counts independently for each model.
# @reason BILGE token IDs/counts must not be used as Nemotron context budgets.
def compare(cases, bilge, nemotron):
    return _measure(cases, {'bilge': bilge, 'nemotron': nemotron})


def _measure(cases, engines):
    counts = dict.fromkeys(engines, 0)
    seen = set()
    categories = {}
    text_bytes = 0
    for case in cases:
        case_id, prompt = case['id'], case['prompt']
        if (not isinstance(case_id, str) or not case_id or case_id in seen
                or not isinstance(prompt, str) or not prompt.strip()
                or len(prompt.encode('utf-8')) > MAX_TEXT_BYTES):
            raise ValueError('TOKENIZER_CASE_INVALID')
        category = case.get('category', 'uncategorized')
        if not isinstance(category, str) or not category:
            raise ValueError('TOKENIZER_CASE_INVALID')
        group = categories.setdefault(category, {'cases': 0, **dict.fromkeys(engines, 0)})
        group['cases'] += 1
        text_bytes += len(prompt.encode('utf-8'))
        seen.add(case_id)
        for name, tokenizer in engines.items():
            ids = tokenizer.encode(prompt, add_special_tokens=False).ids
            if not ids:
                raise ValueError('TOKENIZER_EMPTY_ENCODING')
            counts[name] += len(ids)
            group[name] += len(ids)
    if not seen:
        raise ValueError('TOKENIZER_CASE_INVALID')
    return {'case_count': len(seen), 'utf8_bytes': text_bytes,
            'raw_text_tokens': counts, 'by_category': categories,
            'bilge_to_nemotron_ratio': (counts['bilge'] / counts['nemotron']
                                       if len(engines) == 2 else None),
            'scope': 'development_raw_text_only', 'qualification': 'NOT_EVALUATED',
            'automatic_activation': False}


SIDES = ('bilge', 'nemotron')


def load_cases():
    from evaluate_bilge import load_cases as load_development_cases
    return load_development_cases()


# @dev-id NOVA10-BILGETOKEN-030
# @purpose Bind a development report to the exact local artifacts and engine.
# @reason Counts without pinned identity cannot be compared reproducibly.
# @contract Operator-supplied metadata is not publisher provenance or license approval.
def benchmark(args):
    if args.mode not in ('paired', *SIDES):
        raise ValueError('TOKENIZER_MODE_INVALID')
    sides = SIDES if args.mode == 'paired' else (args.mode,)
    artifacts = {}
    for side in SIDES:
        fields = tuple(getattr(args, side + '_' + field)
                       for field in ('file', 'model', 'revision', 'sha256'))
        if side not in sides:
            if any(field is not None for field in fields):
                raise ValueError('TOKENIZER_UNUSED_ARTIFACT')
            continue
        if not all(isinstance(field, str) and field for field in fields):
            raise ValueError('TOKENIZER_ARTIFACT_METADATA_INVALID')
        model = getattr(args, side + '_model')
        revision = getattr(args, side + '_revision')
        digest = getattr(args, side + '_sha256')
        path = Path(getattr(args, side + '_file'))
        if (not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', model)
                or not re.fullmatch(r'[0-9a-f]{40}', revision)
                or not re.fullmatch(r'[0-9a-f]{64}', digest)
                or not path.is_absolute() or path.name != 'tokenizer.json'):
            raise ValueError('TOKENIZER_ARTIFACT_METADATA_INVALID')
        artifacts[side] = {'model': model, 'revision': revision, 'sha256': digest}
    if len(sides) == 2 and artifacts['bilge']['model'] == artifacts['nemotron']['model']:
        raise ValueError('TOKENIZER_MODEL_IDENTITY_CONFLICT')
    if version('tokenizers') != args.engine_version:
        raise ValueError('TOKENIZER_ENGINE_VERSION_MISMATCH')
    cases, dataset_digest = load_cases()
    tokenizers = {side: load_tokenizer(getattr(args, side + '_file'), artifacts[side]['sha256'])
                  for side in sides}
    result = _measure(cases.values(), tokenizers)
    result.update({'schema_version': 1 if args.mode == 'paired' else 2, 'artifacts': artifacts,
                   'engine': {'name': 'tokenizers', 'version': args.engine_version},
                   'dataset_sha256': dataset_digest, 'provenance': 'OPERATOR_DECLARED',
                   'special_tokens': False, 'padding': False, 'truncation': False})
    if args.mode != 'paired':
        result['measurement_mode'] = args.mode + '_only'
    return result


def parser():
    command = argparse.ArgumentParser(description='Offline development tokenizer comparison; no model activation.')
    command.add_argument('--mode', choices=('paired', *SIDES), default='paired')
    for side in SIDES:
        for field in ('file', 'model', 'revision', 'sha256'):
            command.add_argument('--' + side + '-' + field)
    command.add_argument('--engine-version', required=True)
    return command


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result = benchmark(args)
    except Exception:
        # Do not echo artifact paths, engine diagnostics or corpus contents.
        print('TOKENIZER_BENCHMARK_FAILED: check approved local artifacts and pinned engine', file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=True, sort_keys=True, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
