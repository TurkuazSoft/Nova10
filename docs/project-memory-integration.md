<!--
Dosya Yolu: REPO_ROOT/docs/project-memory-integration.md
Amac: Kanonik Nova10 runtime kalici hafiza entegrasyon kaydi
Modul - Markdown
Version: 0.18.0
Aciklama: Modelden bagimsiz hafiza portu, kabul ve yetki sinirlari
Bagimli Oldugu Katman: Documentation | Service | Repository
-->
# MEM-07a - Product storage integration (2026-12-18)

- GOAL: Persistent project memory in the canonical Nova10 application;
  database-independent repository/service boundary.
- CANONICAL_ENTRYPOINT: existing `nova10` runtime, no second CLI or server.
- REPO_BRANCH: TurkuazSoft/Nova10 feat/nova9-revision, draft PR #4.
- BASE: 8543a74841a94f9d44a9ad1f44d1ea776423b14c. Optional BILGE
  source 9fd1dffbef2ce65ab916d905def3a63b417a2964 (draft PR #2),
  Foundation CI run 50374280157 PASS. The product baseline Foundation
  CI run 50118767608 FAIL (native formatting verification).
- DELIVERABLE: port model-independent source to existing product
  services/repositories/tools layers; initialize a dedicated persistence
  repository in RuntimeCompositionRoot when explicitly opted in.
- NON_GOALS: no full branch merge, no BILGE model or vector provider
  activation; no model downloads, automatic learning, new HTTP route,
  CLI command registration, data migration or production release.
- ACCEPTANCE: repository persistence across independent processes,
  confirmed context scope, review/CAS/tombstone contracts, default-deny
  configuration, actual canonical operator view contract and later
  native authorization + product runtime acceptance.

## Runtime and storage

Existing config/bootstrap.yml runtime_host.project_memory_storage_enabled
defaults false; legacy configurations without the field remain false.
Invalid non-boolean values fail validation. Explicit enablement prepares
an isolated schema-v3 SQLite database in the trusted Nova10 OS application
data root (memory/project-memory.sqlite3), bundled config only.
No Nova9 state, CWD-based paths, auto-discovery, database overwrite or
auto-migration. POSIX memory directory requires owner and private mode;
existing DB is checked for regular file, owner, and single hardlink.
Preflight path checks are not a race-proof filesystem sandbox. Windows
ACL and live secure storage admission still need platform verification.
SQLite plaintext is not encryption; real sensitive data must not be
admitted without verified storage/access policy.

RuntimeComposition exposes the repository to trusted host composition,
not to a model, worker, route or CLI. Initialization only creates/checks
schema. Native authority must separately bind principal, per-project
access, request, exact record and target provider before content reads,
writes, review or disclosure. Local HTTP bearer alone is not sufficient.
Memory proposals remain data, never capability grants. Default runtime
behavior is unchanged. BILGE-specific code/model remains in PR #2.
Generic semantic port remains injectable, absent by default.

## Source and verification

Model-independent source copied from exact BILGE SHA above with package
imports, path metadata and test adaptations; no BILGE-specific source in
product. Product and BILGE branch changes must be kept in sync until the
shared canonical code ownership is consolidated; no automatic two-way
sync. This candidate also reuses real OperatorCliView in product tests.

Local Python 3.12: 92/92 selected unittest methods PASS, real temporary
SQLite including independent process restart, owner/path checks, replay,
scope and review; semantic provider replaced by synthetic fixtures.
Four additional actual bootstrap loader configuration checks PASS
(default, omitted, true, invalid string); staged Python AST syntax PASS.
Existing CI matrix receives the same dependency-free unit/contract list
before native verification. Native format/build, Windows ACL,
complete runtime start/stop through nova10, real authorization and model
inference NOT RUN locally. Prior product native formatting failure
remains a delivery blocker; no bypass or merge.

Next: bind memory access to native authority for actual project/session
selection in the existing product runtime, then implement authorized
record capture and model context handoff with exact revision recheck.
Do not enable storage or expose memory queries by default.


## MEM-07b - Durable goal completion capture (2026-12-18)

Baseline f9ecf7a7f73f5e7ca2222fc515855bc0c4bdbda1, PR #4. Foundation
CI 50375370914: Linux memory tests PASS; Windows memory test FAIL
(WinError 32 during cleanup of foreign database fixture); native Linux
formatting FAIL, Windows native verification skipped after test failure.
Dependency audit PASS. Fixed fixture connection lifetime using closing;
Windows revalidation pending. No native gates removed.

- Existing GoalCompletionService.read_finalized_evidence is read-only.
  Requires a completed GoalRecord and completed durable receipt, actual
  execution receipt/assignment identifier, matching current plan and
  authority snapshot, required milestone checks, and repeated current
  goal/receipt reads. No state mutation or worker invocation.
  Minimal FinalizedGoalEvidence carries identity and revision metadata,
  never raw output, title or model-generated content.
- GoalMemoryCapture admits one deterministic TASK summary per project
  and goal through existing MemoryProposalAdmission with VERIFIED_EVENT
  (durable application event, NOT native worker attestation). Separate
  trusted host policy for exact principal/project/request/goal and
  storage, scope and evidence rechecked before admission. A different
  request cannot duplicate a completed event, and deletion/correction
  cannot be replayed to resurrect/overwrite the record. No automatic
  capture of failed tasks, action payloads or conversation content.
- RuntimeCompositionRoot has a trusted in-process capture policy port.
  It rejects policy injection in observation-only mode or without storage
  opt-in; existing callers do not supply a policy, hence no capture
  service in canonical default runtime. No HTTP/CLI grant, no native
  policy issuer, no model-provided authority. Project mapping is supplied
  by trusted host policy; no inference from IDs. Preflight checks are
  not atomic with an external authority or both databases.
- Ten new tests: actual temporary SQLite goal, plan, completion and
  memory repositories; actual completion service, synthetic milestone
  verification and host policies; replay, missing/pending receipt,
  milestone failure/revocation, project/principal/storage denial, plan
  supersession, invalid/stale evidence, revocation and tombstone replay.
  Local selected unittest 102/102 PASS; CI includes the new test module.
  Python syntax PASS. No new dependencies, schema, data or model calls.

Next: native-authorized host policy handoff and project mapping; attach
capture to actual supported goal execution lifecycle only after that
authority is available. User preferences and conversation decisions
require independent explicit consent, not inferred goal verification.
Full Windows/Linux runtime smoke and native CI gates remain open.


## MEM-07c - Named preferences, project rules and decisions (2026-12-18)

Baseline 578bd4dc9560ea76d7d58ba8feba75b823bd4fc7 on PR #4.
CI 50376696688: persistent memory contract step PASS both Windows
and Linux (Windows POSIX-mode test skipped by platform design);
native formatting FAIL on both; RustSec audit FAIL due to an advisory
DB transport handshake error (no completed vulnerability assessment).

- Existing MemoryManagement gains SET_NAMED and NamedMemoryIntent.
  Kind.USER slots are per project and authenticated principal;
  PROJECT/RULE/DECISION/EXPERIENCE slots are shared within the authorized
  project. Stable identity is derived from project, kind, owner and the
  explicit validated key; key case and spelling are significant. One
  active canonical record per slot. The record source carries the
  slot metadata, with a project-bound owner hash rather than raw principal.
- Create requires an absent revision, update requires exact current
  revision; no implicit upsert, automatic semantic merge or resurrection
  of a forgotten slot. Same-value update with current revision is a
  no-op after approval. Separate scope authorization, exact intent
  approval, storage approval, repeated read and existing CAS/cleanup
  outbox reused. Generic correction cannot bypass named approval;
  existing explicit forget still works. Tombstones prevent key reuse
  until an explicit future restoration policy is designed.
- ManagementScope and HostMemoryScope add an optional host-owned
  principal identifier (backward compatible for normal memory). Named
  records require a principal even when project-shared; reserved source
  and identity are checked together. Same domain owner check in
  management list/detail and model-context bridge before disclosure,
  preventing private named preferences from becoming another user's
  lexical/semantic context despite overly broad record-ID sets.
  Identity metadata is not authentication; existing host policies
  remain mandatory. Preflight authorization is not atomic with external ACL.
- Eleven new tests with real temporary SQLite and synthetic identity/
  consent policies, including conflict, no-op, reopen, isolation,
  generic correction bypass, revocation, stale update, deletion, malformed
  slots, actual context preparation and target principal rebinding.
  113/113 local Python unittest PASS. CI list extended.
- No automatic preference extraction, conversation learning, native
  issuer, model provider call, new route, schema change or release.
  Existing unslotted free-text proposals are not automatically mapped
  to named keys. Product operator/runtime wiring remains gated on
  trusted native scope and explicit user consent. No product memory
  source duplicated into optional BILGE branch.

Next: native principal/project binding and approved named intent handoff
through the canonical host, then actual conversation/goal memory
readback across sessions. Existing native formatting and audit gates
must pass before delivery.


## MEM-08a - Native disclosure binding and foundation remediation (2026-12-18)

- Baseline 5ceb2070316bce34b363602edfa07b5cabf5cc4a, CI 50379654283:
  memory contracts and dependency audit PASS, native cargo fmt FAIL.
  Separate commit 516d6d213b2d99fa4a424cd2e531ef2dec98dfa1 applies
  all 63 exact cargo fmt log hunks to 10 Rust files using verified
  original source/context. CI 50380456930 then passed formatting and
  default workspace Clippy on both platforms, but experimental-auth
  Clippy failed format_collect in heartbeat hex formatting.
  Replace those allocations with common lower_hex helper in core,
  using identical lowercase two-digit byte encoding; existing
  independent cryptographic vectors unchanged; one new unit vector.
  No lint suppression or workflow gate changes.
- Native memory_authority module adds a pure, fail-closed disclosure
  assessment of an independently issued/current trusted snapshot.
  Exact principal, project, session, request, goal, provider fingerprint,
  serialized fragment SHA256, ordered record IDs/revisions/content SHA256,
  active status, expiry and current policy revision are required.
  1..20 distinct valid records; memory identifier syntax matches existing
  Python memory IDs (including named./proposal. and up to 128 ASCII
  bytes). Distinguish missing, stale, expired, invalid, and mismatched
  scope without logging record content. Five native unit test methods
  added. Eligibility is not an authentication result, capability,
  grant issuer or proof of native session custody.
- Existing MemoryContextBridge exports a metadata-only candidate from
  a revalidated context. The host must supply principal/session/goal
  and an exact target SHA256; target fingerprint must ultimately bind
  canonical approved model and endpoint, not just a user string.
  No raw text or credential returned as candidate; full payload digest
  covers exact UTF-8 fragment and references cover record revision and
  text digest. Empty, stale or retargeted fragments rejected.
  Two additional Python unit tests; local 115/115 memory tests PASS.
- No production native issuer or verified host-to-native IPC handoff
  yet exists; no trusted project membership mapping supplied by the
  current observation-only runtime. New evaluator is not connected to
  a live grant. Nemotron remains proposal-only, existing fixed AURA
  pilot unchanged. No model input sent, no memory feature enabled,
  no new CLI, endpoint, schema, capability, or release.
- Rust toolchain unavailable locally: new Rust fmt/build/Clippy/unit
  NOT RUN locally; existing CI mandatory checks unchanged. Full
  foundation result for final candidate pending.

Next: reconcile native CI blockers, bind candidate assessment to the
existing trusted host lifecycle and a real independently authorized
grant source; then revalidate immediately before actual provider
transport. No enabling remote disclosure based on a candidate alone.


## MEM-08b - Existing Nemotron transport handoff (2026-12-18)

- Baseline 1d32cb72059ca9b4091fa785c25208dc32357d92; CI
  50381232760 memory and dependency audit passed, native format failed
  on one new valid_digest expression. Apply exact reported rustfmt
  correction without weakening any checks.
- Optional host-only MemoryPlanContext binds the verified goal, exact
  UTF-8 payload, current record revisions and selected endpoint/model
  fingerprint. Provider factory binds the approved endpoint and model.
  Existing bridge rejects missing trusted assessment, goal/target
  mismatch, stale context or denied assessment before sending.
- Revalidate and assess before provider creation, immediately before
  the single transport call, and after response. Late revocation
  rejects the proposal but cannot undo a disclosure already sent.
  Preflight is not atomic with an external authority. Bound request
  size accounts for exact transport JSON encoding including Unicode.
  Retrieved content stays untrusted user-role data; no new capability,
  no automatic execution, and fixed AURA response validation retained.
- Eight new local tests include real temporary SQLite, synthetic
  policy and HTTP loopback with a fake model result; 156/156 total
  memory and existing Nemotron tests PASS locally. Extended CI test
  list. Native Rust build, fmt and Clippy not run locally (toolchain
  absent); final CI pending.
- No production caller, independently authorized native issuer,
  trusted IPC lifecycle binding or native grant wired yet. The
  assessment callback is an in-process contract, not proof of native
  custody. Default bridge remains closed to memory and no real
  Nemotron request or user memory disclosure was performed. No
  storage schema, release, main merge or BILGE branch changes.

Next: implement trusted native lifecycle/issuer integration with
explicit user consent and single-use disclosure authorization before
enabling production memory, then verify with real approved model
readback and cross-session acceptance.


## MEM-08c - Native single-use consent lifecycle (2026-12-18)

- Baseline bb5d0aee7638a9708bb5db22f7e59842617df02b:
  CI 50382701637 all three jobs PASS (Windows/Linux Foundation and
  locked dependency review). This is baseline evidence, not new SHA CI.
- Native MemoryDisclosureSession holds a bounded, in-process set of
  independently approved grant snapshots scoped to exact principal,
  project, session and fixed policy revision. Admit once, preflight,
  consume before send, accept the response once, or revoke/close.
  Duplicate request/grant identifiers are rejected without eviction;
  maximum 256 requests per session, maximum grant lifetime 300 seconds.
  These are conservative initial limits, not user-configurable policy.
  Clock regression or policy revision change closes the session.
  Four native unit tests cover phase, replay, scope, revocation and expiry.
- Existing Nemotron bridge replaces the repeatable assessment callback
  with an explicit preflight/begin/finish/revoke trusted adapter
  contract. Revalidate exact context and goal before beginning and
  finishing. Failure after attempted begin burns the request, including
  transport failure or denied/invalid response. No automatic retry.
  Existing no-memory path unchanged. Local 157/157 Python tests PASS
  including synthetic single-use and failed transport regression.
- GOAL: secure persistent memory in canonical nova10. No alternate
  entrypoint, new IPC route, schema, product dependency, release or
  BILGE branch change. Native compile/fmt/unit NOT RUN locally, CI pending.
- BLOCKERS: native observation-only host is not a verified end-user
  session, does not implement project membership or consent issuer.
  The new Rust lifecycle accepts only trusted in-process snapshots and
  retains borrowed metadata; a real host adapter must own those
  snapshots and serialize lifecycle transitions. Its state is not a
  durable ledger and cannot prevent replay across recreated session IDs.
  Fresh authenticated sessions, independent consent, authority revision
  updates, and transport custody remain mandatory. The Python gate
  protocol is not itself native enforcement and is not wired in the
  production composition root. No real memory disclosure or model call.
  Revocation cannot recall already-sent data.

Next: bind a genuine authenticated principal/project/consent source,
owned lifecycle state, and trusted native transport custody rather
than treating observation, a Python callback or a model as authority.


## MEM-08d - Owned consent state and cross-session recall (2026-12-19)

- Baseline 5dc0564751d443cd2cb2cf840469adc10e10935b:
  CI 50383402882 Python memory/transport contracts (149 tests on each
  platform) and dependency audit PASS; both native jobs failed at
  rustfmt (four hunks in memory_authority.rs). Apply reported format
  corrections, retain all CI gates. New native build/fmt/Clippy/unit
  NOT RUN locally (no Rust toolchain); new CI pending.
- Native session now owns its validated principal/project/session
  strings and admitted grant metadata; a transient caller buffer may
  be discarded immediately after admission. No raw memory text,
  credentials or new dependency. Reuse existing exact binding
  evaluator on the owned snapshot. Bounded grants remain 256/session;
  revocation of an unknown request closes the session fail-closed
  instead of allowing a later stale admission. Closed sessions release
  stored metadata and cannot reopen. Three native unit tests added:
  dynamic input ownership, revocation before admission and capacity
  without replay tombstone eviction.
- Existing named-memory tests now exercise real temporary SQLite
  reopen with a new independently authorized synthetic session.
  Same remembered preference and payload digest, different request
  and session binding; old session and old draft denied. Forgetting
  the record prevents subsequent disclosure. 158/158 local Python
  tests PASS, including the new cross-session case; no real model call.
- No production identity or consent issuer available in current
  observation-only host. Owned state is not a durable replay ledger,
  nor a trusted principal source or a native IPC binding. Session
  recreation must use a fresh authenticated ID and independent consent;
  do not expose the public library API to untrusted Python/model code.
  No schema/CLI/IPC route/dependency change, no BILGE branch change,
  no production memory enablement, main merge or release.

Next: verified CI for the owned lifecycle, then real local principal
and project membership binding with explicit consent in the existing
canonical host, followed by native transport admission. Do not equate
synthetic session persistence tests with live user authentication.


## MEM-08e - Durable principal and goal-owner guard (2026-12-19)

- Baseline 1100bb66d99059189b8b3a799e055e924c56fad6:
  CI 50458524709 both Python contract runs (150 tests per platform)
  and dependency audit PASS. Native jobs failed at one rustfmt closure
  layout; apply the exact logged correction. No CI gate changes.
- Existing SQLite goal authority repository reads goal owner, principal
  status, goal state and uniquely matching active envelope in one
  read transaction; no title, payload, secret or session token read.
  Reuse the existing unique active envelope query; ambiguous, missing,
  expired, future-issued and mismatched grants fail closed for READY
  goal memory planning. Completed goal capture checks the active
  durable principal/owner and existing finalized evidence.
- Existing runtime composition adds this guard to separately enabled
  goal capture policy and Nemotron proposal bridge. The memory path
  requires explicit guard, context policy and native disclosure gate;
  repeat owner check before transport and after response. Normal
  no-memory plan path unchanged. A disabled/suspended principal
  cannot send through an otherwise permissive memory fixture.
- Four new Python tests include real temporary SQLite principals,
  goal registry, unique envelope, duplicate envelope rejection,
  completed goal admission and revoked owner, plus real durable
  owner suspension before a mocked model transport. 162/162 local
  Python tests PASS, six changed Python sources AST parsed.
  Full runtime composition startup NOT RUN locally; new Rust
  compile/fmt/Clippy/unit/CI pending.
- This is a durable owner preflight, not authenticated client session,
  membership or consent issuer. The existing control-plane bearer
  is installation-scoped and does not prove a specific principal.
  No project membership inferred from goal ID or principal status.
  Explicit project policy and independently authenticated user
  consent still mandatory; native transport custody not connected.
  Read transaction does not make later external transport atomic.
  No real model call, schema/dependency/CLI change or new route.
  BILGE, observation-only mode, main and release unchanged.

Next: add verified principal-to-session and explicit project
membership/consent source to canonical host, retaining fail-closed
policy until native send custody and real end-to-end tests are proven.


## MEM-08f - Explicit versioned project membership (2026-12-19)

- Baseline 1e35e6892deff13a96a2125b55dcb903a282e257:
  CI 50460456613 all three jobs PASS (Windows/Linux Foundation and
  dependency audit). Baseline evidence is not the new candidate CI.
- Existing principal repository adds an additive
  memory_project_memberships table to the existing runtime identity
  database, not the project-memory database. No memory schema version
  change, new datastore, or implicit membership. Separate typed
  membership repository port; create/update uses bounded positive
  monotonic revision, BEGIN IMMEDIATE and CAS. Revocation keeps the
  row; regrant requires an explicit next revision. Principal
  suspension/revocation atomically disables existing memberships;
  reactivation does not restore them. No new admin API or automatic
  role assignment.
- Host scope and native disclosure candidate now carry membership
  revision; existing Rust exact binding also requires positive current
  revision and rejects rebinding. The provider rejects missing/invalid
  revisions. Context bridge supports a membership guard before any
  retrieval; Nemotron bridge requires it before provider creation,
  before transport and after response. Composition uses actual
  principal repository for membership and the existing durable goal
  guard for owner checks. Opt-in completion capture also requires
  matching membership and its original independent storage policy.
- Five additional Python tests, including real SQLite reopen,
  CAS/regrant/ABA, suspension/reactivation, legacy principal schema
  additive initialization, capture approval, and pre-retrieval/transport
  denials. 167/167 local Python tests PASS. Rust existing tests
  extended for membership rebinding and zero revision; Rust toolchain
  unavailable locally; new native CI pending. Full runtime startup
  and actual existing-install migration NOT RUN.
- Membership is not a login, per-request consent, or native grant.
  Changes are restricted to trusted internal repository callers;
  no real membership provisioned. No authenticated client-session
  issuer or native transport custody is connected. Current native
  observation-only host remains disabled for model memory. Policy
  must verify membership revision together with independently issued
  consent; a revoked request cannot be restored by membership regrant.
  Preflight checks do not close the cross-database/network race.
  No live user data/model call, BILGE change, main merge or release.

Next: connect explicit user-approved consent to an independently
authenticated session in the canonical host and retain native
single-use send authority; verify revoke/restart and end-to-end
readback before enabling production memory.


## MEM-08g - Exact disclosure review and durable single-use consent (2026-12-19)

- Baseline 9567281394cffebbe96de4c60f5240409a141b31:
  CI 50466344381 all three jobs PASS (Windows/Linux Foundation and
  dependency audit). New candidate CI remains separate.
- New MemoryConsentPreview carries exact revalidated fragment and
  actual Nemotron destination/model; verifies both hashes, ordered
  record references, membership revision, session, principal and
  request/goal. The preview is transient and excluded from repr.
  Trusted host must independently authenticate the specific session
  and obtain explicit approval of this exact preview; reauthenticate
  before recording. Initial consent lifetime at most 300 seconds
  from review start; no auto approval or reuse.
- Existing runtime identity repository adds
  memory_disclosure_consents table, not a memory repository schema
  migration. Persist only session/request identifiers, canonical
  SHA256 binding digest, times and state; not raw fragment, query,
  credentials or endpoint/model strings. Atomic CAS marks approved
  receipt spent before transport; finished and revoked are terminal.
  Cancellation before confirmation records an irreversible tombstone.
  Concurrent consumers of the same receipt cannot both win; reopen
  preserves terminal state. No deletion/eviction of replay tombstones
  in this slice; retention and durable session uniqueness still open.
- Existing Nemotron bridge requires both durable consent service and
  independent native gate plus current membership, goal and context.
  Consume durable record before native begin, finish both after
  response and revoke on failure; a failed native begin burns consent.
  Existing no-memory proposal path unchanged. Runtime composition
  provides review service only for explicit trusted policy and
  storage opt-in outside observation mode; existing default stays
  closed. Provider can produce exact preview without calling model.
- Six additional tests: exact preview and target, denied approval or
  session, expiry, cancellation before grant, concurrent CAS, restart
  replay, successful fixture send with both gates and failed native
  begin. 173/173 local Python tests PASS, six changed Python files
  parsed. New Rust/Windows/Linux CI and full app startup NOT RUN
  locally; no Rust source changed this slice.
- Receipt is user-review evidence, not native authority or a login.
  Existing host has no verified client-user session/interactive
  approval source or native send custody. Callback fixture and
  durable proof are not a genuine authenticated user interaction.
  No real user data or model call. Wall-clock bounds do not establish
  cross-restart monotonic time; use fresh independently authenticated
  session IDs. Preflight/CAS does not make external I/O atomic;
  revocation cannot undo bytes already sent. No new CLI/HTTP route,
  BILGE change, main merge or release.

Next: canonical authenticated operator session and explicit approval
interaction, native gate adapter/custody, then actual model smoke
and persistent memory end-to-end acceptance without bypassing gates.


## MEM-08h - Canonical host review orchestration (2026-12-19)

- Baseline 2b5a05457ea4031183c51e623cab7d7c5104d9a5:
  CI 50466991788 Windows/Linux verification and dependency review PASS.
  This is baseline evidence, not the new commit's CI.
- Existing runtime composition supports an explicit trusted
  MemoryContextPolicy only when the separate consent policy and
  storage opt-in exist outside observation mode. It binds the actual
  memory repository, independent read/disclosure/token policy, current
  session authentication, durable goal and membership checks.
  No semantic provider, new CLI or HTTP route is added.
- Existing Nemotron bridge review_memory orchestrates the exact preview
  and durable consent before any live provider or native send grant.
  The factory now reads and validates the same enabled model/endpoint
  config without secrets or network. After the user approval callback,
  recheck authenticated session, project membership, current goal,
  canonical plan, destination and entire memory draft; do not persist
  approval if any check fails. Existing prepare retains consent and
  native gate checks independently. No implicit grant or request retry.
- Six new Python tests, including real temporary SQLite record mutation
  during review, target/policy/session/goal changes, denial before read
  or target lookup, no early transport, successful fixture review then
  proposal, and secret-free target resolution. 179/179 focused tests
  PASS; eight changed Python sources parsed. Full canonical runtime,
  real user interaction, Rust and platform smoke NOT RUN locally.
- Security: shared control-plane installation bearer and active principal
  status do not authenticate an individual user session; existing
  presence lease is not a session binding. No user authentication
  mechanism was selected or activated. The host still needs an actual
  authenticated local user session issuer and interactive approval
  adapter; no automatic face enrollment, credential prompt or live
  model access is introduced. Native custody remains independently
  required and is not connected. No raw preview persistence/logging,
  production enablement, BILGE change, main merge or release.
- Remaining: choose and qualify the canonical operator authentication
  and interaction mechanism, then implement native send custody and
  actual model smoke with synthetic data. A callback or receipt alone
  is not proof of actual user interaction or an atomic external send.


## MEM-08i - Windows process-account session binding (2026-12-19)

- Baseline f44c6534404c20de847dee81316ac9d0e1596f05:
  CI 50467471981 completed SUCCESS. New candidate CI is separate.
- Existing runtime identity repository has an additive Windows account
  enrollment table. Explicit internal enrollment stores only the local
  SID SHA256, principal, active flag and monotonic revision; unique
  account mapping, stable SID, CAS and no automatic enrollment.
  Principal suspension invalidates the binding atomically; reactivation
  never restores it. No actual account provisioned. Reassignment to
  another SID/account is intentionally unavailable in this pilot;
  enrollment administration and recovery require an explicit design.
- Windows adapter reads the current process primary token with TOKEN_QUERY
  via GetTokenInformation (TokenUser, TokenStatistics, TokenSessionId).
  Uses system-directory DLL resolution, bounded buffers, handles
  closed, SID string freed, rejects impersonating threads and nonlocal
  console process sessions. A process account/logon observation is not
  proof of an unlocked desktop, physical presence, or the identity of the
  human looking at the display. RunAs, lock/logout races and same-account
  malicious software are not solved by token observation.
- Trusted local host may explicitly inject WindowsMemoryOperator into
  the existing composition root only with memory-storage opt-in and
  outside observation mode. It opens an ephemeral random session ID
  bound to the enrolled account, current token logon ID and console
  session. No auto-open, HTTP route, CLI or face enrollment. Recheck
  exact durable enrollment and OS observation at each consent check;
  failure, clock regression, explicit closure or 900-second absolute
  expiry terminates it. Separate independent per-request approval,
  membership, goal, read/disclosure and native authority remain required.
  The production canonical observation path remains default deny.
- Five new focused Python tests: real temporary SQLite enrollment and
  restart/suspension CAS, mismatched account, changed logon during consent,
  expiry/close/new session, clock regression and native probe contract.
  Local 184/184 PASS; Linux probe returned unavailable as intended.
  Real Win32 token ABI test is included in the existing Windows CI
  suite; local Windows, real desktop login, full runtime and model smoke
  NOT RUN. A Windows service runner can test token query, not human
  interaction; physical console behavior requires Windows client UAT.
- Reference: Microsoft GetTokenInformation, TOKEN_STATISTICS,
  ConvertSidToStringSidW and WTSGetActiveConsoleSessionId documentation
  (read-only API contracts, not platform qualification).
- No new dependency, production release, BILGE or native send enablement.
  Remaining packages: real local operator approval interaction and
  enrollment, native transfer custody, end-to-end Windows/model
  acceptance. The Windows process-account binding is not production
  authentication on its own; no consent dialog or live model configured.


## MEM-08j - Native local operator review dialog (2026-12-19)

- Baseline 6e6e83e91f460b23912bcd8f4d7af72bcb4af3bb:
  CI 50493034836 completed SUCCESS. New candidate CI is separate.
- The existing opt-in WindowsMemoryOperator can omit its alternate
  trusted in-process approval callback; runtime composition then uses
  MemoryConsentView with the existing WindowsMemorySession
  authenticate callback and native Windows TaskDialogIndirect.
  No new CLI, web route, service, runtime mode or automatic operator
  enrollment. Canonical observation-only process still denies model
  and memory transfer. No live provider is constructed during review.
- Exact project, goal, request, endpoint, model and full payload appear
  in a reversible JSON display; control characters, bidi/invisible and
  unsafe markup characters are escaped. Turkish Latin letters remain
  readable. Bounded pages, explicit next and then final one-request
  approval; no silent truncation. Default cancel, close/Escape,
  unavailable native dialog, non-Windows, reentrancy, clock regression,
  session loss and review deadline deny. Deadline is 295 seconds inside
  the existing 300-second receipt bound. Page wrapping is display only.
  The OS timer checks session/deadline periodically; service rechecks
  exact current binding after interaction before durable receipt.
- Win32 common-controls v6 uses the fixed module-relative assembly
  manifest and scoped activation context; no downloaded dependency.
  Native TaskDialog uses OS-controlled controls (no separate themed
  application, custom palette or preference store); native accessibility
  settings are not overridden. Transient dialog is not a new main UI
  or version source. Custom three-theme application settings remain
  outside this CLI/native-modal scope. Physical Windows UAT must verify
  actual rendering, text wrapping, DPI, keyboard, high contrast and
  cancel/focus behavior; not claimed as passed.
- Five new Python tests: exact reversible visible content, receipt
  only after final explicit decision, cancel/session-loss refusal,
  timeout/clock/reentrancy/backend error, Win32 ABI/platform contract.
  189/189 local focused tests PASS; five changed Python sources parsed
  and XML manifest parsed. Windows CI includes real activation-context
  and TaskDialogIndirect export check, not modal interaction.
- Limitations: local process-account binding does not prove the human
  viewing the window; malicious same-account applications, UI automation,
  locked desktop and OS races are not qualified. Native dialog does
  not claim secure desktop, proof of user presence or native send
  authority. No raw payload printed or persisted by the view. Actual
  Windows interactive consent and local enrollment remain UAT gates.
  Manifest must be included in any eventual packaged runtime.
- References: Microsoft TaskDialogIndirect, TASKDIALOGCONFIG,
  TDN_TIMER, TDM_CLICK_BUTTON and Enabling Visual Styles.
- Remaining packages: native Rust transfer custody and end-to-end
  Windows/model acceptance. No BILGE change, main merge or release.


## MEM-08j-WEB - Operator web UI replaces native dialog (2026-12-19)

- User explicitly chose web-based UI. Baseline
  d5f9cf8b1d82e34b3b03e235a23df7dca2c1eefb CI 50508655891 SUCCESS.
  Earlier native task dialog section is historical; remove the native
  dialog and manifest, replace review view and tests instead of keeping
  two UI paths. Windows account binding remains separate from UI.
- Existing ControlPlaneHttpServer is reused, not another application
  server. Optional host-only WindowsMemoryOperator.announce_review
  callback enables WebMemoryReview via the existing composition root,
  only outside observation mode with storage enabled. Existing trusted
  non-UI approve callback remains injectable for tests/host contracts;
  no native modal default. No new CLI command. Numeric loopback only,
  no remote binding, no shared bearer as user identity. GET
  /memory/review returns only pairing form; exact POST review and
  decision routes carry short bounded urlencoded forms.
- Broker holds at most one pending preview, generates 256-bit random
  one-use pairing code and independent one-use decision ticket, stores
  hashes in memory only. Host callback explicitly delivers secret-free
  local URL and code to the selected operator; must not log or persist
  the code. No token in URLs, no automatic browser-authentication
  inference. The host must actually provide this trusted handoff channel
  (not yet connected in the canonical observation application).
  Exact authenticated session is checked before claim, decision and
  return; cancel, stop, expiry (295 seconds), clock regression, replay
  and concurrent review deny. Host consent service still revalidates
  current goal, membership, payload and destination before durable
  approval. Native send custody remains independently disabled.
- Exact Host and POST Origin, bounded forms, duplicate/invalid header
  rejection, no transfer encoding, no CORS, no-store, no-referrer,
  frame denial, restricted CSP, no JavaScript, escaped exact text and
  explicit confirmation checkbox. The user must still have the pairing
  code; localhost or shared control-plane token alone does not suffice.
  Browser response accepts decision, not confirmation of real transfer.
  Loopback HTTP is not TLS/remote login. Same-account malware, browser
  extensions, POST resubmission retention, user presence and host
  handoff custody remain UAT/security constraints.
- Responsive HTML and light/dark/turkuaz colors from DevStandards
  v3.6.0 design tokens; auto local time 07:00-19:00 and system preference.
  Appearance-only SameSite Strict cookie, no auth cookie or credential
  persistence. The transient review page does not introduce global
  settings or a fabricated product version; custom transition times,
  shared app settings/version header and visual accessibility acceptance
  remain for the actual web dashboard.
- Replace five native UI tests with five web tests; 189/189 local
  focused Python tests PASS, including real loopback HTTP request,
  origin/host rejection, stale/replayed code/ticket, missing explicit
  confirmation, denial/session loss/server stop and theme contracts.
  Local headless browser attempted; installed Chromium launcher points
  to a missing binary, so render/browser smoke NOT RUN, not PASS.
  Full canonical runtime and physical Windows/model UAT NOT RUN.
- Remaining: native transfer custody, actual operator handoff and
  end-to-end web + Windows/model acceptance. No BILGE change, main
  merge, release, remote exposure or live model request.

## MEM-09a-WEB - Workspace memory read contract (2026-12-20)

- Goal: reuse the imported Nova9 React personalization panel in the
  canonical Nova10 WebUI, backed by MemoryManagement and its repository
  rather than the obsolete global PostgreSQL note contract.
- The read adapter accepts an in-process scope resolver only. Each
  successful workspace login creates an opaque identity, invalidated by
  logout, reissue, stop or expiry. A trusted host must explicitly bind that
  identity to the existing authenticated memory principal, session,
  project and record allowlist. A workspace cookie/proof alone, browser
  project ID or model output cannot create such a binding. The resolver
  must not call back into WorkspaceSession while its lock is held.
- POST /api/memories/list (empty object or after cursor) returns
  metadata only, at most 20 records; POST /api/memories/detail accepts
  only a record ID and requires independent detail authority.
  Both require same-origin cookie and proof. Scope is rechecked after
  reading and expiry is checked again before response. Revision travels
  as a decimal string to avoid JavaScript precision loss. Responses
  are no-store via the existing HTTP server. No writes, auto-disclosure,
  new model/worker grant, alternate server or dependency.
- Baseline CI 50554403420 SUCCESS (213f3e9); focused local test count
  34 PASS, including SQLite, scope spoofing, independent detail access,
  login replacement, denial, expiry during read and revocation.
  WebUI TypeScript/Vite build, 2 JS unit tests and static shell contract
  PASS. Browser interaction, real Windows identity handoff and new
  candidate platform CI remain unverified at this checkpoint.
- Security owner: Nova10 host integration; sensitive project content.
  The canonical composition leaves this optional adapter disconnected
  until the trusted host binding/authorization workflow exists. No
  implicit project mapping or storage initialization is introduced.
  Next: implement the explicit host grant and revocation flow, then
  separately authorize correct/forget and verify user-facing browser
  behavior. No main merge or release.

## MEM-09b-WEB - Explicit local host grant and durable identity (2026-12-20)

- Baseline 645ce32, Foundation CI 50556248842 SUCCESS. Goal: connect the
  read inspection adapter to existing durable Windows account enrollment
  and project membership without trusting the browser's project selection.
- RuntimeCompositionRoot now composes WorkspaceMemoryAccess only with
  opted-in WebUI and existing project memory storage. No execution mode
  or model consent condition changes. The Windows session is opened only
  for an explicit host grant, not at default application startup.
- WorkspaceMemoryGrant binds immutable principal, project, membership
  revision, list allowlist and independently granted detail subset. Only
  the in-process host can request it. Exact Windows process account/logon
  and active durable enrollment plus exact membership/principal revision
  are checked before approval, on pairing and on each read; no automatic
  enrollment, membership assignment, model/native authority or mutation.
- The host approves the exact request. A successful one-use pairing
  promotes a fresh opaque identity to the browser login. A normal pairing,
  explicit revocation or new grant invalidates previous memory permission;
  logout/expiry invalidate browser access. Stop closes the host grant.
  A concurrent revoke or newer grant invalidates pending approval.
- Canonical local development handoff: with NOVA10_WEBUI_ENABLED=1 and
  project_memory_storage_enabled configured true, optionally supply
  NOVA10_WEBUI_MEMORY_GRANT containing a JSON object with principal_id,
  project_id, membership_revision (integer), list_ids and detail_ids
  (unique ID arrays, detail subset of list, max 512). The environment
  is only a request, not a grant. The existing interactive terminal
  confirms exact scope with EVET before handing out the pairing code;
  rejected/unavailable scope falls back explicitly to ordinary WebUI.
  The default environment/config still does not grant memory access.
  No new CLI, remote endpoint, credential or live data in source.
- Regression: local Python CI module suite (209/209 PASS), real temporary principal and
  memory SQLite repositories, real loopback HTTP, synthetic Windows account
  observation; negative controls cover scope forgery, old membership
  revision, OS logon change, inactive enrollment, revoke, ordinary pairing,
  noninteractive/mismatched approval and duplicate grant fields.
  Python compilation of touched sources; complete runtime import/start,
  real Windows local enrollment, terminal/browser UAT and new candidate
  platform CI are NOT RUN locally (partial source checkout).
- Remaining: enrollment and project/record selection UX for actual users,
  then separately authorized create/correct/forget, search and model
  acceptance. Source code remains repository-neutral at service boundary;
  production release/main merge not requested.

## MEM-09c-WEB - Explicit memory write operations (2026-12-20)

- Baseline d6309d3 / Foundation CI 50557004075 SUCCESS. Existing
  web settings memory panel gains create, correct and forget controls.
  Host pairing request optionally includes create_slots (kind/key
  strings), correct_ids and forget_ids. Every permission is separately
  displayed in the existing terminal confirmation; omitted values
  remain empty, preserving read-only grants.
- Named creation only for an explicitly reserved slot. Its deterministic
  ID is included in the approved list/detail scope, including an existing
  slot of that identity; creation never overwrites it. User preference
  slots retain principal ownership. Correction retains kind/provenance,
  uses named correction for named slots, and requires exact revision.
  Forget retains existing repository tombstone/index cleanup semantics;
  it is not a physical disk secure-erase guarantee.
- POST /api/memories/{create,correct,forget} takes only exact operation
  fields and boolean confirm=true. The authenticated local user confirms
  each operation in the view. Host scope, Windows session and membership
  are checked per mutation; an exact immutable intent alone activates
  the existing management approval and storage callbacks. Local
  revocation/logout are serialized with commit; separate durable
  membership and memory DBs are not a distributed transaction. Write
  responses contain only ID/revision. No model sharing, model-originated
  approval, general write access, new DB dependency or schema migration.
- Request bound remains 16384 bytes; editing larger records requires
  shortening. No secret scanning claim; the UI warns against saving
  credentials. HTTP failure after commit may require refresh before
  retry; stale revision and create-only CAS prevent blind overwrite.
- Local regression 211/211 PASS; React build, JS tests (2/2) and static contracts PASS.
  Physical Windows account enrollment plus real browser/UAT and final
  candidate CI remain separate gates. Actual project/record selection
  UX and broader creation flow remain for the next package.

## MEM-09d-WEB - Guided local scope and web selection (2026-12-21)

- Baseline 02a9285 / Foundation CI 50645950501 SUCCESS. On the
  existing canonical WebUI startup, configured memory storage plus
  NOVA10_WEBUI_MEMORY_GRANT=interactive selects the exact enrolled
  Windows account, lists its active project memberships and presents
  owner-visible record metadata for selection. No enrollment, account
  directory, membership creation, or automatic browser approval.
- Operator chooses project by number, record subsets for list/detail/
  correct/forget and optional explicit named slots. '*' means the
  displayed eligible subset, blank means none. Final EVET confirmation
  and fresh Windows/membership verification are still required by the
  existing pairing service. Cancel/denial falls back to ordinary WebUI;
  legacy explicit JSON scope remains supported. Catalog is bounded to
  512 memberships/records; larger scopes require explicit JSON for now.
- SQLite catalog methods are behind typed repository ports; no schema
  migration or new dependency. Catalog only returns record metadata,
  filters named private preferences by owner and excludes tombstones.
  Actual browser permission remains per record and operation, not
  inferred from membership. No browser access to catalog enumeration.
- Web memory view displays authorized principal/project and record
  IDs, with exact-ID, kind and evidence filters applied server-side
  across pages. Content detail permission remains independent. This is
  metadata search; semantic search is not yet connected. Project
  switching requires a new pairing/host approval. User/account/project
  onboarding remains separate; no arbitrary browser grant or creation.
- Local Python regression 213/213 PASS, WebUI build/static contract and
  2/2 JavaScript tests PASS. Tests cover real temporary SQLite, loopback
  and synthetic Windows enrollment, private record filtering, revoked membership, exact
  metadata filter and guide input. Actual Windows enrollment and browser
  acceptance remain unverified, as does new candidate CI.

## MEM-10a-WEB - Scoped hybrid memory search (2026-12-21)

- Base 7cc7dfc / Foundation CI 50731313176 SUCCESS. New authenticated
  POST /api/memories/search accepts query (1024 UTF-8 bytes) and optional
  kind only. It returns at most 20 metadata rows, not text, excerpts,
  scores, embeddings or source. Content remains on the independent
  detail endpoint. Only currently detail-authorized and owner-visible
  confirmed records participate; list-only records are not searched.
- Existing ProjectMemoryHybrid ranks lexical and semantic candidates,
  checks current revision/digest, rejects invalid provider candidates and
  falls back to lexical search only for explicit provider unavailability.
  Local binding and membership are checked again before returning results.
- Default grant semantic_search=false; explicit JSON or guided EVET grants
  local semantic retrieval for this pairing only, with the separate final
  terminal confirmation. There is no browser-selected provider, cloud
  fallback, new schema, vector persistence or model download in this branch.
- Trusted host composition may inject a local SemanticSearch at
  RuntimeCompositionRoot.build(workspace_memory_semantic=...). The
  optional feat/bilge-integration branch owns the BILGE model-specific
  adapter and derived index. Its scripts/bilge_project_memory.py currently
  uses the earlier script-domain types; it requires an explicit type/port
  migration and model qualification before canonical startup can enable it.
  No model is loaded by the default launcher; lexical search is functional.
- WebUI shows the actual retrieval mode and allows clearing content search
  back to metadata listing. Search is limited to 20 results (no pagination).
- Local regression 215/215 PASS with temporary SQLite and loopback HTTP.
  Semantic provider tests use synthetic candidates; no actual weights,
  hardware, model quality or physical Windows account/browser UAT verified.
## MEM-10b - Optional BILGE cross-branch qualification (2026-12-21)

- Optional PR #2 commit 578b9d401fe27ad8f2241dcc3e6a743053eeb123 implements
  scripts/bilge_product_bridge.py against the actual product ports at
  ee051760bd4fd257dbaa6018c0b28ba7e68e00fd. No model-specific code copied
  to PR #4 and no branch merge. Existing trusted composition injection
  remains unchanged; default canonical launcher uses lexical search.
- The optional bridge maps record and revision types, source digest and
  identity, stale cleanup receipts, candidate types and typed errors.
  Current authorization stays with the product host. Maintenance is
  separately authorized, not implicitly triggered by WebUI queries.
- 6/6 cross-branch tests PASS, including real temporary SQLite index,
  WebUI loopback and local embedding HTTP with synthetic vectors;
  205/205 available optional-branch regression tests PASS. No production
  model or real account was used. Activation requires qualified model
  artifacts/backend, explicitly admitted trusted provider and real UAT.
- Next product milestone: Nemotron memory context composition within
  the existing host consent and goal authority path. No auto-enable,
  new entrypoint or release.

## MEM-11a - Nemotron host memory context preparation (2026-12-21)

- Base 40fcb26 / PR #4. Existing NemotronGoalPlanBridge now exposes
  prepare_memory_context to the trusted host. Accept only an unbound
  Nemotron HostMemoryScope and bounded SearchRequest; check the live
  authenticated session, membership revision and goal owner before
  resolving the approved config target or reading records. Bind exact
  model/endpoint digest, prepare scoped context, recheck the destination
  and current draft. Empty or changed context fails closed, not silent
  retry or implicit no-memory proposal.
- Context may include approved conversation-derived memory, decisions,
  preferences and verified goal completion records already admitted to
  the canonical repository. No raw workspace transcript import, automatic
  summarization, inference-derived authority or direct project history
  sharing. The workspace DB and authenticated memory domain remain separate.
- MemoryContextPolicy supports explicit optional local SemanticSearch with
  separate query authorization; existing RuntimeCompositionRoot binding
  preserves session, membership, read and disclosure checks. BILGE code
  remains in PR #2. Default lexical behavior unchanged.
- Preparation resolves target configuration without secrets or Nemotron
  transport. The exact existing review_memory consent and prepare send
  lifecycle remain distinct; both durable consent and independent native
  gate must authorize the exact binding. The target digest helper is shared
  by context preparation, provider and review. No new routes, storage schema
  or dependencies.
- Local 228/228 focused Python tests PASS, including model target change,
  empty/foreign/unverified records, denied session/membership/goal,
  optional semantic policy, approved conversation plus verified task memory,
  durable single-use consent and actual loopback transport with synthetic
  responses. Native gate in tests is a fixture, not production custody.
- BLOCKERS: The existing observation-only canonical host still has no
  independently authenticated native disclosure issuer/transport custody.
  Runtime composition does not supply a native gate; actual memory send
  remains denied by default. Physical Windows/browser UAT, actual tokenizer
  and model/backend quality, real provider activation and raw conversational
  planning are not verified. No release or merge.

## MEM-11b - Native disclosure custody contract (2026-12-21)

- Base f8b9746 / PR #4, Foundation CI 50844200858 SUCCESS.
- New nova10-runtime memory_authority::custody module under the existing
  experimental-auth feature (also compiled for unit tests). Reuses
  MemoryDisclosureSession and existing locked sha2; default build has
  no new dependency, route, launcher or model activation.
- Computes Python-compatible canonical receipt digest from validated
  ASCII IDs, ordered record revision/digests, membership revision,
  exact target and fragment digest. Verifies the actual immutable
  fragment bytes (8192 max) and the trusted adapter's canonical target
  before consuming consent. Native transport port receives exact
  fragment and bounded timeout (30 seconds)/response (65536 bytes).
- Requires independently issued native grant and trusted current-policy
  callback plus exact durable consent preflight/consume/spent/finish
  transitions. No send on failed CAS; a failed competing consume burns
  only this native opportunity, not another owner's durable receipt.
  After successful consume, failure revokes native request and attempts
  durable revoke; response is withheld on changed policy, expiry,
  rollback, malformed response, failure or late denial. No automatic retry.
  Terminal receipt remains non-reusable if late response is suppressed.
- Python consent adds a read-only spent_current check for a future trusted
  custody adapter. Python fixture verifies the shared Rust receipt digest.
  229/229 focused Python tests PASS. Nine native unit tests authored;
  native fmt/build/Clippy/test NOT RUN locally (toolchain unavailable).
  Candidate CI is required before any native acceptance claim.
- BLOCKERS: The ports are not themselves a trusted authentication source,
  cross-process IPC, persistent ledger implementation or actual TLS
  client. The observation-only CLI continues to deny live model memory.
  A trusted native issuer, actual durable ledger adapter and native-owned
  transport with fixed target, no redirects, timeout and byte limits must
  still be registered in the canonical host. Rust verifies supplied bytes
  and policy; it cannot attest a dishonest transport implementation.
  External revocation cannot recall already sent bytes. No real user
  data/model call, Windows UAT, production release or BILGE branch change.


## MEM-10 P0.07 - First local memory-only identity (2026-12-28)

- Existing default observation CLI/WebUI only. A process-only
  `NOVA10_WEBUI_MEMORY_STORAGE=1` with explicit grant request enables
  storage via the existing composition, only for physical local Windows
  console observation verified before initialization. Bundled default
  false, no YAML or native worker changes. `NOVA10_WEBUI_MEMORY_GRANT=enroll`
  reuses the existing terminal handoff; ordinary pairing/interactive
  scope cannot enroll automatically.
- New isolated identity uses a distinct `MEMORY_ONLY` principal status
  and reserved `nova10-local-memory-only` profile, not ACTIVE authority.
  Fresh random principal/project IDs, exact observed account and logon,
  explicit EVET, re-observation and project-history check (even tombstones)
  precede one BEGIN IMMEDIATE transaction inserting principal, Windows
  SID enrollment and initial membership. Existing active accounts remain
  unchanged; inactive/revoked SID or identity/project collision rejects
  before overwrite; failed transaction rolls back all three rows.
- Generic principal upsert cannot promote/reactivate this identity;
  generic account/membership setters cannot grant additional active
  membership or restore it; explicit revocation remains available.
  General identity, presence, goal authority and goal memory disclosure
  remain unavailable. Existing ACTIVE principal and historical enrollment
  behavior are preserved. No memory/model side effect, credentials,
  browser-managed enrollment, external provider, or new runtime path.
- SQLite status is TEXT; no table migration is needed for this enum
  extension. Older binaries do not support MEMORY_ONLY; never migrate
  back by converting it to ACTIVE. Keep a verified backup before any
  downgrade and do not overwrite existing Nova10 data.
- Existing scope selection, one-use pairing and per-record read/write
  consent come after enrollment, not from it. Empty project skips
  impossible old-record choices; named slot permission and final
  approval remain explicit. No auto-create memory contents.
- Actual application composition and isolated SQLite/HTTP/Chromium first
  use and restart exercised with synthetic Windows account observation.
  Real Windows token/API and target local model are NOT RUN. See
  [first-use command](../webui/README.md) and product smoke receipt.
