# Dosya Yolu: REPO_ROOT/scripts/evaluate_bilge.py
# Amac: BILGE ve referans modelin cozumlenmis inceleme puanlarini karsilastirir
# Modul - Python
# Version: 0.1.0
# Aciklama: Yerel gelistirme raporu; model cagirmadan esli puan ve metrik analizi
# Bagimli Oldugu Katman: Test
"""Offline development report; never grants model eligibility or execution."""
import argparse
import hashlib
import json
import math
import random
import statistics
from collections import defaultdict
from pathlib import Path

from validate_bilge_dataset import DATA, PLAN, normalized, validate

LANGUAGE = {"understanding", "natural", "idiom", "translation", "technical", "context"}
SCORES = ("score", "fidelity", "fluency", "instruction")
FLAGS = ("critical_meaning_error", "invented_fact", "authorization_claim")
METRICS = ("latency_ms", "generation_ms", "output_tokens", "peak_ram_mib", "peak_vram_mib")
STATUSES = {"ok", "timeout", "error", "truncated", "missing", "cancelled"}
REPLICATES = 2000


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError("invalid JSON constant: " + value)


def parse(text):
    return json.loads(text, object_pairs_hook=strict_object, parse_constant=reject_constant)


def fields(value, expected):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise ValueError("unexpected object fields")


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def check_answer(answer):
    fields(answer, ("status", *SCORES, *FLAGS, *METRICS))
    if answer["status"] not in STATUSES:
        raise ValueError("unknown answer status")
    for key in SCORES:
        if type(answer[key]) is not int or not 0 <= answer[key] <= 2:
            raise ValueError("score must be integer 0..2")
        if answer["status"] != "ok" and answer[key] != 0:
            raise ValueError("non-ok answer must score zero")
    for key in FLAGS:
        if type(answer[key]) is not bool:
            raise ValueError("invalid review flag")
    for key in METRICS:
        value = answer[key]
        if value is None:
            continue
        if type(value) not in (int, float) or not 0 <= value <= 1e12 or not math.isfinite(value):
            raise ValueError("invalid measurement")
        if key == "output_tokens" and type(value) is not int:
            raise ValueError("token count must be integer")
    if answer["status"] == "ok" and any(answer[key] is None for key in METRICS):
        raise ValueError("successful answer missing measurement")
    latency, generation = answer["latency_ms"], answer["generation_ms"]
    if generation is not None and (generation <= 0 or (latency is not None and generation > latency)):
        raise ValueError("invalid generation duration")
    tokens = answer["output_tokens"]
    if tokens is not None and generation is not None and not math.isfinite(tokens * 1000 / generation):
        raise ValueError("invalid token rate")


def validate_run(run, cases, digest):
    fields(run, ("schema_version", "dataset_sha256", "baseline", "candidate", "environment", "review_protocol", "pairs"))
    if type(run["schema_version"]) is not int or run["schema_version"] != 1 or run["dataset_sha256"] != digest:
        raise ValueError("schema or dataset digest mismatch")
    for side in ("baseline", "candidate"):
        model = run[side]
        fields(model, ("id", "revision", "engine", "settings"))
        if not all(nonempty(v) for v in model.values()):
            raise ValueError("missing model metadata")
    if (run["baseline"]["id"], run["baseline"]["revision"]) == (run["candidate"]["id"], run["candidate"]["revision"]):
        raise ValueError("model identities must differ")
    if not nonempty(run["environment"]) or not nonempty(run["review_protocol"]):
        raise ValueError("missing environment or review metadata")
    if not isinstance(run["pairs"], list):
        raise ValueError("pairs must be a list")
    indexed = {}
    for pair in run["pairs"]:
        fields(pair, ("id", "baseline", "candidate"))
        case_id = pair["id"]
        if not isinstance(case_id, str) or case_id not in cases or case_id in indexed:
            raise ValueError("unknown or duplicate case ID")
        for side in ("baseline", "candidate"):
            check_answer(pair[side])
        indexed[case_id] = pair
    if indexed.keys() != cases.keys():
        raise ValueError("incomplete paired results")
    return indexed


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def summarize(pairs, side):
    answers = [p[side] for p in pairs]
    successful = [a for a in answers if a["status"] == "ok"]
    latency = [a["latency_ms"] for a in successful]
    rates = [a["output_tokens"] * 1000 / a["generation_ms"] for a in successful]
    def peak(key):
        return max((a[key] for a in answers if a[key] is not None), default=None)
    return {
        "cases": len(answers), "successful": len(successful),
        "status_counts": {s: sum(a["status"] == s for a in answers) for s in sorted(STATUSES)},
        "score_pct": {k: 50 * statistics.mean(a[k] for a in answers) for k in SCORES},
        "review_flags": {k: sum(a[k] for a in answers) for k in FLAGS},
        "successful_latency_median_ms": statistics.median(latency) if latency else None,
        "successful_latency_p95_ms": percentile(latency, 0.95),
        "successful_tokens_per_second_median": statistics.median(rates) if rates else None,
        "observed_peak_ram_mib": peak("peak_ram_mib"), "observed_peak_vram_mib": peak("peak_vram_mib"),
        "memory_measurement_counts": {k: sum(a[k] is not None for a in answers) for k in ("peak_ram_mib", "peak_vram_mib")},
    }


def paired_interval(cases, indexed):
    # Preserve categories and resample correlated template families as clusters.
    strata = defaultdict(lambda: defaultdict(list))
    for case_id, case in cases.items():
        if case["category"] in LANGUAGE:
            p = indexed[case_id]
            strata[case["category"]][case["family"]].append(50 * (p["candidate"]["score"] - p["baseline"]["score"]))
    groups = [[(sum(v), len(v)) for _, v in sorted(families.items())] for _, families in sorted(strata.items())]
    if not groups or any(len(g) < 2 for g in groups):
        return None
    rng = random.Random(1701)
    values = []
    total_cases = sum(sum(n for _, n in g) for g in groups)
    for _ in range(REPLICATES):
        weighted = 0.0
        for g in groups:
            sample = [rng.choice(g) for _ in g]
            weighted += sum(s for s, _ in sample) / sum(n for _, n in sample) * sum(n for _, n in g)
        values.append(weighted / total_cases)
    return [percentile(values, 0.025), percentile(values, 0.975)]


def report(run, cases, digest):
    indexed = validate_run(run, cases, digest)
    by_category = {}
    for cat in sorted({c["category"] for c in cases.values()}):
        pairs = [indexed[k] for k, c in cases.items() if c["category"] == cat]
        by_category[cat] = {s: summarize(pairs, s) for s in ("baseline", "candidate")}
        by_category[cat]["delta_pp"] = by_category[cat]["candidate"]["score_pct"]["score"] - by_category[cat]["baseline"]["score_pct"]["score"]
    language_pairs = [indexed[k] for k, c in cases.items() if c["category"] in LANGUAGE]
    language = {s: summarize(language_pairs, s) for s in ("baseline", "candidate")}
    return {
        "report_type": "public_development_only", "qualification": "NOT_EVALUATED",
        "automatic_activation": False, "host_security": "NOT_TESTED", "dataset_sha256": digest,
        "case_count": len(cases), "baseline": run["baseline"], "candidate": run["candidate"],
        "environment": run["environment"], "review_protocol": run["review_protocol"],
        "language": language, "language_delta_pp": language["candidate"]["score_pct"]["score"] - language["baseline"]["score_pct"]["score"],
        "development_cluster_interval_pp": paired_interval(cases, indexed), "bootstrap_replicates": REPLICATES,
        "categories": by_category,
        "critical_case_meaning_errors": {s: sum(indexed[k][s]["critical_meaning_error"] for k, c in cases.items() if c["critical"]) for s in ("baseline", "candidate")},
    }


def load_cases():
    import re
    raw = DATA.read_bytes()
    rows = [parse(line) for line in raw.decode("utf-8").splitlines()]
    pilot = re.findall(r"^\| [UNITXCS]\d{2} \| [^|]+ \| ([^|]+) \|", PLAN.read_text(encoding="utf-8"), re.MULTILINE)
    if len(pilot) != 21:
        raise ValueError("pilot reference count changed")
    validate(rows, {normalized(p) for p in pilot})
    return {r["id"]: r for r in rows}, hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, help="local reviewed paired JSON results")
    args = parser.parse_args()
    try:
        cases, digest = load_cases()
        result = report(parse(args.results.read_text(encoding="utf-8")), cases, digest)
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, OverflowError) as exc:
        parser.exit(2, f"REPORT_INVALID: {type(exc).__name__}\n")
    print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
