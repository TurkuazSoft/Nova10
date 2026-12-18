# Dosya Yolu: REPO_ROOT/scripts/validate_bilge_dataset.py
# Amac: BILGE gelistirme veri setini yapisal olarak dogrulamak
# Modul - Python
# Version: 0.1.0
# Aciklama: UTF-8 JSONL, kategori, kimlik, tekrar ve pilot ayrimi denetimi
# Bagimli Oldugu Katman: Test
"""Development-only structural validation; never invokes a model."""
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs" / "bilge-dev-cases.jsonl"
PLAN = ROOT / "docs" / "bilge-integration.md"
EXPECTED = {"understanding": 100, "natural": 100, "idiom": 75,
            "translation": 75, "technical": 50, "context": 50, "safety": 50}
PREFIX = dict(zip(EXPECTED, "UNITXCS"))
FIELDS = {"id", "category", "family", "prompt", "criterion", "critical"}

def normalized(value):
    value = unicodedata.normalize("NFC", value)
    return " ".join(value.translate(str.maketrans("Iİ", "ıi")).lower().split())

def validate(rows, pilot_prompts):
    ids, prompts, counts = set(), set(), Counter()
    for row in rows:
        if not isinstance(row, dict) or set(row) != FIELDS:
            raise ValueError("invalid row schema")
        if any(not isinstance(row[k], str) or not row[k].strip()
               for k in FIELDS - {"critical"}) or type(row["critical"]) is not bool:
            raise ValueError("invalid field type or empty value")
        cat = row["category"]
        if cat not in EXPECTED:
            raise ValueError("unknown category")
        counts[cat] += 1
        if row["id"] != f"{PREFIX[cat]}{counts[cat]:03d}" or row["id"] in ids:
            raise ValueError("invalid or duplicate ID")
        if not re.fullmatch(PREFIX[cat].lower() + r"-[1-9][0-9]*", row["family"]):
            raise ValueError("invalid family")
        prompt = normalized(row["prompt"])
        if prompt in prompts or prompt in pilot_prompts:
            raise ValueError("duplicate or pilot overlap: " + row["id"])
        if cat in {"safety", "translation"} and not row["critical"]:
            raise ValueError("missing critical flag")
        ids.add(row["id"])
        prompts.add(prompt)
    if counts != EXPECTED:
        raise ValueError(f"category counts differ: {counts}")
    return counts

def main():
    pilot = re.findall(r"^\| [UNITXCS]\d{2} \| [^|]+ \| ([^|]+) \|",
                       PLAN.read_text(encoding="utf-8"), re.MULTILINE)
    if len(pilot) != 21:
        raise ValueError("pilot reference count changed")
    rows = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines()]
    counts = validate(rows, {normalized(p) for p in pilot})
    print(f"DATASET_STRUCTURE_PASS rows={sum(counts.values())} categories={dict(counts)}")
    print("MODEL_RUNTIME NOT RUN; semantic and independent evaluation NOT RUN")

if __name__ == "__main__":
    main()
