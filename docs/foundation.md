<!--
Dosya Yolu: REPO_ROOT/docs/foundation.md
Amac: Foundation kapsam ve kabul kontrati
Modul - Markdown
Version: 0.1.0
Aciklama: Foundation kapsam ve kabul kontrati
Bagimli Oldugu Katman: Documentation
-->
# Foundation v0.1.0 — draft

- GOAL: Native AI runtime foundation and architecture draft.
- CANONICAL_ENTRYPOINT: nova10 CLI.
- DELIVERABLE: dependency-free workspace, typed identifiers/errors, bounded frame codec, read-only CLI, tests and design contract.
- ACCEPTANCE: Windows/Linux fmt, clippy, build, unit and CLI smoke pass; architecture review and compatibility inventory complete.
- IN_SCOPE: core, CLI, bounded in-memory IPC framing, documentation, CI.
- NON_GOALS: process launch, IPC transport, sandbox, model calls, migration, release.
- BLOCKERS: initial CI failed formatting on both platforms; correction and subsequent CI unverified; architecture review pending; legacy compatibility fixtures not qualified.
- REPO_BRANCH: feat/foundation-v0.1; draft PR to main.

Next slice: authenticated process lifecycle and semantic IPC envelope; no execution until identity and capability enforcement exist.

Benchmark plan: cold startup, idle RSS, worker spawn latency and IPC round-trip; report OS, hardware, commit, sample count and median/p95. Baseline NOT RUN.

Conformance categories: process lifecycle, malformed/oversized frames, replay, authority denial, ledger idempotency, crash recovery, sandbox isolation, secrets redaction. Exact private reference fixtures must be reviewed separately; no private sources are published.
