<!--
Dosya Yolu: REPO_ROOT/docs/compatibility-inventory.md
Amac: Foundation uyumluluk kanitini ve eksiklerini izlemek
Modul - Markdown
Version: 0.1.0
Aciklama: Public test delili ve eski davranislarla esdegerligin ayrimi
Bagimli Oldugu Katman: Documentation
-->
# Foundation compatibility inventory

Evidence baseline: [`314003e07da96ed36a012392c94e344544ff452b`](https://github.com/TurkuazSoft/Nova10/commit/314003e07da96ed36a012392c94e344544ff452b).
[Windows and Ubuntu CI](https://github.com/TurkuazSoft/Nova10/actions/runs/47654729569)
passed format, Clippy, workspace build and tests, and the `nova10 --version`
smoke. This is Nova10 baseline evidence, not a Nova9 compatibility verdict.

| Behavior | Nova10 evidence | Evidence still required for adoption |
| --- | --- | --- |
| CLI entry point | [CLI tests](../crates/nova10-cli/tests/cli.rs): version, help, unsupported arguments | Approve the expected user-visible options and exit codes; no drop-in equivalence assumed. |
| Message format and bounds | [Wire vectors](../crates/nova10-ipc/tests/wire_conformance.rs), [stream tests](../crates/nova10-ipc/tests/stream_transport.rs): exact v1 bytes, length ceiling, truncation and loopback | Compare approved representative fixtures by message meaning; do not assume legacy wire interoperability. |
| Observation ordering and expiry | [Lifecycle tests](../crates/nova10-runtime/tests/lifecycle.rs): heartbeat, deadline, rejection, cancellation and clock regression | Compare observable transitions and failure codes. Per-session replay checks do not prove cross-session protection. |
| Direct child cleanup | [Owned-child tests](../crates/nova10-runtime/tests/owned_child.rs), [private-pipe tests](../crates/nova10-runtime/tests/worker_pipe.rs): exit, reap, cancellation/timeout and rejection | Verify production identity, bounded I/O and descendant containment separately. Fixed test fixtures are not a worker-launch acceptance test. |
| Authority, recovery and isolation | Observation does not authorize execution; private-pipe fixture rejects REQUEST | Identity, capability enforcement, durable idempotency, crash recovery, sandbox isolation and secret redaction remain separate acceptance gates. |

For each future comparison, record the agreed behavior, baseline revisions
for both implementations, platform, fixture provenance, expected outcome
and observed outcome. Use synthetic public fixtures where possible. Keep
private inputs and raw outputs out of this repository; record only approved
non-sensitive conclusions. Mark an unrun or inequivalent case explicitly.

Cross-language synthetic coverage added in [Python worker tests](../crates/nova10-runtime/tests/python_worker.rs) and [fixture](../crates/nova10-runtime/tests/fixtures/observation_worker.py): exact host probe, HELLO/heartbeat and rejection of request, replay and incompatible version. New Windows/Linux CI evidence pending; no Nova9 equivalence or production identity claim.

Windows/Linux Rust/Python wire conformance passed at [`1eaaf28`](https://github.com/TurkuazSoft/Nova10/commit/1eaaf289351424b04b7b5c6a758ac668e15ddfea) ([CI 47662138551](https://github.com/TurkuazSoft/Nova10/actions/runs/47662138551)). Cleanup hardening adds injected transport failure and dual-cause tests; verification pending. No identity or legacy parity result is implied.

Cleanup hardening passed on Windows/Linux at 7f57e53 (CI 47662497493). Owned output pipe adds real silent and partial-frame timeout tests and explicit reader cleanup reporting; new CI pending. This does not qualify process identity or containment.

Owned pipe tests passed at e09ab23 (CI 47663097623). Linux process-instance diagnostics and non-Linux explicit rejection tests added; CI pending. Neither peer authentication nor cross-platform identity parity is established.

Linux diagnostic identity and Windows unsupported rejection passed at 6d42e1a (CI 47664584402). Windows handle bridge adds a real handle duplication and ownership test; creation-time query and peer identity remain unqualified. New CI pending.

Windows handle ownership passed at 7cdf54e (CI 47664810948). Linux pipe instance continuity adds adoption-time and per-frame diagnostic checks, mismatched-instance cleanup and exited-child rejection. CI pending; Windows creation-time query and peer attestation remain unqualified.

RustSec and license inventory passed at 05ebcb3 (CI 47674650703) for the prior locked graph. Key lifecycle candidate adds OS entropy, single-attempt key ownership and zeroizing heap storage tests with an expanded dev-only lockfile; new CI pending. No peer attestation or production key security qualification.

Key lifecycle verification passed on Windows/Linux at 599df32 (CI 47681083543), with the identical dependency graph audited at f8dd107 (CI 47679550058). The new opt-in library proof registry requires separate feature CI. This does not establish authenticated peer or execution authority.

Feature-gated cross-language proof fixture added for actual Python HMAC and Rust ProofRegistry. Synthetic bootstrap and negative tests do not establish OS peer binding or production secret distribution. New CI pending.

Rust/Python proof conformance and dependency audit passed at 541f7dc (CI 47681810167). Linux live snapshot/MAC composition and non-Linux unsupported-platform check added; new CI pending. The diagnostic context does not establish OS peer attestation or safe secret delivery.

Windows candidate creation-time query added to process_identity test via safe public win-custody API and original Child handle. Linux live proof and Windows unsupported capture checks passed at 3437d96 (platform jobs CI 47689028863). Candidate dependency graph and native query test remain unverified; no production peer attestation.

Windows original-handle creation-time candidate and expanded dependency audit passed at df5d5e1 (CI 47689223132). The existing experimental-auth feature now includes Windows capture/verify and cross-platform diagnostic proof tests; new CI pending. Default observation and production authorization remain unchanged.

Cross-platform experimental identity and Python proof jobs passed at af01ffa (CI 47690471593). The new ProcessProofAttempt library composes the already-tested snapshot and one-use registry with explicit revocation and direct-child cleanup. Native Python conformance covers success and rejection; new CI pending. No peer-attested transport or task authorization.

Fresh OS entropy bootstrap and cross-launch replay tests added to the existing experimental Python conformance fixture; prior process-proof compile/test results pending. No production channel attestation or key distribution is qualified.

Both platform verification jobs passed at dc75a35 (CI 47691058020). Experimental versioned proof frame and terminal wire rejection tests added; new CI pending. This does not qualify production transport.

Versioned proof frame tests passed both platform jobs at f31cfab (CI 47691327624). Bounded proof wait adds terminal EOF, truncation, silence and receiver-disconnection test coverage; new CI pending. OS I/O cancellation, peer identity and production bootstrap remain unqualified.

Bounded proof wait platform tests passed at 2618883 (CI 47691552722). New opt-in original-child pipe exchange and explicit cleanup outcomes are unverified; no production admission or OS peer attestation.

Owned original child pipe tests and audit passed at f7a132b (CI 47692204623). Experimental follow-on heartbeat integrity derives a separate key after one-use proof and adds bounded sequence/MAC validation; new CI pending. This is not a qualified authenticated worker session or live post-proof channel.

Message integrity vector was independently recomputed with Python and matches the Rust fixture. Cross-process Python follow-on integrity tests added for the existing verifier; CI pending. Production authenticated transport remains unqualified.

Follow-on heartbeat integrity and independent Python fixture passed Windows/Linux and audit at 5c9d74d (CI 47693965723). Added bounded verifier lifetime and existing semantic replay policy; new CI pending. Continuous process and channel integration remains open.

Observation lifetime CI 47694518592 stopped at rustfmt; correction and process-bound diagnostic heartbeat continuation added, new CI pending. Original child continuity and shutdown are exercised through the existing Python fixture, without production worker admission.

Process-bound observation tests passed on both platforms and dependency review at dd1c595 (CI 47804867268). Original pipe proof plus two-heartbeat diagnostic exchange and strict observation records added; new CI pending. No production admission or Nova9 parity qualification.

Owned observation CI 47806322527 dependency audit passed; platform jobs stopped at rustfmt. Corrected format and added a host-local default-deny diagnostic capability policy prototype using existing semantic envelopes; CI pending. No worker task admission or Nova9 behavior equivalence.

Owned observation and host-local diagnostic policy passed at ea3f5a3 (CI 47876416278). Added read-only sandbox qualification boundary, with all native isolation requirements explicitly unqualified. CI pending; no isolation evidence or worker admission.

Sandbox contract passed at 1ae16a5 (CI 47886973732). Added Linux native no-new-privileges kernel flag qualification using a fixed trusted test executable; new CI pending. This is a partial native diagnostic and does not satisfy the sandbox admission requirements.

Linux native flag CI 47897650607 stopped at rustfmt; assertion formatting corrected at 029145d. Existing Windows dependency now exercised by fixed Job Object integration tests for kernel limit readback, one-process admission, kill-on-close and explicit termination. New CI pending; no descendant containment or sandbox admission claim.

Linux capability-set diagnostic extension and Windows AppContainer candidate review added. No CI run visible for prior native candidate heads 029145d and 152cfa5 at inspection. New CI pending; no native isolation or AppContainer qualification claim.

Local Linux kernel experiment with setpriv 2.41.5 and a fixed Python child distinguished existing flags (nonzero effective/permitted/bounding sets under a privileged host) from the added bounding-set drop (all five masks zero, NoNewPrivs=1). Both children reaped. Updated the Rust native fixture to require the stronger result. This is local OS evidence only, not a Rust CI pass. Hosted CI remains unavailable; no full sandbox qualification.

Current unprivileged Linux experiment (UID 1000): NoNewPrivs enabled and four active masks zero, bounding set nonzero. Bounding-set drop returned exit 127; user and mount/network namespace probes returned exit 1. Split required foundation and explicitly selected strict native bounding-set tests; strict qualification remains NOT RUN in default script, not PASS. Rust/PowerShell verification and native filesystem/network acceptance remain pending.

Local Linux 6.18.64 namespace experiment (UID 0): distinct user/mount/net namespaces, temporary directory overlay hid host sentinel, host loopback denied with ENETUNREACH, host data intact. Independent strict namespace fixture added; committed fixture execution and Rust/PowerShell CI pending. Local strict capability experiment also observed all five masks zero; tests are separate, no combined isolation or general sandbox qualification.

87baf0d CI 47910599123 platform jobs passed: Linux required active-set diagnostic and both Windows Job Object candidate tests confirmed by logs; strict Linux tests NOT RUN. Combined namespace-plus-empty-capabilities fixture added, not yet executed. No full sandbox or production admission qualification.

Platform jobs passed at 81060b7 (CI 47911458631); strict combined namespace test not selected. Added fixed native Seccomp positive/negative syscall test to required Linux foundation and strict combined fixture. New verification pending. Not a complete syscall policy, production adapter or full sandbox qualification.

All platform and audit jobs passed at b4d8e95 (CI 47911971943), including actual standalone Linux Seccomp denial. Strict combined Linux tests NOT RUN. Added Windows fixed descendant creation positive/negative Job Object limit test; new CI pending. No full sandbox qualification.

aa8c895 platform jobs passed at CI 47913344390, including actual Windows descendant creation limit test. New fixed root/leaf live transport cleanup case added; CI pending. Leaf socket closure is not full process-tree attestation.

CI 47913825478 stopped on rustfmt before live descendant transport test; dependency review passed. Corrected exact wrapping and added required Windows ordinary-primary-token AppContainer negative control. New CI pending. AppContainer positive launch/host-side identity/access isolation remain unqualified.

b875f00 CI 47915865505 platform jobs passed; Windows log confirms live descendant socket closure and ordinary primary-token negative control. Added opt-in suspended AppContainer identity fixture; positive test NOT RUN. No worker execution or filesystem/network admission evidence.

02b4b6b passed CI 47916610540 (three jobs); positive AppContainer test NOT RUN. Existing Windows hosted matrix now requires the positive suspended identity test. New CI pending; no positive token evidence until logs confirm it.

dc455fe CI 47917698263: Linux and audit passed; Windows negative control and temporary AppContainer profile creation succeeded; CreateProcessW failed with WinError 203 before token verification. Added fixed two-variable minimal environment correction, still mandatory positive CI; verification pending, no AppContainer admission.

6b7f0e6 CI 47927333690 both platform jobs passed; Windows actual suspended AppContainer original-token/SID/capability verification and cleanup confirmed. Environment correction resolved observed error 203. Added combined creation-time Job Object membership/limits/termination test; new revision pending. No production execution or complete isolation.

47232c5 CI 47927892679 all three jobs passed; combined AppContainer identity/creation-time Job Object and cleanup verified. Added separate fixed system help execution under the same qualified pre-resume conditions, preserving the suspended termination test. New hosted execution test pending; no file/network isolation or production admission claim.

3e606aa Windows and Linux platform jobs passed at CI 47989200899; fixed AppContainer execution confirmed by log. New token-scoped synthetic file access positive/negative probe added and required in the suspended case. NOT RUN at this revision; no worker filesystem or network isolation claim.

319bd30 platform jobs passed at CI 47989777644, including native token file access positive/negative checks. Added third fixed Rust AppContainer live file access case with exact staged ACL and Cargo artifact discovery. New CI pending; no broad filesystem/network isolation or production admission.

d249a65 platform jobs passed at CI 47990159518, including WINDOWS_APPCONTAINER_LIVE_FILE_ACCESS_PASS. Added mandatory fixed live IPv4 loopback denial with host positive controls and dedicated success exit marker to the same case. New CI pending; full network isolation unqualified.

ae77024 CI 47990480478: Linux passed; Windows live loopback exact-error assertion failed after two seconds, raw OS error None. Add typed Rust diagnostic distinction, read-only exact SID loopback exemption check and separate timeout NOT QUALIFIED marker. New CI pending; network admission remains denied.

be637d4 CI 47990914518 platform jobs passed; live file access PASS, no loopback exemption, timeout observed and explicit Windows network denial NOT QUALIFIED. Added experimental Rust JobCustody native limits/readback/termination with fixed native unit tests, no launch API. New CI pending; production sandbox still denied.

18dd82e CI 47991450670 stopped at rustfmt on both platforms before native JobCustody tests. Applied reported formatting changes and added consuming termination-request ownership type with empty-job and real child checks. New CI pending; no sandbox admission.

a26d0dd CI 47991955400 Linux and dependency-review passed; Windows feature test compile failed E0106/E0596. Corrected test-only Launch lifetime/mutability and moved existing feature Clippy ahead of native fixtures. New Windows native JobCustody result pending.

13ca103 CI 47992558935 all three jobs passed; native Rust JobCustody tests confirmed in Windows logs. Added exact locked public crate source inventory to existing Windows verification for AppContainer API selection. New CI pending; source inventory does not qualify an adapter. No dependency/toolchain changes.
