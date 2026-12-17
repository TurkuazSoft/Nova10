# Dosya Yolu: REPO_ROOT/scripts/compare_bilge_tokenizers.py
# Amac: BILGE ve Nemotron yerel tokenizer verimliligini karsilastirir
# Modul - Python Tool
# Version: 0.1.0
# Aciklama: Gelistirme olcumu; model, ag, otomatik aktivasyon yok
# Bagimli Oldugu Katman: Test

import hashlib
import re
import stat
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
        engine = Tokenizer.from_str
    tokenizer = engine(raw.decode('utf-8', errors='strict'))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return tokenizer


# @dev-id NOVA10-BILGE-TOKENIZER-020
# @purpose Compare raw text token counts independently for each model.
# @reason BILGE token IDs/counts must not be used as Nemotron context budgets.
def compare(cases, bilge, nemotron):
    counts = {'bilge': 0, 'nemotron': 0}
    seen = set()
    for case in cases:
        case_id, prompt = case['id'], case['prompt']
        if (not isinstance(case_id, str) or not case_id or case_id in seen
                or not isinstance(prompt, str) or not prompt.strip()
                or len(prompt.encode('utf-8')) > MAX_TEXT_BYTES):
            raise ValueError('TOKENIZER_CASE_INVALID')
        seen.add(case_id)
        for name, tokenizer in (('bilge', bilge), ('nemotron', nemotron)):
            ids = tokenizer.encode(prompt, add_special_tokens=False).ids
            if not ids:
                raise ValueError('TOKENIZER_EMPTY_ENCODING')
            counts[name] += len(ids)
    if not seen:
        raise ValueError('TOKENIZER_CASE_INVALID')
    return {'case_count': len(seen), 'raw_text_tokens': counts,
            'bilge_to_nemotron_ratio': counts['bilge'] / counts['nemotron'],
            'scope': 'development_raw_text_only', 'qualification': 'NOT_EVALUATED',
            'automatic_activation': False}
