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
- DELIVERABLE: dependency-free default build with an opt-in cryptographic proof prototype and locked test dependencies, typed identifiers/errors, bounded frame codec, versioned envelope and non-authoritative worker observation, monotonic supervisor lifecycle policy, host-owned child cleanup adapter, bounded stream framing adapter, composed observation-only child lifecycle with transport failure cleanup and owned output pipe, Linux process-instance snapshot and pipe recheck, Windows handle bridge, synthetic Rust/Python wire conformance, read-only CLI, tests and design contract.
- ACCEPTANCE: Windows/Linux fmt, clippy, build, unit, Rust/Python conformance and CLI smoke pass; architecture review and compatibility inventory complete.
- IN_SCOPE: core, CLI, bounded in-memory IPC framing and envelope/session observation, supervisor timeout policy, host-owned child cleanup and test-only process fixtures, bounded stream framing and synthetic loopback tests, direct-child pipe integration tests and bounded host wait, OS process snapshot diagnostics, Python test fixture and cross-language tests, documentation, CI.
- NON_GOALS: production worker launch, production IPC endpoint, sandbox, model calls, migration, release.
- EVIDENCE: 5c9d74d [CI run 47693965723](https://github.com/TurkuazSoft/Nova10/actions/runs/47693965723): Windows/Linux follow-on integrity and dependency audit passed; bounded observation integrity lifecycle pending CI; [architecture review](architecture.md#foundation-architecture-review) and [compatibility inventory](compatibility-inventory.md) recorded.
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

`cargo test --locked -p nova10-runtime --test owned_child` starts only the test executable itself with a fixed test selector, cleared environment and private stdin. It checks natural exit, repeated reap, and termination of an owned direct child. No production launch API, peer authentication, descendant containment, or process sandbox is supplied. Explicit cleanup errors must be checked; drop is best effort. After successful kill the adapter polls for up to five seconds, but OS calls themselves are not deadline-guaranteed. Platform tests passed at baseline 218caea (CI 47654125349).

## Stream framing

`cargo test --locked -p nova10-ipc --test stream_transport` checks fragmented reads, consecutive frames, truncation, invalid length/encoding, pre-write validation, partial write failure and synthetic loopback socket round-trip. The library accepts host-supplied Read/Write implementations; no production listener is exposed. Blocking I/O must be bounded by the host; no authentication, dispatch, automatic timeout or cancellation is provided here. Platform tests passed at baseline 829588a (CI 47654421127).

## Child / IPC observation integration

`cargo test --locked -p nova10-runtime --test worker_pipe` uses a fixed libtest subprocess and a private stderr pipe with a bounded test receiver. It exercises real HELLO/heartbeat frames, rejects REQUEST, and checks timeout/cancel cleanup. ObservedChild composes OwnedChild and ObservationSupervisor; host must drive observation and ticks. It terminates and reaps on policy failures, with explicit cleanup errors. No authentication, OS peer attestation, production worker launch, sandbox or execution authority is added. Test-only pipe ownership is not a general identity proof. Windows/Linux CI passed for this slice at baseline 314003e (CI 47654729569).

## Cross-language wire conformance

A fixed test-only Python script uses isolated interpreter flags (`-I -S -u`), a cleared environment (Windows SystemRoot retained where available), and private stdin/stdout pipes. Rust receives HELLO, sends a fixed heartbeat probe, and validates the response. Negative fixtures cover forbidden requests, duplicate IDs and version mismatch, with direct-child cleanup. No dynamic code, model or production worker is exposed. The tests are explicitly ignored by the default Rust-only run and mandatory in a separate Windows/Linux CI step. A missing interpreter fails that step. For local testing, set NOVA10_TEST_PYTHON to a trusted absolute Python 3.10+ executable and run `cargo test --locked -p nova10-runtime --test python_worker -- --ignored`. Hosted interpreter version is logged; it is not yet pinned. Windows/Linux conformance passed at baseline 1eaaf28 (CI 47662138551). No authentication or legacy parity is implied.

## Failure and cleanup hardening

ObservedChild.receive accepts the host's frame read result. EOF and stream failure are terminal and initiate direct-child cleanup. If cleanup also fails, CleanupAfterFailure preserves the original typed cause and the cleanup error kind; explicit cancellation retains its existing error contract. The cleanup poll after kill is bounded to five seconds (host scheduling and OS calls can still exceed that budget). Tests inject transport errors/EOF into a real owned child and inject a cleanup error into the outcome mapping. They do not claim real OS cleanup failure, actual peer attestation, automatic read deadlines, or descendant containment. Passed at baseline 7f57e53 (CI 47662497493).

## Owned output pipe observation

PipeObserver takes an output pipe from the same host-supplied Child object; it does not accept externally injected frames or streams. A one-frame queue provides bounded buffering and host-driven monotonic ticks continue during silent or partial reads. Shutdown reports child cleanup and reader join independently; a reader still blocked after the five-second join poll budget remains explicitly unresolved. Use `cargo test --locked -p nova10-runtime --test pipe_observer`. Tests exercise real direct children, stalled input, replay, missing pipe and cleanup. No peer attestation, cryptographic handshake, bidirectional production channel, or descendant containment is established. Passed at baseline e09ab23 (CI 47663097623).

## Process-instance snapshot

`cargo test --locked -p nova10-runtime --test process_identity` checks a live owned direct child's Linux procfs PID, parent and start ticks, a distinct live child mismatch, and rejection after exit. Windows and other non-Linux platforms explicitly reject capture as unsupported. Unit tests cover malformed kernel records and a non-UTF-8 comm field. This is diagnostic only; no peer credential, executable integrity, PID reuse stress, pidfd or channel binding guarantee. Linux snapshot and unsupported-platform rejection passed at 6d42e1a (CI 47664584402). Windows process-handle creation time adapter and authenticated handshake remain open.

## Windows owned-handle bridge

OwnedChild exposes a lifetime-bound BorrowedHandle on Windows using the standard library AsHandle implementation for Child. The test duplicates that handle, drops the first duplicate without affecting the child, then retains another duplicate across termination and disposal of the original Child. It checks that the retained handle can be duplicated again without reopening by PID. This exercises OS handle ownership, not creation time or peer identity. `cargo test --locked -p nova10-runtime --test process_identity` includes the Windows-only test and Linux snapshot test on their respective platforms. The workspace unsafe_code forbid policy and dependency-free design remain intact. Windows identity capture remains explicitly unsupported until the native query boundary is qualified. Windows handle ownership passed at 7cdf54e (CI 47664810948).

## Linux owned-pipe instance recheck

The existing PipeObserver adoption path captures a Linux process snapshot before starting its reader, and rechecks the same owned process before accepting each complete frame. Failure closes observation and reports typed identity/cleanup errors. Exited or mismatched instances cannot proceed through this path. Existing Windows observation remains non-authoritative; Windows capture still fails closed. This diagnostic recheck does not bind the actual sender to the process, close TOCTOU races, authenticate HELLO, or authorize any task. No alternative CLI, launch or dispatch path is introduced. Linux recheck passed at 8157c7a (CI 47667761482).

## Authenticated HELLO transcript draft

The IPC crate now encodes a canonical proof input with a versioned domain, protocol version, prover role and three fixed-width 32-byte public fields (session, challenge, channel-binding digest). The encoder checks zero and duplicated fields and does not print field contents in Debug. These are structural checks, not randomness or replay verification. The existing observation-only HELLO wire protocol is unchanged. Cryptographic proof generation, verification, CSPRNG, key lifecycle, OS peer binding and session admission are deliberately absent. Transcript tests passed at 530c04c (CI 47667862836); Linux pipe recheck passed at 8157c7a (CI 47667761482).

## Single-use challenge policy

The in-memory host-owned ChallengeRegistry reserves both session and challenge identifiers across issued attempts in one registry, consumes a challenge before any proof verdict, rejects expired, cancelled and consumed entries, and permanently closes on clock regression. Positive lifetime is capped at 60 seconds; history is capped at 1024 issued pairs without eviction. Exhaustion rejects new issuance, not existing attempts. These are draft policy bounds, not production tuning. Tests use synthetic bytes and injected monotonic times; no authentication, CSPRNG, actual MAC verification, persistent replay protection or admission is enabled. Passed at d60cdac (CI 47668131805).

## Isolated crypto dependency qualification

The existing Foundation CI runs a temporary non-publishable candidate fixture outside the checkout with Cargo 1.85.1, exact direct versions and MSRV fallback resolution. Cargo generates a candidate lockfile, prints it and the dependency tree, then runs format, Clippy and locked tests for RFC 4231 case 1, altered key/message/tag rejection and OS entropy availability. The real workspace and its committed lockfile remain untouched. Candidate resolution is intentionally not a reproducible production gate; after collecting evidence, pin the generated dependency graph and review RustSec, licenses and key lifecycle before integrating. Entropy smoke is not a statistical randomness proof. The probe does not implement production authentication, distribute real keys or grant capabilities. No new workflow or release is created. New CI pending.

## Locked crypto conformance

The isolated probe passed on Windows and Linux at 1aa3f82 (CI 47668638850). Both generated candidate lockfiles were identical. Exact registry entries and checksums from those logs are carried into the workspace lockfile, with existing local package entries and IPC dev-dependencies. The standalone fixture is superseded by `cargo test --locked -p nova10-ipc --test crypto_conformance`; no exploratory resolution is performed in CI anymore. Tests exercise the actual HELLO transcript and challenge registry, role/session/challenge/binding changes, failed-proof consumption and cross-session replay rejection. Crypto remains test-only. Full advisory/license review, zeroization, entropy error propagation and peer-bound bootstrap remain open. The workspace lockfile and tests passed at cdcd5f1 (CI 47669770436).

## Dependency review and fresh session context

The existing Foundation CI now has a separate Ubuntu dependency-review job: Cargo metadata --locked enumerates the full external package graph with declared license expressions and fails on missing license metadata; cargo-audit 0.21.2 is installed with its published lockfile using Rust 1.85.1 and runs with --deny warnings. Tool installation, database retrieval, or audit failures remain failures; no blanket advisory ignores. The audit tool is CI-only and its dependencies are not part of the project lockfile. License inventory is not legal approval and the audit is not a source-level security review. A new locked IPC test uses OS-generated public session and challenge identifiers in the actual registry and verifies cross-session proof rejection using a public synthetic key and binding. No actual secret lifecycle, key zeroization, production dependency activation, authenticated transport or worker authority is added. New CI pending.

## Audit compatibility gate

The initial audit failed before scanning the lockfile, not on an identified project vulnerability. CI now installs pinned Rust 1.100.0 and cargo-audit 0.23.0 only in dependency-review. Application builds and tests retain Rust 1.85.1. Audit uses the existing lockfile, a refreshed advisory database and warning denial. No advisory exceptions or application dependency changes. New CI pending. Secure key adoption remains blocked until the audit completes and findings are reviewed.

## Key lifecycle qualification (test only)

The audit correction passed at 05ebcb3 (CI 47674650703): 1617 advisories loaded and 20 lockfile package entries scanned, with no denied findings. All 16 external dependencies declared licenses. One yanked pin-project-lite warning came from the audit tool installation, not the project lockfile; the tool supply chain needs separate review. The new key_lifecycle integration test uses zeroize 1.9.2 (exact dev-dependency, alloc only; verified crates.io index checksum, MSRV 1.85, not yanked). It fills a zeroizing heap buffer via OS entropy, rejects partial entropy failure and all-zero keys, consumes the key before a proof attempt, and checks revoke, invalid proof and expiry paths. The prior candidate 1.8.2 was superseded by a compatible later version with opaque Debug and upstream fixes. The updated lockfile requires Cargo --locked validation and fresh audit. No production key API, secret distribution, memory-locking, reliable all-copy erasure or peer authentication is added. New CI pending.

## Experimental proof registry

Both platform verification jobs passed at 599df32 (CI 47681083543); the previous exact lockfile audit passed at f8dd107. The existing key lifecycle fixture is replaced by feature-gated IPC library code and explicit CI feature checks. experimental-auth is disabled by default, introduces no new lockfile entries, and is not enabled in the runtime or CLI. ProofRegistry owns the challenge registry and session-key map together: the caller cannot choose a different key at verification, repeated issue cannot overwrite it, failed proof consumes both, and host tick expires idle keys. Clock regression and close clear pending secrets. LaunchKey accepts only an owned 32-byte zeroizing buffer or generates one through OS entropy; no key export or Debug. No actual bootstrap distribution, qualified OS peer, mutual-authenticated wire protocol, or authorization is implemented. HMAC provider copies and memory locking remain unqualified. New CI pending.

## Rust/Python proof conformance

The corrected opt-in registry baseline 9314763 is pending verification (CI 47681654183). The new runtime feature forwards experimental-auth explicitly. Mandatory Python CI runs a fixed test-only private-pipe bootstrap and independently computed Python HMAC against the Rust library registry. Positive proof, cross-session replay, wrong role, changed context, altered tag and truncated tag are tested. Only public synthetic inputs are transferred; no production bootstrap or peer attestation. Existing observation protocol unchanged. New CI pending.

## Live process diagnostic proof context

Cross-language proof tests passed at 541f7dc (CI 47681810167), including the dependency gate. The fixed Python fixture now remains alive after sending a proof until EOF or explicit child cleanup. The Linux test derives a SHA-256 context digest from the canonical host-owned PID/parent/start-tick snapshot and public session ID, with a distinct diagnostic domain. It verifies the same live child immediately before and after the MAC verdict, rejects another live child and a proof under its different context, then rejects the exited child. Non-Linux tests explicitly check unsupported snapshot capture; Windows proof-only tests remain valid. This is test-only composition and does not attest the writer of a pipe, remove process races, bind to a unique kernel handle, or establish a production key bootstrap. No new external package; existing locked sha2 added as a runtime dev-dependency. New CI pending.

## Windows original-handle creation-time qualification

The corrected live diagnostic proof tests passed both platform verification jobs at 3437d96 (CI 47689028863). The Windows-specific process identity integration test now qualifies the exact win-custody 0.1.6 candidate as a target-specific dev-dependency only. Its public Process::from_child duplicates the original handle (not OpenProcess by PID), then pid and creation_time query that duplicate. The test compares two real fixed direct children, checks stable nonzero creation time and retains the query across termination and drop of the original Child. The three added registry entries are pinned from official crates.io index checksums: win-custody 0.1.6, windows-sys 0.61.2 and windows-link 0.2.1. Cargo --locked resolution, native test and fresh audit must pass before integration. No default runtime change, no unsafe Rust in NOVA10, no identity capture activation or peer attestation. The library's wider Win32 surface requires additional source review before adoption. New CI pending.

## Experimental Windows identity adapter

The original-handle Windows qualification passed at df5d5e1 (CI 47689223132); 24 lockfile package entries were audited with no denied findings. The existing experimental-auth runtime feature now enables the exact locked win-custody version only on Windows. identity::capture queries the original Child via the existing safe duplication API, checks liveness before and after, rejects invalid or mismatched PID/time and returns typed failure on native query error. Windows default capture remains unsupported. The diagnostic encoding now uses a platform discriminator, PID, parent/reserved field and platform-specific start marker (17 bytes); the experimental fixture digest domain advances to version 2. Linux parent validation is unchanged; Windows does not claim a verified parent. Mandatory Windows/Linux feature CI runs native snapshot tests and the same live Python proof context test. Default runtime observation is unchanged. No new lockfile entries, unsafe exception, authenticated peer, production bootstrap, capability or dispatch. CI pending.

## Experimental process proof attempt

Both platform verification jobs passed at af01ffa (CI 47690471593), including Windows original-handle snapshot and live Python proof. ProcessProofAttempt moves the diagnostic digest and pre/post process checks into opt-in runtime library code. It borrows the same OwnedChild and ProofRegistry exclusively for one attempt, derives its own binding, uses the existing single-use MAC verifier, and consumes or revokes on rejection. Explicit cancellation reports revocation and child cleanup separately; abandoned attempts attempt both on drop. The real Python fixture now exercises this library boundary, invalid MAC cleanup and abandonment/cancellation. SHA-256 is an optional runtime dependency already present in the lockfile. No new package, default feature change, launch entrypoint, transport ownership, peer attestation or task authority. Only the trusted host may call it; the externally supplied bootstrap remains test-only. New CI pending.

## Fresh fixture bootstrap

The previous process-proof attempt CI 47690780517 stopped at import-order rustfmt; 8c48018 corrects it (CI 47690941731 pending at inspection). The existing feature-gated Python test now also generates a 32-byte ephemeral key, session and challenge with OS entropy on two distinct launches. An owned zeroizing host copy enters LaunchKey; a separate zeroizing fixture copy supplies the same private pipe bootstrap. The fixed 128-byte buffer is filled directly rather than concatenating key arrays. First valid proof must pass; a prior proof submitted to a fresh launch must reject, terminate the child and consume the current attempt, even when that launch's valid proof exists. Only the existing test runner, fixture and CI command are used. No production key transport or peer attestation is claimed; Python copies and kernel pipe buffers are not guaranteed erased. The same locked getrandom version is added to runtime dev-dependencies, without new external package entries. New CI pending.

## Versioned worker proof frame

Both Windows/Linux verification jobs passed at dc75a35 (CI 47691058020); dependency review was in progress at inspection. The experimental IPC library adds a strict proof-only framed body using the existing framing and protocol version, WORKER_PROOF kind, 64 lowercase hex session characters and 64 lowercase hex MAC characters. ProcessProofAttempt::verify_frame consumes the attempt on wrong session or malformed wire data, separately preserving revocation and direct-child cleanup failures. Valid frames use the existing MAC and process continuity checks. The Python fixture independently produces valid and malformed proof frames; existing raw proof vector tests remain as fixtures only. Feature CI runs all IPC library tests, including canonical frame and rejection cases. No new dependency, default feature, production launch path, peer attestation or execution authority. CI pending.

## Bounded proof frame wait

Windows and Linux verification jobs passed at f31cfab (CI 47691327624), including the versioned worker proof protocol; dependency-review was in progress at inspection. ProcessProofAttempt records the same monotonic issue instant used by ProofRegistry and waits on the trusted host's existing bounded reader receiver in 20 ms intervals. Liveness is checked while waiting, a late frame is rejected, and EOF, truncated/invalid stream, disconnected reader and timeout are terminal with typed failure, revocation and owned direct-child cleanup. Existing Python wire tests now drive the runtime wait method; fixed worker modes exercise EOF, truncated frame and silence while alive, plus a disconnected receiver fixture. No new dependencies or default feature changes. The reader and bootstrap remain host-owned; blocking OS writes, read cancellation, descendant cleanup and peer attestation are not solved by this wait method. New CI pending.

## Owned proof pipe qualification

Both platform verification jobs passed at 2618883 (CI 47691552722); dependency review was in progress at inspection. The opt-in ProcessProofAttempt can now take the original Child stdin/stdout itself for a one-shot diagnostic exchange. The host supplies an owned zeroizing bootstrap copy matching its registry LaunchKey. The same issue instant, session, challenge and derived binding form the fixed bootstrap; a single I/O thread writes it and reads one bounded proof frame. The existing wait enforces the proof deadline while I/O is active. Keep stdin open through the verdict, then release it and explicitly terminate/reap the child on success or failure, reporting reader cleanup separately. Reuse PipeObserver's reader join budget; a still-running I/O thread is reported and detached on this one-shot path, not claimed cancelled. Existing Python fixture covers valid, wrong session, silence and detached output endpoint using the actual original pipes. No new lockfile entries; zeroize is optional and already locked. No subsequent application traffic, peer attestation, production bootstrap or capability grant. CI pending.

Owned pipe qualification CI 47691885547 stopped at rustfmt on both platforms; the reported formatting changes have been applied. Native proof tests have not run for this revision; new CI pending.

## Experimental follow-on heartbeat integrity

Owned proof pipe qualification passed on Windows/Linux and dependency review at f7a132b (CI 47692204623). The existing ProofRegistry now shares the same consume-before-verify path between the original unit verdict and an explicit opt-in observation verifier constructor. Only a successful one-use proof can return an ObservationIntegrity instance. Its key is derived using HMAC-SHA256 with a distinct worker message key domain and the exact verified worker transcript. Message MAC input is a distinct direction-specific domain, protocol version u16 BE, expected session, sequence u64 BE and the complete existing IPC frame. The receiver accepts only heartbeat envelopes, requires sequence 1 then strictly consecutive values, rejects altered/truncated tags or frames, and drops the derived key on any rejection or after MAX_OBSERVED_MESSAGES (1024) accepted messages. A fixed Python stdlib HMAC vector independently checks derivation and MAC; unit tests cover replay, gap, tampering, context, forbidden kinds and budget. No new dependency or runtime admission: tag and sequence are supplied separately, follow-on wire format, channel identity, idle lifetime, request-ID policy integration, mutual authentication and live transport remain unqualified. New CI pending.

Follow-on integrity CI 47693326409 stopped on rustfmt vector wrapping before platform tests. The vector was independently recomputed using Python stdlib HMAC and matches all 32 bytes. Applied the reported formatting correction; new platform CI pending.

## Cross-language follow-on integrity fixture

The existing proof worker and Python conformance test now exercise the actual Rust observation integrity verifier with independent Python stdlib HMAC over the existing semantic frame. After a valid proof, a test-only acknowledgement starts two bounded records on the same fixture pipe. The first heartbeat must pass; the second is valid, replayed, out of order, tampered, forbidden REQUEST, or wrong session context. Rejecting a record must close the verifier. The fixture reader accepts only the known finite record count, with one queued frame, and drops the receiver before joining. The outer test record and acknowledgement are not production protocols. No live runtime admission, peer attestation, automatic idle expiry, mutual authentication or dispatch. No new dependencies. CI pending.

Cross-language follow-on integrity CI 47693672912 stopped at rustfmt on both platforms; the reported receive expression wrapping is corrected. No native test verdict for this revision; corrected CI pending.

## Bounded observation integrity lifecycle

Cross-language message integrity tests and the dependency gate passed at 5c9d74d (CI 47693965723). The proof-derived verifier now takes the trusted host's monotonic proof verdict instant and requires a host instant on each heartbeat or idle tick. Experimental fixed limits are 10 seconds idle and 60 seconds absolute; expiry at the exact boundary or clock regression closes the verifier and drops its derived key. Only accepted messages refresh idle time. The existing WorkerObservation request-ID history is reused with proof-established HELLO state, no fabricated request ID; it rejects duplicate request IDs even if the MAC and next sequence are valid. The 1024 heartbeat budget remains, excluding the separate proof. Tests cover boundary expiry, regression, refresh without lifetime extension and valid-MAC duplicate request ID. Existing Python tests use the trusted host clock. No default feature, dependency or worker launch change. No background timer, process cleanup integration, wire-level follow-on admission or peer attestation; host must drive tick while idle. CI pending.

## Process-bound diagnostic observation

CI 47694518592 stopped at rustfmt before tests; its reported observation-policy formatting is corrected here. The existing ProcessProofAttempt now shares the same pre/post process continuity checks and single-use registry consumption for both terminal proof and diagnostic follow-on verification. ProcessObservation retains the same child and registry borrow, checks monotonic integrity expiry and native process continuity at each host tick, verifies heartbeat MAC/sequence/semantic policy and rechecks identity after accepted messages. Any rejection drops the derived key and terminates/reaps the direct child. Explicit shutdown reports cleanup; Drop is best effort. Reaching the heartbeat budget also shuts down the child. Existing Python fixture covers valid proof/heartbeat, replay failure and explicit shutdown using the original process-bound transcript. It still uses trusted fixture-supplied frames and test acknowledgement; no live production admission or automatic timer, no peer attestation, no descendant containment. No new dependencies. CI pending.

Process-bound observation CI 47694938584: dependency-review passed; both platform jobs stopped at rustfmt before compilation or tests. Applied the exact reported assertion formatting correction; new CI pending. No qualification claim for this revision.

## Owned process observation exchange

Process-bound observation and dependency review passed at dd1c595 (CI 47804867268). The experimental runtime now shares original-pipe bootstrap, bounded proof receive, process continuity checks, registry consumption and reader cleanup between the one-shot proof and a fixed two-heartbeat qualification exchange. After versioned proof validation, the same reader delivers canonical versioned observation records; a shared parser checks kind, canonical positive u64 sequence and lowercase full-length tag, preserving the semantic frame bytes for existing MAC verification. Host-driven ticks continue during silence. All outcomes close the derived key, reap the direct child and separately report reader cleanup and accepted heartbeat count. Existing independent Python fixture exercises valid exchange, replay, tampering, forbidden request, malformed sequence and idle timeout. No new dependency or CLI path. No peer attestation, host proof, general task dispatch, production worker admission or OS I/O cancellation. CI pending.

## Host-local default-deny diagnostic policy

Owned observation CI 47806322527 passed dependency review but stopped at rustfmt on both platforms before build/test; applied the exact reported import wrapping. The independent capability-policy prototype lives in nova10-runtime diagnostic_policy. Reuse the existing semantic envelope and typed request ID; allow only a bounded pure UTF-8 byte-count proposal (4096 input bytes), never an arbitrary command. Parsing is not approval. A trusted host may inspect the exact proposal and construct one in-memory approval, bound to request ID and exact input, with a 30-second experimental lifetime. The default gate denies all requests; evaluation consumes the approval before parsing or checking expiry, rejects changed ID/input, malformed messages and unsupported kinds/operations, and performs only a pure byte count. Revocation is explicit. Unit tests cover approval, default deny, replay, mismatch, malformed data, Unicode bounds, expiry and clock regression. Existing core dependency moves from test-only to normal dependency; lock graph unchanged. No IPC dispatch, worker admission, production capability issuance, durable approval ledger, sandbox, file/network/process/secret/model access or CLI route. New CI pending.

## Sandbox qualification boundary

Owned diagnostic exchange and host-local diagnostic policy passed Windows/Linux and dependency review at ea3f5a3 (CI 47876416278). New runtime sandbox module reports the current compile target and missing mandatory OS isolation requirements. Windows and Linux are adapter-unqualified; other platforms are unsupported. The denial API returns only a blocker, never a permit or launch handle. Seven independent requirements cover restricted identity, filesystem, network, descendants, handle inheritance, resource limits and verified cleanup. Four unit tests cover the deny contract, platform selection and requirement inventory. This is a read-only contract, not an OS probe, sandbox launcher or isolation test. Existing trusted diagnostic fixtures remain test-only; no fallback to a normal child and no dispatch changes. No new dependencies. CI pending.

## Linux native no-new-privileges qualification

Sandbox policy and dependency review passed at 1ae16a5 (CI 47886973732). Linux now has a read-only procfs NoNewPrivs diagnostic bound to the original live OwnedChild by pre/post process-instance checks. Bound status reads to 65536 bytes; reject missing, duplicate, oversized or malformed flag values, distinguish 0 from 1. Mandatory Linux CI resolves the installed util-linux setpriv path, runs the fixed existing child test executable with --no-new-privs and no shell, observes the actual executable through /proc/PID/exe, checks the flag from host procfs, terminates/reaps and requires exited-child rejection. Missing tool, failed exec or unexpected flag fails qualification; no silent fallback. See https://manpages.ubuntu.com/manpages/jammy/man1/setpriv.1.html. This is only a kernel flag test: no proof of filesystem/network isolation, capability removal, syscall filtering, process-tree containment or all-thread state. All sandbox admission remains denied. No new Rust dependency. CI pending.

Linux native flag CI 47897650607 passed dependency review but stopped at rustfmt on both platforms before the native test. Applied the reported assertion wrapping; new CI pending.

## Windows native Job Object candidate qualification

The already locked Windows dev dependency win-custody 0.1.6 exposes Job::create, Job::limits, Launch::spawn_in_job and Process::wait/exit_code. Versioned API documentation and the job implementation were inspected; this is not a complete dependency security review. Existing owned_child integration tests now create a one-process kill-on-close job, read its limits from the kernel, start the fixed test executable directly inside the job with cleared environment and no requested inherited handles, verify a second job launch fails while the first is alive, close the job and wait on the original process handle. A separate case checks explicit job termination with an expected exit code. No post-launch assignment, untrusted input, new dependency or production launcher. The fixture sleeps at most 30 seconds even if containment fails. Windows default workspace tests run these cases; no skipped native test counts as evidence. See https://docs.rs/win-custody/0.1.6/win_custody/struct.Job.html and https://docs.rs/win-custody/0.1.6/win_custody/struct.Launch.html. Active process limit, job closure and explicit termination are narrow tests, not descendant-tree proof, AppContainer identity, handle negative test, filesystem/network boundary or sandbox admission. CI pending.

## Linux capability-set diagnostic extension

Prior Linux and Windows candidate commits 029145d and 152cfa5 have no pull_request workflow run visible at inspection; no native pass claimed. Extend the existing Linux host-owned procfs status parser to inspect five kernel capability sets with strict bounded hexadecimal parsing. Reuse one native status reader and pre/post process identity checks. The existing mandatory Linux setpriv fixture now clears inheritable and ambient sets and requires all four active sets empty; the bounding set is reported separately and is not assumed zero. Unit tests distinguish active/bounding masks and reject malformed or missing fields. AppContainer candidate review documented in architecture; exact locked win-custody support could not be verified, no candidate dependency installed. New CI pending. No production sandbox admission or all-thread privilege claim.

## Shared local and CI verification entrypoint

No workflow run or commit status was visible for 69a8c02, and earlier native candidate heads remain without visible run evidence. Repository settings endpoint is not available through the current connector; cause unconfirmed. The last verified baseline remains 1ae16a5 (CI 47886973732). Add scripts/verify-foundation.ps1 as the shared PowerShell 7 platform verification entrypoint used by the existing matrix job and local developers. Preserve all previous commands and required native/Python fixtures, stop on any nonzero native exit, require trusted interpreter/tool paths and restore process environment and working directory. Rust toolchain is pinned by rust-toolchain.toml; dependency audit remains its independent unchanged job. No new workflow trigger, permission, package, release or launch path. Local and hosted execution of the new entrypoint is NOT RUN until evidence is available. No sandbox qualification inferred.

## Linux capability bounding-set correction (2026-12-07)

The actual local Linux qualification experiment used installed util-linux setpriv 2.41.5, a fixed Python interpreter child, an empty environment, private stdin and host /proc/PID/status after observing the executable transition. In this root-host test environment the previous flags produced NoNewPrivs=1, empty inheritable and ambient sets, but nonzero effective, permitted and bounding sets. Adding --bounding-set=-all produced NoNewPrivs=1 and zero CapEff, CapPrm, CapInh, CapAmb and CapBnd; both direct children were terminated and waited for. This establishes the observed kernel behavior in that specific environment, not the Rust test verdict or unprivileged-runner compatibility. The existing mandatory Rust fixture now requires all five masks empty and rejects unsupported setpriv operation without fallback. Parser unit coverage distinguishes empty active sets from empty bounding set. Current tool environment has setpriv but no Rust toolchain or PowerShell; Rust/Windows tests and shared verification script are NOT RUN locally. No pull_request, push or workflow_dispatch run visible for eb0b7ac at inspection. No new dependency, dispatch or sandbox admission. Hosted CI pending.
