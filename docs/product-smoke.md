<!--
Dosya Yolu: REPO_ROOT/docs/product-smoke.md
Amac: Nova10 gercek runtime kabul kaniti
Modul - Markdown
Version: 0.1.0
Aciklama: Temiz checkout, gercek runtime ve test sonucu
Bagimli Oldugu Katman: Documentation | Test
-->
# Full-checkout product baseline (2026-12-28)

GOAL: complete the current Nova10 product flow and make the web application
usable without rewriting the imported working modules. CANONICAL_ENTRYPOINT:
`nova10`. REPO_BRANCH: existing feat/nova9-revision, draft PR #4. Baseline
`83d240001cb455f24f9dbbb7d137a25272f8ed79`, clean full checkout. No Nova9,
main, provider, execution authority or release changes.

Actual Linux 2026-12-28 verification using Rust 1.85.1, Python 3.12.16
(PyYAML 6.0.3, psutil 7.2.2), Node 24.24.0 and the existing lock files:
- Python full checkout discovery: baseline 533 PASS / 1 SKIP; after fix
  534 PASS / 1 SKIP (535 discovered); pre-existing ResourceWarning.
- Rust workspace locked: 135 PASS / 4 ignored; experimental-auth workspace
  220 PASS / 27 ignored; separate trusted-Python worker/proof tests 2/2
  and 20/20 PASS. Both Clippy modes PASS. rustfmt initially failed for one
  array formatting difference, fixed without semantic change.
- Locked npm install, static contract, 10/10 unit tests and actual
  TypeScript/Vite build (54 modules) PASS.
- Real default canonical CLI check-config and run --once PASS:
  authenticated loopback readiness, OBSERVING, STOPPED, temporary OS data.
- Real default canonical CLI with built WebUI: initial pairing and CRUD
  PASS but immediate restart FAILED with NOVA10_CONTROL_PLANE_PORT_IN_USE.
  Root cause: Linux closed TCP connections remain in TIME_WAIT with reuse
  disabled. Restrict SO_REUSEADDR to Linux, keep SO_REUSEPORT disabled;
  Windows behavior unchanged. Real HTTP regression confirms parallel
  listener rejection and successful restart on the same port.
- Repeatable Linux-only `tools/verify_product_smoke.py` PASS through two
  actual CLI processes, built assets, one-time pairing, cookie-only
  denial, project/conversation create/read/update/restart persistence,
  confirmed delete/unlink, logout and shutdown. No mock backend or
  production data; temporary state only. No credentials logged.

This establishes a real read-only/observation runtime and local web
workspace smoke, not a finished AI product. Next: qualify actual
browser behavior and model/chat integration through the existing provider
and authority boundary; preserve memory grant and default deny. Real
model, AURA effects, full platform matrix, Windows, native full lifecycle
and full CI/security acceptance remain NOT RUN. No main merge/release.
