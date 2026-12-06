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
- DELIVERABLE: dependency-free workspace, typed identifiers/errors, bounded frame codec, versioned envelope and non-authoritative worker observation, monotonic supervisor lifecycle policy, host-owned child cleanup adapter, bounded stream framing adapter, composed observation-only child lifecycle, read-only CLI, tests and design contract.
- ACCEPTANCE: Windows/Linux fmt, clippy, build, unit and CLI smoke pass; architecture review and compatibility inventory complete.
- IN_SCOPE: core, CLI, bounded in-memory IPC framing and envelope/session observation, supervisor timeout policy, host-owned child cleanup and test-only process fixtures, bounded stream framing and synthetic loopback tests, direct-child pipe integration tests, documentation, CI.
- NON_GOALS: production worker launch, production IPC endpoint, sandbox, model calls, migration, release.
- EVIDENCE: baseline 9fc2e73 [CI run 47658517050](https://github.com/TurkuazSoft/Nova10/actions/runs/47658517050) passed on Windows/Linux; [architecture review](architecture.md#foundation-architecture-review) and [compatibility inventory](compatibility-inventory.md) recorded.
- REMAINING: legacy behavior is not qualified; production launch, integration and release are not approved by this review.
- REPO_BRANCH: feat/foundation-v0.1; draft PR to main.

Next slice: OS peer identity, authenticated handshake and production-grade bounded I/O; no execution until identity and capability enforcement exist.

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

## Direct child lifecycle

`cargo test --locked -p nova10-runtime --test owned_child` starts only the test executable itself with a fixed test selector, cleared environment and private stdin. It checks natural exit, repeated reap, and termination of an owned direct child. No production launch API, peer authentication, descendant containment, or process sandbox is supplied. Explicit cleanup errors must be checked; drop is best effort and may block during OS wait. Platform tests passed at baseline 218caea (CI 47654125349).

## Stream framing

`cargo test --locked -p nova10-ipc --test stream_transport` checks fragmented reads, consecutive frames, truncation, invalid length/encoding, pre-write validation, partial write failure and synthetic loopback socket round-trip. The library accepts host-supplied Read/Write implementations; no production listener is exposed. Blocking I/O must be bounded by the host; no authentication, dispatch, automatic timeout or cancellation is provided here. Platform tests passed at baseline 829588a (CI 47654421127).

## Child / IPC observation integration

`cargo test --locked -p nova10-runtime --test worker_pipe` uses a fixed libtest subprocess and a private stderr pipe with a bounded test receiver. It exercises real HELLO/heartbeat frames, rejects REQUEST, and checks timeout/cancel cleanup. ObservedChild composes OwnedChild and ObservationSupervisor; host must drive observation and ticks. It terminates and reaps on policy failures, with explicit cleanup errors. No authentication, OS peer attestation, production worker launch, sandbox or execution authority is added. Test-only pipe ownership is not a general identity proof. Windows/Linux CI passed for this slice at baseline 314003e (CI 47654729569).
