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

## Real Chromium acceptance (2026-12-28)

Baseline b6120622e332271b2ddfe7e6d11a224bbb6e7531. Clean checkout,
fresh default Rust CLI build and locked Vite build. Browser test uses the
same canonical executable and real HTTP/SQLite server; no mocked routes.
Playwright 1.62.0 with Chrome for Testing headless-shell 151.0.7922.34
(official download transport MD5 matched; SHA-256
3cfc2bd00d1bafcf8a68dc74c9c92bb7150ddc8d26ade948a776316e1cec4f14).
The default system Chromium binary was absent; the browser download
used the official Chrome for Testing artifact instead of a fake browser.

Repeat after building the UI and default CLI as above, using an explicitly
selected trusted Chromium executable. Playwright is test-only, not a
runtime dependency:

```sh
python3 -B -m tools.verify_browser_smoke --binary target/debug/nova10 --chromium /absolute/path/to/chromium
```

The script runs on Linux, requires an unused loopback port 8766, starts
two CLI instances sequentially with a disposable data directory, uses
fresh browser contexts, blocks external requests, and keeps pairing codes
and cookies out of normal output. Actual browser assertions PASS:
- Local pairing opens the React workspace; no admin menu.
- Create a project through its dialog, then create an actual empty
  conversation through the existing New Chat action.
- Reload loses the in-memory proof and fails closed despite a cookie.
- Restart and new pairing preserve the project and conversation; logout
  revokes access. Existing independent HTTP smoke also passed again.
- Project dialog now accurately labels the current SQLite store instead
  of unimplemented PostgreSQL. Duplicate Turkish storage wording fixed.

TypeScript/Vite 54 modules, static contract and 10 unit tests PASS.
No genuine inference, model access, native task execution, memory
disclosure, Windows, browser mobile coverage or full CI/security
acceptance. Next feature: bounded side-effect-free text chat through
the existing API and provider boundary. Browser-authenticated model
inventory and polling must include the current session proof; server
must validate request identity and persist only the authoritative
conversation history. Test fixture explicitly labelled, no default
external provider.
