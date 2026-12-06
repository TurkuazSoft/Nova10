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
- DELIVERABLE: dependency-free workspace, typed identifiers/errors, bounded frame codec, versioned envelope and non-authoritative worker observation, monotonic supervisor lifecycle policy, read-only CLI, tests and design contract.
- ACCEPTANCE: Windows/Linux fmt, clippy, build, unit and CLI smoke pass; architecture review and compatibility inventory complete.
- IN_SCOPE: core, CLI, bounded in-memory IPC framing and envelope/session observation, supervisor timeout policy, documentation, CI.
- NON_GOALS: process launch, IPC transport, sandbox, model calls, migration, release.
- BLOCKERS: baseline 424f169 CI run 47652914429 PASS on Windows/Linux; runtime changes not yet verified; architecture review pending; legacy compatibility fixtures not qualified.
- REPO_BRANCH: feat/foundation-v0.1; draft PR to main.

Next slice: OS process identity, authenticated handshake and actual process lifecycle; no execution until identity and capability enforcement exist.

Benchmark plan: cold startup, idle RSS, worker spawn latency and IPC round-trip; report OS, hardware, commit, sample count and median/p95. Baseline NOT RUN.

Conformance categories: process lifecycle, malformed/oversized frames, replay, authority denial, ledger idempotency, crash recovery, sandbox isolation, secrets redaction. Exact private reference fixtures must be reviewed separately; no private sources are published.

## Public wire conformance baseline

`cargo test --locked -p nova10-ipc --test wire_conformance` checks
synthetic v1 vectors at the crate's public entry points. The four-byte
big-endian length counts the complete UTF-8 body, including the version,
kind and request-ID lines. Incomplete and concatenated frames must be
rejected; a rejected observation does not reserve its request ID.
The vectors verify bytes and same-observer ordering only, not transport,
identity, cross-session protection, or compatibility with a private
Nova9 fixture. Legacy qualification remains pending.
