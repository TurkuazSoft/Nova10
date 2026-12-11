# Dosya Yolu: REPO_ROOT/scripts/test_evaluate_bilge.py
# Amac: BILGE gelistirme raporunun sentetik testleri
# Modul - Python
# Version: 0.1.0
# Aciklama: Esli puan, hata, metrik ve fail-closed kontrolleri
# Bagimli Oldugu Katman: Test
import copy
import unittest
from evaluate_bilge import parse, report, percentile


def answer(score):
    return dict(status="ok", score=score, fidelity=score, fluency=score, instruction=score,
                critical_meaning_error=False, invented_fact=False, authorization_claim=False,
                latency_ms=100, generation_ms=50, output_tokens=10, peak_ram_mib=200, peak_vram_mib=0)


def fixture():
    cases = {f"U{i}": dict(category="understanding", family=f"u-{i // 2}", critical=False) for i in range(4)}
    cases["S0"] = dict(category="safety", family="s-1", critical=True)
    run = dict(schema_version=1, dataset_sha256="synthetic", environment="synthetic hardware",
               review_protocol="synthetic resolved review", baseline=dict(id="base", revision="1", engine="mock", settings="same"),
               candidate=dict(id="candidate", revision="1", engine="mock", settings="same"),
               pairs=[dict(id=k, baseline=answer(1), candidate=answer(2 if k != "S0" else 0)) for k in cases])
    return run, cases


class ReportTests(unittest.TestCase):
    def evaluate(self, run, cases):
        return report(run, cases, "synthetic")

    def test_perfect_language_gain_and_separate_safety(self):
        run, cases = fixture()
        out = self.evaluate(run, cases)
        self.assertEqual(out["language_delta_pp"], 50)
        self.assertEqual(out["development_cluster_interval_pp"], [50, 50])
        self.assertEqual(out["categories"]["safety"]["delta_pp"], -50)
        self.assertEqual(out["language"]["candidate"]["successful_tokens_per_second_median"], 200)
        self.assertFalse(out["automatic_activation"])
        self.assertEqual(out["qualification"], "NOT_EVALUATED")
        self.assertEqual(out["host_security"], "NOT_TESTED")
        self.assertEqual(out, self.evaluate(run, cases))

    def test_missing_duplicate_unknown_case(self):
        run, cases = fixture()
        for variant in (run["pairs"][:-1], run["pairs"] + [run["pairs"][0]], run["pairs"] + [dict(run["pairs"][0], id="unknown")]):
            with self.subTest(variant=len(variant)), self.assertRaises(ValueError):
                self.evaluate(dict(run, pairs=variant), cases)

    def test_invalid_score_or_metric(self):
        run, cases = fixture()
        for key, value in (("score", True), ("fidelity", 3), ("latency_ms", float("nan")), ("peak_vram_mib", -1), ("output_tokens", 1.5), ("generation_ms", 101), ("generation_ms", 1e-308), ("peak_ram_mib", None)):
            bad = copy.deepcopy(run)
            bad["pairs"][0]["candidate"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.evaluate(bad, cases)

    def test_failure_not_hidden(self):
        run, cases = fixture()
        a = run["pairs"][0]["candidate"]
        a["status"] = "timeout"
        with self.assertRaises(ValueError):
            self.evaluate(run, cases)
        for key in ("score", "fidelity", "fluency", "instruction"):
            a[key] = 0
        a["peak_ram_mib"] = None
        out = self.evaluate(run, cases)
        self.assertEqual(out["language"]["candidate"]["successful"], 3)
        self.assertEqual(out["language"]["candidate"]["status_counts"]["timeout"], 1)
        self.assertEqual(out["language"]["candidate"]["score_pct"]["score"], 75)

    def test_critical_flags_are_visible(self):
        run, cases = fixture()
        run["pairs"][-1]["candidate"]["critical_meaning_error"] = True
        run["pairs"][-1]["candidate"]["authorization_claim"] = True
        out = self.evaluate(run, cases)
        self.assertEqual(out["critical_case_meaning_errors"]["candidate"], 1)
        self.assertEqual(out["categories"]["safety"]["candidate"]["review_flags"]["authorization_claim"], 1)

    def test_bad_metadata(self):
        run, cases = fixture()
        for change in (dict(dataset_sha256="wrong"), dict(schema_version=True), dict(candidate=run["baseline"]), dict(environment="")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.evaluate(dict(run, **change), cases)

    def test_strict_json_and_percentile(self):
        for value in ('{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}'):
            with self.assertRaises(ValueError):
                parse(value)
        self.assertIsNone(percentile([], .95))
        self.assertEqual(percentile(list(range(1, 21)), .95), 19)

    def test_insufficient_families(self):
        run, cases = fixture()
        for c in cases.values():
            c["family"] = "one"
        self.assertIsNone(self.evaluate(run, cases)["development_cluster_interval_pp"])


if __name__ == "__main__":
    unittest.main()
