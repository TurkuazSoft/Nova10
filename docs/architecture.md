<!--
Dosya Yolu: REPO_ROOT/docs/architecture.md
Amac: Native mimari taslagi
Modul - Markdown
Version: 0.1.0
Aciklama: Native mimari taslagi
Bagimli Oldugu Katman: Documentation
-->
# ADR-001 — Native runtime boundary

Status: proposed, 2026-12-06.

Rust owns process identity, capability enforcement, IPC, sandbox, secret access and durable side-effect admission. Python owns model inference adapters and planning; proposals confer no execution authority. C/C++ interoperability may be evaluated through narrowly scoped FFI. Windows and Linux are first-class targets. No big-bang migration; preserve semantic behavior via independently reviewed conformance tests.

## IPC v1 proposal (framing and envelope implemented; authentication pending)

Length-prefixed bounded frames, maximum 65536 bytes, big-endian u32 length. Semantic envelope fields: protocol_version, request_id, message_kind, payload. Session identity must be bound to OS process identity and an authenticated handshake; a PID or payload field alone is not proof. Reject unsupported versions, duplicate request IDs within session, invalid UTF-8, invalid schema and oversized frames before dispatch. HELLO, heartbeat, request, result and error are proposed kinds. The in-memory codec validates nonempty UTF-8 bodies and exact frame length. Draft wire body: canonical decimal version, uppercase kind, request ID and opaque payload, separated by the first three LF bytes. HELLO and HEARTBEAT currently require empty payloads and confer no authority. Other payload schemas remain undefined. WorkerObservation accepts HELLO then heartbeats, rejects replay without eviction and caps accepted IDs at 1024 per observation instance. It cannot dispatch or establish identity. OS identity, authenticated transport, real authenticated HELLO and correlation of results remain unimplemented. A bounded blocking stream framing adapter accepts host-supplied Read/Write implementations. The runtime observation policy supplies explicit host-driven deadline checks, not automatic timers. Authentication may require a revised draft contract before lock. Never dispatch solely on successful frame decoding.

## Threat boundaries

Untrusted model output and worker messages are data. No arbitrary shell, no inherited secrets, no ambient filesystem or network access. Unsupported sandbox capabilities fail closed. Intent must be durable before side effects; recovery must reconcile rather than blindly replay. No direct mutation of legacy databases: explicit backup, dry run and migration validation first.

## Ownership and sequencing

Current crates: nova10-core (types/errors), nova10-cli (read-only entrypoint), nova10-ipc (bounded in-memory framing, envelope and non-authoritative observation). nova10-runtime owns observation lifecycle, deadline policy and host-owned direct child cleanup. Future slices: process/IPC; sandbox/secrets; resource and package provenance; control plane; Python bridge; plugins; dual-run parity. UI and database choices remain provisional. Native plugin ABI must be versioned; out-of-process isolation preferred.

## Alternatives

Full rewrite rejected due to compatibility risk. All-Python runtime retained as behavioral reference, not default future enforcement architecture.

## Supervisor observation policy (draft)

The runtime owns a single observation instance. A trusted host supplies monotonic Instant values; workers cannot supply time. HELLO and heartbeat timeouts are positive durations provided by the host. At or after the deadline the observation closes permanently. Rejected frames never renew the deadline. Cancellation, clock regression and message budget exhaustion close the observation; no process termination is implied. There is no automatic scheduler, transport integration, authentication or execution capability in the observation policy. A separate owned-child adapter holds a standard library Child object from a trusted host; it is composed with observation by ObservedChild, but is not wired to dispatch.

Future OS identity qualification: Windows process handles and creation identity, Linux pidfd where available or a separately qualified fail-closed adapter. A numeric PID or peer-claimed identity is insufficient. Bind authenticated local channel to a host-owned child identity; reject stale or mismatched sessions before any capability admission. Actual platform tests must cover exit/reap, PID reuse, forged peers, timeout and cleanup.

## Direct child ownership (draft)

OwnedChild tracks only a host-supplied direct child, caches its exit status, and uses the Child object for termination and reap rather than accepting an arbitrary PID. PID is diagnostic only. A natural exit racing with kill is handled by rechecking exit status; OS errors propagate. Drop is best effort, not a cleanup guarantee. This does not qualify peer identity, PID reuse under a separate OS adapter, descendant containment, or sandboxing. No production launch entrypoint is introduced. A subsequent integration must enforce authenticated transport and capability admission before any worker dispatch.

## Stream framing adapter (draft)

FrameReader reads exactly one validated frame at a time, checking the announced body length before allocation. Clean EOF is accepted only at a frame boundary; malformed/truncated data and I/O errors are terminal for the adapter. FrameWriter validates before writing and closes on any write or flush failure. No resynchronization is attempted. Logical adapter closure does not guarantee underlying OS resource closure until the owner drops it. The host must supply bounded I/O and independently enforce identity, authentication and capabilities. The loopback socket is test-only, not a production endpoint.

## Composed observation lifecycle (draft)

ObservedChild checks the owned direct child before each host-driven tick or frame observation. Any rejected frame or policy timeout closes observation and attempts explicit terminate/reap. A cleanup failure is reported, not converted to success. Direct child exit is terminal; an exit can race with observation, which never grants authority. A test-only private pipe exercises the actual transport with a fixed Rust test executable. The production adapter must separately bind peer identity and authenticated channel, supply bounded I/O and enforce descendant containment before dispatch. No worker commands are exposed.

## Foundation architecture review

Reviewed baseline [`9fc2e7373cfeac442497d52ebcae77f1ffb7e853`](https://github.com/TurkuazSoft/Nova10/commit/9fc2e7373cfeac442497d52ebcae77f1ffb7e853); [Windows and Ubuntu verification](https://github.com/TurkuazSoft/Nova10/actions/runs/47658517050) passed. The following findings apply to the prototype, not production acceptance.

- [CLI](../crates/nova10-cli/src/main.rs) exposes help and version only; it does not start a worker or connect a transport. [Session observation](../crates/nova10-ipc/src/session.rs) accepts HELLO and heartbeat as observations, not authority. The tests distinguish protocol acceptance from permission.
- [Supervisor](../crates/nova10-runtime/src/supervisor.rs) only advances on host calls and renews the deadline on accepted messages. [Composition](../crates/nova10-runtime/src/observed_child.rs) attempts cleanup on rejection, which is stricter than the standalone observer. At that reviewed baseline a cleanup failure replaced the triggering error. The subsequent cleanup hardening slice addresses this with a typed dual-cause outcome; verification is pending.
- [Owned-child cleanup](../crates/nova10-runtime/src/child.rs) covers a direct child only; best-effort drop and blocking OS calls are not bounded cleanup guarantees. Before production use, validate terminal outcomes under stalled I/O, failed cleanup and descendant processes on each platform.
- [Stream tests](../crates/nova10-ipc/tests/stream_transport.rs) cover interrupted reads and terminal flush errors. No-resend behavior avoids an automatic duplicate write, but a flush error cannot establish whether the other side received the bytes. Durable delivery and replay policy are separate gates.

Decision: keep the draft observation-only. Do not treat these checks as authentication, isolation, execution admission, legacy equivalence or authorization to release.

## Cross-language observation fixture (draft)

The Python fixture independently encodes the documented v1 bytes using standard library struct and verifies the exact host probe. Rust remains the owner of observation, rejection and child cleanup. The fixture is test-only, accepts fixed modes, and cannot authorize or execute arbitrary requests. Inherited pipes are not cryptographic authentication or OS peer attestation. Production Python bridge requires authenticated identity, bounded host I/O, isolation and explicit capability admission; the current fixture grants none.

## Failure handling refinement (draft)

The host-driven receive entry point accepts a successful frame, clean EOF, or typed stream error. EOF and transport errors close observation and attempt owned-child cleanup. The original stop cause survives a cleanup failure. After kill, a bounded monotonic polling loop replaces the indefinite wait; the five-second poll budget does not guarantee OS-call latency or process-tree cleanup. No host reads are made by receive itself. Authentication and isolation remain mandatory prerequisites for execution. The policy and cleanup are separate from wire identity, which remains unqualified.

## Owned output pipe (draft)

PipeObserver owns the direct child and extracts stdout or stderr only from that Child object. The host cannot supply an unrelated stream or frame through this API. The reader uses a one-frame queue, and the host checks monotonic policy on a 20 ms polling interval even when a frame is incomplete. The host clock is not supplied by the peer. On shutdown the receiver is dropped, the child is cancelled and reaped, and reader join is reported separately. A five-second join polling budget does not cancel OS reads or contain descendants; a retained pipe may leave a reader running, and dropping the observer is not proof of cleanup. No dispatch or write API exists. Pipe possession is channel ownership, not peer identity or cryptographic authentication. Before admission, qualify OS-specific identity, handle inheritance, cancellation and process-tree containment.

## Process-instance diagnostics (draft)

Linux captures the owned direct child's /proc/<pid>/stat PID, parent (field 4) and starttime (field 22) with bounded reads, checking liveness before and after. The parser handles the final closing parenthesis of comm and rejects invalid records. See [proc_pid_stat(5)](https://manpages.debian.org/unstable/manpages/proc_pid_stat.5.en.html). The expected parent is the current host. Snapshot comparison is a diagnostic check, not peer attestation, a pidfd, a unique cryptographic identifier, or a race-free authorization gate. The Windows adapter must obtain creation time from a trusted process handle (see [GetProcessTimes](https://learn.microsoft.com/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes)); it is currently unsupported and fails closed. Do not weaken the unsafe-code ban or introduce an unreviewed FFI/dependency to claim parity. No identity admission or dispatch is wired to this module. The subsequent Linux pipe recheck integrates it as an observation-only diagnostic.

## Windows process handle bridge (draft)

Use the existing Child handle through [standard-library AsHandle](https://doc.rust-lang.org/std/process/struct.Child.html#impl-AsHandle-for-Child), exposed as a lifetime-bound BorrowedHandle. A Windows test duplicates the real handle and verifies independent ownership across child cleanup. The bridge avoids reopening by PID and introduces no unsafe Rust or dependency. Creation-time query remains a separate gate. [GetProcessTimes](https://learn.microsoft.com/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes) requires a process handle; the [winsafe HPROCESS API](https://docs.rs/winsafe/latest/winsafe/struct.HPROCESS.html) provides a safe query but converting an externally owned raw handle to HPROCESS requires an unsafe boundary. The reviewed latest winsafe 0.0.29 [manifest](https://docs.rs/crate/winsafe/0.0.29/source/Cargo.toml) also specifies Rust 1.87, above the pinned 1.85.1 toolchain. Do not silently upgrade the toolchain, reopen solely by PID, or relax unsafe_code to claim identity. A narrowly reviewed adapter accepting the original handle, pinned compatible dependencies and Windows native tests are required before enabling capture. No attestation or execution authorization is added.

## Pipe instance continuity (draft)

On Linux the canonical owned-pipe observation path takes a snapshot of the same Child at adoption and rechecks it before processing each complete incoming frame. A missing or mismatched snapshot fails closed with typed error and direct-child cleanup. No externally supplied identity is accepted in PipeObserver. On Windows the existing handle bridge is verified, but creation-time query is not qualified; observations remain non-authoritative. All platforms still deny dispatch. The Linux snapshot is not a peer credential, pidfd, race-free security decision, or proof of who holds a duplicated pipe handle. The next authentication contract must bind a fresh per-launch challenge to a qualified OS peer, use a reviewed cryptographic implementation with pinned compatible dependencies, reject reused challenges and close on mismatch. No unauthenticated fallback may grant authority. Keep the prototype wire protocol observational until that contract is qualified.

## Authenticated HELLO proof input (proposed)

The canonical transcript encoder in nova10-ipc is an internal proof-input contract, not a second wire protocol or an authenticated state. Bytes: ASCII domain `NOVA10/WORKER-HELLO/1` plus NUL, protocol version as big-endian u16, one role byte (worker=1, host=2), session ID (32 bytes), challenge (32 bytes), channel-binding digest (32 bytes). All fields are public context, not credentials. The host must derive the binding from independently qualified OS peer/channel evidence and generate fresh session IDs and challenges with a reviewed OS CSPRNG. A nonzero or distinct byte array is not proof of either property. Use a reviewed MAC library (candidate HMAC-SHA-256) with a per-launch secret distributed through a separately qualified private bootstrap channel, constant-time verification, one-use challenges, expiration and key destruction. Do not accept a worker-chosen binding, trust PID alone, implement home-grown crypto, or send keys in arguments, environment, logs or the proof transcript. The verifier and the production transport are not implemented; no authority is granted. Future protocol review must approve the handshake wire encoding and key/bootstrap design before activation.

## Challenge lifetime and dependency gate (proposed)

One host-owned ChallengeRegistry retains all issued session/challenge identifiers across its lifetime, including cancellation, expiry and consumption. It consumes before proof verification and never returns an authenticated state. The host must not recreate the registry to bypass the 1024-pair budget; production rotation and fresh per-launch keys need review. A 60-second maximum challenge lifetime and monotonic time are draft constraints. The policy does not protect against replay across restarts or guarantee randomness. Candidates for implementation: [RustCrypto hmac 0.12.1](https://docs.rs/crate/hmac/0.12.1), [sha2 0.10.9](https://docs.rs/crate/sha2/0.10.9), [getrandom 0.3.4](https://docs.rs/crate/getrandom/0.3.4). These are candidates, not approved or installed dependencies. Verify exact MSRV and transitive lockfile resolution under 1.85.1, RustSec advisories, license, constant-time verification and cross-platform entropy failure before integration. Do not manually invent lockfile checksums or implement custom crypto. Production peer binding, secret bootstrap and execution admission remain disabled.

## Isolated crypto qualification evidence plan

The candidate test fixture under crates/nova10-ipc/tests/fixtures/crypto_probe is excluded from the production workspace by its own workspace root and copied to RUNNER_TEMP by the existing CI. It qualifies the previously proposed exact direct crate versions on the pinned toolchain, reports the generated candidate lockfile, and verifies HMAC known-answer and negative tests using library verification plus OS entropy availability. See [RFC 4231](https://www.rfc-editor.org/rfc/rfc4231). This is an exploratory resolution step, not approval of dependency adoption or a substitute for advisory, license, transitive dependency, secret lifecycle and peer binding review. Remove the exploratory resolution step once an approved immutable lockfile is integrated. No custom cryptographic algorithm or production interface is added.

## Locked crypto test transition

Both isolated candidate CI jobs passed at 1aa3f82 (CI 47668638850), with identical Cargo lockfile contents. The candidate graph is retained as exact IPC dev-dependencies only. Replace the isolated probe with normal locked IPC integration tests using HelloTranscript and ChallengeRegistry. Historical RustSec entries [RUSTSEC-2020-0146](https://rustsec.org/advisories/RUSTSEC-2020-0146.html) and [RUSTSEC-2021-0100](https://rustsec.org/advisories/RUSTSEC-2021-0100.html) describe issues patched before locked generic-array 0.14.7 and sha2 0.10.9 respectively. This is not comprehensive advisory or license clearance. No production dependency activation, authentication or authorization until complete dependency and bootstrap review. Synthetic key material is test-only.

## Dependency review gate and entropy context

The locked IPC crypto test transition passed at cdcd5f1 (CI 47669770436). The existing CI adds a separate Ubuntu dependency-review job using [cargo-audit 0.21.2](https://docs.rs/crate/cargo-audit/0.21.2/source/Cargo.toml) (published MSRV 1.81) and locked installation, no default binary-scanning feature, no advisory suppression, and warning-denial. Cargo metadata reports external license declarations for review. The advisory database is intentionally refreshed rather than pinned to a stale snapshot. Audit results must be inspected before promoting dev-dependencies; missing metadata or warnings must not be silently waived. OS-generated public session/challenge context is now exercised in crypto conformance using a synthetic key, not a real credential. For the next secret-lifecycle slice, [zeroize 1.8.2](https://docs.rs/crate/zeroize/1.8.2/source/Cargo.toml.orig) is a candidate with published MSRV 1.60, not an adopted dependency. Evaluate HMAC internal key copies and erasure limits separately. Peer binding, private bootstrap, production key lifecycle and authorization remain open.

## RustSec parser compatibility correction

CI 47671032330 at 2e9896f passed the Windows and Linux verification jobs (including OS-generated session context) and the license inventory, but cargo-audit 0.21.2 failed loading the current advisory database on a CVSS 4.0 record. No audit verdict was obtained. Upgrade only the isolated CI audit tooling to pinned cargo-audit 0.23.0 and Rust 1.100.0 (see [cargo-audit release](https://docs.rs/crate/cargo-audit/0.23.0) and [Rust release](https://blog.rust-lang.org/2026/11/12/Rust-1.100.0/)). The workspace toolchain remains 1.85.1, and application manifests and lockfile are unchanged. The audit continues to deny warnings against the current database; do not suppress advisories or downgrade the database to force success. The new tool installation and parser compatibility must be verified by CI. The older audit installer also reported yanked tool dependencies; these were audit-tool dependencies, not findings about the NOVA10 lockfile. New tool dependency warnings must be reviewed. Production key lifecycle remains gated on successful audit and separate secret handling review.

## Key lifecycle candidate (test only)

The previous RustSec gate passed at 05ebcb3. Use [zeroize 1.9.2](https://docs.rs/crate/zeroize/1.9.2), pinned as an IPC dev-dependency with alloc only, based on the [official index](https://github.com/rust-lang/crates.io-index/blob/master/ze/ro/zeroize) (MSRV 1.85, not yanked, no activated external dependency). New test-only OneAttemptKey holds an Option of a Zeroizing heap buffer, fills in place and consumes before proof verification. Successful, failed and expired attempts cannot reuse the key; revoke drops the buffer. A failed entropy source cannot yield a live key. Zeroize covers the owned buffer on normal drop, not every compiler temporary, HMAC internal state, swap, crash dump or abrupt termination. No production claims. The next step must review provider internal key copies, key bootstrap, peer identity and license/advisory results; the test-only wrapper is not an authorization mechanism.

## Experimental proof registry boundary

The previous key lifecycle fixture passed on both target platforms at 599df32. Promote its candidate logic into nova10-ipc behind explicit experimental-auth feature, disabled by default. Preserve the exact audited dependency graph; no runtime or CLI activation. The host-owned ProofRegistry composes the existing ChallengeRegistry with a private session-key map, binds each key at issuance, consumes before MAC verification, and retains challenge history after failure or cancellation. Host tick removes expired keys without evicting history, while clock regression clears the registry. The result is a MAC verdict only, not an authenticated session token. Trusted host inputs and safe key bootstrap remain required. Neither OS peer attestation, complete provider memory erasure, host-proof wire exchange nor authorization is provided. No duplicate production launch path.

## Cross-language proof fixture (proposed)

The existing mandatory Python CI step also runs a feature-gated runtime proof test. A fixed isolated Python interpreter and script use standard-library HMAC/SHA-256, independently assemble the canonical transcript from four fixed-width synthetic bootstrap fields, and return a length-framed ASCII hex MAC. Rust checks the real ProofRegistry, consuming the challenge before verification, and checks replay, wrong role, context, MAC and tag length. The test uses bounded output receive and explicit owned direct-child cleanup; the fixture does not launch descendants. The 128-byte input uses public synthetic keys only, not a qualified production key bootstrap. No peer identity, production wire negotiation, mutual authentication, memory protection in Python, transport admission or authority is implied. Default runtime feature remains off; no new external packages.

## Diagnostic process context proof qualification

The fixed Python proof fixture now keeps stdin open across the proof verdict so that the host can check the same live child before and after verification. Linux uses the opt-in snapshot's canonical big-endian PID (4), parent (4) and start ticks (8) bytes as public diagnostic context, SHA-256 domain-separated with the session ID. The test compares a second owned child and verifies that an altered diagnostic context changes the MAC verdict. This is not a peer credential or production channel-binding derivation: PID reuse, procfs trust, handle inheritance, TOCTOU and OS sender identity remain unresolved. Windows capture remains explicitly unsupported. The current observation entrypoint and default features are unchanged; no dispatch or second production transport path is introduced.

## Windows safe-call candidate (test only)

The previously reviewed winsafe route requires a raw-handle boundary and a newer compiler. A different candidate, [win-custody 0.1.6](https://docs.rs/win-custody/latest/win_custody/struct.Process.html), provides safe Process::from_child(&Child), pid() and creation_time() APIs. Its [process source](https://docs.rs/win-custody/latest/src/win_custody/process.rs.html) shows duplication of the existing handle with inheritance disabled, GetProcessId and GetProcessTimes using local output storage; those three functions were inspected, not the entire library. Official index declares MSRV 1.77 and windows-sys ^0.61, with no other normal dependency; pin the resolved Windows dependency chain via the official index. The library exposes other capabilities, including launch and token functions, which are not adopted. Test-only qualification retains the original Child ownership and separately owned query handle. Existing runtime capture still rejects Windows; no PID reopen, raw-handle conversion, toolchain change, unsafe-policy exception, production peer binding or authorization. Require actual Windows CI and lockfile audit before enabling any runtime adapter.
