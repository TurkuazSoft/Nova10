<!--
Dosya Yolu: REPO_ROOT/docs/test-policy.md
Amac: Nova10 test envanteri ve tekrar hatasi onleme uygulamasi
Modul - Markdown
Version: 0.1.0
Aciklama: Merkezi standard pinleri, kanonik testler ve kanit saklama
Bagimli Oldugu Katman: Documentation | Test
-->
# Nova10 test and evidence policy

Goal and canonical product entry point remain in [product-smoke.md](product-smoke.md)
and [AGENTS.md](../AGENTS.md). Existing draft PR #4, feat/nova9-revision,
repository ID 1485149105. No parallel CLI/runner, changed required check,
main merge or release. DevStandards main v3.6.0 pin
`95f9ea8361a83fe71d93b470db725437115c9476`; user-requested newer
BURAK-TEST-001/002 candidate PR #43 pin
`536b6be5739f0244a4daf4eb74568dbd713a94d7`; neutral theme candidate PR #41
pin `2afad1d1d34ce7cd88443aeee9f608d53dad33c0`.
Candidate policies are adopted locally, not represented as merged central releases.
MPL policy is not a license change for this repository.

## Persistent suite inventory

- `tools/test-registry.json` is the one canonical suite-level inventory
  (JSON cannot contain metadata comments: purpose = stable reusable test
  definitions; version = 1; layer = Test). Keep IDs stable on rename,
  keep explicitly retired IDs and rationale, never insert verdicts or
  executable commands. A suite entry is not a count of individual assertions.
- Existing Python unittest discovery, Rust Cargo tests and native PowerShell
  verification, Node scripts and four current product smoke scripts are
  the runners. Old version-specific Nova9 verification/smoke examples remain
  in source as historical reference; they are not substituted for Nova10
  product gates. Neither the inventory nor its validator executes a shell
  command from JSON.
- Registry metadata checks: `python -B -m unittest -v tools.test_test_registry`.
  Central candidate JSON Schema validation is separately performed using its
  immutable source, not a network dependency of the product.
- Scope mappings are conservative, intentionally broad until dependency-level
  evidence exists. A missing/new/unmapped dependency widens the matrix.
  Do not use registry filtering to skip the final full suite, native
  qualification, build/format/Clippy, locked dependency review, browser,
  security, migration, packaging/rollback or existing CI. No automatic
  test selection has been installed.
- Existing `docs/product-smoke.md` receipts retain their historical meaning.
  Synthetic provider or Windows identity fixture is not native Windows/model
  acceptance. New commit/runtime or changed artifact requires fresh
  applicable evidence, not a rerendered old PASS.

## Before, during and after a run

1. Identify exact repo, branch, commit and dirty status, expected suite IDs,
   existing artifact/source hashes, tools/runtime/OS/architecture, fixture,
   dependency lock and effective config. Verify trusted binary and assets,
   disk space/permissions, local ports and isolated disposable state before
   expensive steps. A missing prerequisite is NOT_RUN, not product FAIL.
2. Use a unique run ID and new output path. Capture first failed gate, UTC
   time, class (infrastructure/harness/product/artifact/UNKNOWN),
   bounded sanitized command/status/duration, expected versus observed
   result, remaining suite IDs and next minimal diagnostic; no raw secrets,
   pairing codes, customer data or private environment details.
3. Reproduce the smallest relevant failure. Attach a durable regression ID
   to its correction and fail-before/pass-after evidence or explain why
   unavailable. After a second identical gate failure, do not rerun the
   expensive/full/manual test without new evidence and corrected preflight.
   Continue independent work; never weaken product assertions.
4. Record exact runtime actually loaded, including restart/upgrade/cache
   state. Preserve prior failure and label recovery separately. Test with
   synthetic state and delete only run-owned resources.
5. Keep source tests and fixtures in Git. Keep only sanitized durable
   summaries with exact source and evidence links, and restricted logs/
   artifacts separately. Suggested retention: input cache 14 days, routine
   test evidence 60 days; no automatic deletion of active release,
   migration, rollback or security evidence. Reuse only trusted
   checksum-verified compatible inputs, not old verdicts.
6. Before manual acceptance, finish locally accessible tests; provide one
   copyable existing CLI command, verified input hashes, unique receipt,
   expected output and safe failure guidance. Preserve actual target
   Windows/real-model results separately.

## Adoption state and outstanding implementation

This is the initial registry/schema/negative-test adoption and project
policy pin. It does not certify complete BURAK-TEST-001/002 runtime
compliance. The active product smoke harnesses already use disposable
state and do not print pairing secrets, but common preflight and immutable per-run receipts now have an initial implementation
in the existing memory browser harness (P0.07, below). Wider harness rollout,
validated prior-run retry tracking and native Windows handoff evidence remain.
Do not build a new parallel product pipeline. Existing CI matrix is
unchanged during the approved draft-development phase. The next
product package continues the original safe first-use memory onboarding;
test policy is enforced in its acceptance and subsequent packaging.
The existing palette tests cover three colors; explicit persistent
automatic/system and schedule behavior, effective theme changes and
browser acceptance remain to be checked against the current theme contract.

## Final candidate gates

Clean exact candidate, full locked Linux and Windows build and tests,
native security, dependency/secret/license review, real canonical CLI
and WebUI, actual local model (only with explicit configured provider),
safe onboarding, package integrity, and Windows installation/rollback
where applicable. Missing genuine environment is NOT RUN/BLOCKED.
No production readiness, merge or release without evidence and owner approval.

## Initial adoption evidence (2026-12-28)

Run `nova10-standards-20261228-1226Z`, isolated Linux x86_64 checkout of
parent `5743fd8f45cf54f13a64b09fedb51cd9ea14de39` with the adoption diff
(working tree dirty; not a clean final source commit verdict).
- Pinned PR #43 JSON schema: 78 definitions validated with Draft7Validator.
- `python -B -m unittest -v tools.test_test_registry`: 8/8 PASS.
- `python -B -m unittest discover -s tools -p 'test_*.py'`: 556 discovered,
  555 PASS, one existing SKIP, 41.875 seconds, exit 0. Existing resource
  warning was not suppressed; no observed test failure.
- Rust/Node/Chromium/Windows/model/full CI for this changed candidate:
  NOT RUN. These historical checks must be repeated for final acceptance.


## P0.07 memory-browser receipt (application harness)

Use the existing smoke runner with an absolute trusted Chromium path.
On a clean checkout, pass the exact expected source commit and trusted
Chromium executable SHA-256 (obtained from the verified pinned download).
The runner checks repository, commit/dirty state, locks, fixture hashes,
browser executable, WebUI loaded assets, dependencies, platform, disk and
exclusive loopback preconditions; it then executes the existing two
memory gates. Each invocation writes a unique immutable receipt under
`data/qa-receipts/<run-id>/receipt.json` (ignored test-only files; override
with an absolute isolated `--receipt-dir`). Reports contain hashes and
safe stage results, not terminal codes, raw exceptions or user data.
A missing prerequisite is NOT_RUN; incomplete/failed gate is not PASS;
a repeated gate in the same run is rejected. External reruns still must
follow the two-identical-failures circuit breaker and new evidence rule.
A dirty or unpinned run can be useful diagnostic evidence, never a clean
candidate result. Build provenance still requires the locked build
evidence; matching assets alone are not a production attestation.
No separate product CLI or required CI change.

```sh
python -B -m tools.verify_memory_browser_smoke --chromium /trusted/chromium \
  --expected-head <verified-commit> --expected-chromium-sha256 <verified-executable-sha256>
```

The native Windows account API is simulated only in test code. The
browser smoke actually exercises SQLite, controller, loopback HTTP and
runtime composition. Real Windows and real local model remain NOT RUN.

## P0.08 canonical browser appearance gate

Existing `tools/verify_browser_smoke.py --fixture-chat --theme` exercises
actual local CLI, a real Chromium browser, and an isolated SQLite
workspace. Explicit browser timezone, clock, media and synthetic
unsupported-system fixtures control only browser environment; no fake
application route or new permission. Stable registry groups
`nova10.web.theme-policy` and `nova10.smoke.appearance`; existing
browser and palette groups remain mandatory. Each candidate run records
exact checkout, lock/asset/binary digests, Chromium pin, environment,
test IDs, sanitized output and any first failed substage. The original
memory receipt remains independently required. Historical PASS is not
reused for a changed source. Final native Windows and real model are
not inferred from browser automation.

### 2027-01-01 native Windows model QA failure checkpoint

Exact candidate `f99816b30726906e6d642a43fe33a539072c1ac5`,
Foundation 53139223607, job 164552924753: 5/6 jobs passed; failed
`native-windows-model-acquisition` (exit 1, OSError/QA_UNCLASSIFIED).
Last observed product check: actual project-profile answer and token
both true; next variant/model/file stages not individually logged.
No package or selected PostgreSQL context acceptance. Exact underlying
socket/error line could not be determined from the sanitized old receipt.
The fixed loopback regression reproduces a bounded 4.2s response being
refused by the generic 4s QA client deadline; it is a demonstrated
failure mode, not proof the hosted error was that timeout. Variant QA
now has stage-specific bounded timeouts consistent with prior Reason
QA and sanitized per-phase transport/status labels. Mutating requests
are never replayed; model, lineage, persistence and source-preservation
assertions remain unchanged. If failure recurs, the receipt records
only allowlisted file/line and numeric errno/winerror, no raw exception
or absolute path. Re-run only the corrected exact candidate.

### 2027-01-01 native PostgreSQL selected-context model correction

Candidate `945d6d17be1138a370f1269bb9fb56dae4fadec3`, Foundation
53145049909 (job 164571253238), failed the actual
`embedded-native-pg-local-model` command with diagnostic
`QA_PG_CONTEXT_ACTUAL_MODEL` after model acquisition, inference and native
PDF phases. That is the codeword assertion, not a catalog pull failure
or database corruption. The raw hosted response was not retained.
Five other jobs passed; no accepted Windows app artifact.

Independent local evidence: exact official Ollama 0.40.26 Linux archive
SHA `af4d3fd9162092b20626fcf1c28903d45fffe4b32a58a10343121467122a802d`,
the exact SmolLM2 135M manifest and all six verified model/config
blobs, and the same fixed PDF extracted using the pinned pypdf wheel.
The actual local provider received the same source fields and text.
Four original question/default sampling observations were 2 matches,
2 misses; original question/greedy 0/3. The revised answer-free literal
extraction question with explicit temperature 0 and 128-token bound
was 3/3 matching the same standalone codeword, with identical output
digest on all three (length cutoff, not a claimed one-word answer).
This demonstrates a model/QA prompt failure mode on real Linux
inference; it does not reconstruct the hosted response or guarantee
Windows sampling. The QA question is more precise, the answer is
still solely in the selected excerpt, and the original codeword
predicate is not relaxed. No product defaults, model permissions,
query/source/citation/persistence, replay, cancellation or restore
gates are changed. The synthetic actual HTTP provider now asserts
the exact explicit generation options too. New phase labels and
boolean match/byte-length diagnostics do not log response text.
Native Windows still must pass the complete candidate gate.

### Sabit PostgreSQL fixture hata kanıtı

Native fixture sınıflandırılamayan hatada yalnız kapalı exception türü, bilinen
hata kodları, kamuya açık repo içi Python kaynak/satır referansı ve sınırlı
exception zincirini kaydeder. Kapanışın örttüğü önceki safha için yalnız
allowlist'teki son safhalar ve gerçek süreç çıkış kodu kullanılır. Üst süreç
yapısal kanıtı tekrar doğrular; ham traceback, mutlak yol, SQL, secret veya
fixture içeriği yayınlanmaz. Bu kanıt hata sınıflandırmasıdır, test başarısı ya da
yeniden deneme izni değildir.
