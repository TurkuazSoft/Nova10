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

## P0.04 — persisted, explicitly opt-in fixture chat (2026-12-28)

Baseline e70214e2db4066f8580fe95d9882778ab782041a. Workspace SQLite
schema v1 migrates in a transaction to v2; existing projects,
conversations and messages are retained. Each fixture request UUID
is linked to its exact conversation, input fingerprint and stored
assistant message. Replays of the same request return the same receipt;
conflicting requests fail closed. The user and assistant messages plus
receipt commit atomically. Archived/Work/Reason conversations are not
admitted. History comes from the repository, never the browser. Input
is limited to 4096 UTF-8 bytes; storage remains bounded to 200 messages
and 256 KiB per conversation. The fixture callback runs synchronously
inside the transaction and must not be reused for network inference.

Operator-only opt-in: `NOVA10_WEBUI_CHAT_FIXTURE=1` together with the
existing interactive local WebUI opt-in. Default model and chat routes
remain denied. The deterministic model is explicitly labelled
“FIXTURE - AI modeli değil”; no inference, tool action, model download,
external network, memory capture or authority grant. Model inventory
and job polling both require the current cookie and memory-only proof.
Only Ask/Auto are offered for fixture inference; no Work execution.

Real Linux full checkout, Rust 1.85.1 default CLI build, locked
TypeScript/Vite 54 modules, static contract and 10 unit tests PASS.
Python suite: 540 tests, 539 PASS, 1 existing skip; existing resource
warning. Focused workspace/chat/session loopback: 41/41 PASS, including
v1 migration, idempotent concurrent replay, conflicting UUID rejection,
synthetic commit failure rollbacks, deleted/archived control, forged
history, bad mode, size and missing proof denial. Actual canonical
HTTP smoke and both default and fixture Chromium smoke PASS:
two successive Turkish question/reply pairs in the real React UI,
second reply observes two prior persisted messages, both turns
retrieved after clean runtime restart, no duplicate messages.
Browser traffic restricted to loopback. Repeat:

```sh
python3 -B -m unittest tools.test_workspace_chat tools.test_workspace_data tools.test_web_workspace
python3 -B tools/verify_product_smoke.py --binary target/debug/nova10
python3 -B -m tools.verify_browser_smoke --binary target/debug/nova10 --chromium /absolute/path/to/chromium --fixture-chat
```

No actual language model, Windows, final CI or production acceptance.
Next: explicit trusted local provider, asynchronous durable reservation
and completion outside the session/SQLite write locks, interrupted job
handling, and real inference acceptance (no automatic provider download
or external fallback).

## P0.05 — explicit local Ollama transport and durable asynchronous jobs

Baseline dc3b3e71798a411081b14ccfb8a01275541a67f2. SQLite v3 migration
preserves v1/v2 data, fixture receipts and history. A separately
configured trusted local Ollama model uses the existing session proof
and single canonical CLI, not a second server. The host exposes only
the selected model name, not an unverified installed-model claim.
Before inference it checks the installed tag/digest and rejects remote
model metadata and cloud tags. Fixed 127.0.0.1:11434, direct HTTP
without redirects/proxies, no pull, no fallback, no tool calls.
Only Ask/Auto text chat is enabled; Work and Reason sending remain
disabled. The operator must use a trusted local-only Ollama service
with cloud disabled; Nova10 cannot attest a separate process's network
configuration. No external model/model data were downloaded or sent.

The durable reservation identifies conversation, request fingerprint
and job state; only one inference is active. The HTTP request returns
202 and releases the session and database write locks before inference.
The worker sends at most the most recent seven stored complete turns
plus the new user input (32 KiB total, 4 KiB user message, 16 KiB
answer, 512 predicted tokens, bounded HTTP body and socket deadline).
Old fixture history is rejected rather than presented as actual AI
context. Successful user/assistant messages and receipt commit together;
interrupted/failed questions aren't silently shown as saved. Identical
request replay never starts new inference; conflicting IDs and busy
requests fail. On runtime stop/restart, pending jobs become interrupted
and late results cannot resurrect them. No automatic job retry.

Actual Linux default Rust CLI build (1.85.1), locked Vite/TypeScript
54-module build, 10 frontend unit tests, static contract PASS. Python
full suite 547 tests (546 PASS, 1 existing skip, existing ResourceWarning).
Focused 48/48 workspace/chat/session tests; seven new real HTTP/SQLite
tests cover model tag checks including remote metadata, unauthorized
polls, async nonblocking history/read access, request replay/conflict,
one worker, v2 migration, restart and shutdown, wrong-model/tool calls,
redirect and socket deadline. Final stop guard also rerun in focused tests.
Actual canonical CLI + real Chromium with a deliberately synthetic
Ollama-compatible server at isolated loopback port 11434: two UI turns,
authoritative persisted history, exactly two provider POSTs and no
replay on restart PASS. Existing fixture browser and HTTP product
smokes PASS. A first TypeScript build exposed an unreachable Work
branch; removed it and rebuilt. A first browser run had an incomplete
browser archive extraction; re-extracting the verified archive fixed it.
No actual LLM inference, real Ollama daemon, Windows or full CI tested.

Repeat after building the CLI/UI as above:
```sh
python3 -B -m unittest tools.test_workspace_local_chat tools.test_workspace_chat tools.test_workspace_data tools.test_web_workspace
python3 -B -m tools.verify_local_chat_smoke --binary target/debug/nova10 --chromium /absolute/path/to/chromium
```

The latter uses isolated state and an exclusive disposable synthetic
server; ports 11434 and 8766 must be unused. It is not an inference
benchmark. Actual model acceptance requires an operator-selected installed
model in a trusted local-only Ollama instance. No main merge or release.

## P0.06 — reachable, individually authorized project memory

Baseline c058bcb31c3cd31555019cbcd147a1e3570969e2. Existing memory
management was implemented but unreachable by the real non-admin
workspace: the settings menu required a permission that the local
pairing deliberately does not grant. The existing memory reader now
provides only a live navigation hint, `memory.view`, from the same
opaque session binding, local Windows observation and project
membership checks. A normal pairing does not receive it. No settings,
admin, general write, model, tool or principal provisioning permission
is added. The dedicated sidebar Hafıza page uses the existing
MemoryManager, APIs, repository and per-record grants; not a parallel
memory system. Each read/mutation still checks its original scope.
Denied requests refresh the existing session proof; if the host grant
has been revoked, the page is unmounted and the navigation item removed.
The current 30-second auth refresh also rechecks the grant.
No memory is implicitly added to model context. Hidden chat-derived
note flow remains ungranted; it is not a route to obtain write access.

Linux full checkout: default Rust CLI build, locked TypeScript/Vite
54 modules, 10 frontend unit tests and static contract PASS.
Focused 37/37 workspace/session tests, including new auth status
checks for ordinary pairing, authorized scope, no proof, revoke
and membership change. Full Python suite 548 tests, 547 PASS, 1
existing skip; existing resource warning.

Actual Chromium and real HTTP/SQLite repositories, using only a
synthetic Windows OS identity and synthetic host approval: normal
pairing hides memory/admin; explicit grant opens the real Hafıza
panel; metadata appears without content; independently denied detail
cannot disclose content; allowed detail, corrected revision, named
slot creation, search, cancelled forget, confirmed forget and live
revocation PASS. No mock browser route, no actual user's data.
Actual canonical CLI product smoke, fixture browser smoke and
synthetic Ollama HTTP browser smoke also PASS, with no newly granted
native capabilities. Reproduce:

```sh
python3 -B -m unittest tools.test_web_workspace tools.test_workspace_data
python3 -B -m tools.verify_memory_browser_smoke --chromium /absolute/path/to/chromium
```

Corrected visible Nova9 brand to Nova10 and stale PostgreSQL wording.
Actual Windows enrollment and project provisioning are still not
implemented in a user-facing canonical startup path. The existing
guided terminal grant requires pre-existing enrolled principal,
membership and enabled memory storage; defaults stay disabled.
Next: implement explicitly confirmed local account/project onboarding
with existing identity repository and membership custody, without
creating admin/native/model authority or auto-enrolling. Then actual
Windows/model acceptance and packaged test candidate.


## P0.07: confirmed local first-use memory (2026-12-28)

Baseline `5332ec2bc5a98148314fe089b42113e569b89a29`, isolated actual
checkout with P0.07 working-tree diff. Product goal remains the default
canonical Nova10 CLI and local WebUI. New dedicated MEMORY_ONLY status
and reserved authority profile; actual Windows-console observation
plus terminal confirmation creates only fresh principal/account/project
membership in one transaction. No overwrite, no existing account
reactivation, no new project if already enrolled, no presence or native
authority; existing scoped memory pairing stays separately confirmed.
Process-only storage opt-in does not edit bundled default false.

- P0.07 working-tree full Python discovery: 575 tests, 574 PASS / 1
  existing SKIP, 41.503s. 13 new enrollment regressions (transaction
  rollback, duplicate SID, revocation, separate approval, legacy
  compatibility, no general privilege); 6 new receipt/preflight checks.
  New test registry: 81 suite groups validated against pinned central
  PR #43 schema (not individual assertion count).
- Fresh default locked Rust 1.85.1 CLI build and locked Node 24.24.0
  TypeScript/Vite (54 modules), static contract, 10/10 WebUI unit tests.
- Real default CLI denies explicit Windows-only memory storage request
  on Linux before memory storage; normal loopback auth/CRUD/restart
  persistence and fixture browser regression PASS. Actual canonical
  browser with synthetic Ollama server PASS (not model inference).
- Initial actual Chromium memory gate and actual full composition
  first-use browser gate both PASS with synthetic Windows observation.
  Separate combined receipt run
  `20261228T124745Z-c31d79e556214d198d2172f685e70b65` reported a
  TimeoutError in the existing memory gate; enrollment gate NOT_RUN
  in that run. A focused legacy gate rerun, without changing product
  assertions or browser/digest, PASS. Timeout root cause UNKNOWN;
  do not claim that failed run was a PASS. Added stable substage/trace
  location evidence to the existing receipt harness before final clean
  candidate attempt. No repeated expensive blind retry.
- Actual test evidence from this dirty run is not final commit proof.
  Clean source and pinned executable checks are required for the
  subsequent memory-browser receipt. Native Windows API, actual local
  model, full security/CI and delivery package remain NOT RUN.
  See [test policy](test-policy.md) and [first-use](../webui/README.md).


### P0.07 receipt-driven harness correction

Clean candidate `ba26dc9c489d28ed498e32d71bbfee568d0e9e52`:
all 21 changed remote blobs match, fresh locked default CLI/WebUI build,
575 Python tests (574 PASS, 1 existing SKIP), canonical Linux enrollment
denial/HTTP/fixture browser/synthetic Ollama checks PASS. Browser receipt
`20261228T125241Z-bc997869742f4a9b867abe53adc12f32` is **FAIL** for
`nova10.smoke.memory`, step `legacy.revoke`, line 216 (TimeoutError);
enrollment gate NOT_RUN. Preflight PASS, clean source and browser pin
verified. This is the second same gate failure, so expensive/full
rerun stopped pending the new evidence.

Focused diagnosis: the preceding forget sets page=null immediately and
the former assertion that the deleted row disappeared may pass while
the search is still in flight. Revoking then can correctly cause the
pending search to close the memory panel before the harness clicks
refresh. The new harness waits for the actual empty search result and
enabled refresh before revocation, then requires an actual 403 memory
read response and the prior panel/menu disappearance assertions. No
production code, auth scope, timeout or acceptance assertion weakened.
Focused corrected legacy browser gate PASS, with actual 403 observed.
This is a harness race correction and targeted new evidence; a fresh
clean candidate must still rerun both memory gates and other final
required tests. Previous failed receipts are retained, not overwritten.

## P0.08: automatic and manual appearance (2026-12-28)

Baseline `6ac08722b03b76661729a420d7f6dee51f27e504`; immutable
DevStandards PR #41 `2afad1d1d34ce7cd88443aeee9f608d53dad33c0`
BURAK-THEME-001 contract and fixture blob
`b9cef26f6f7a5308ea1f2c0d069e818443565e45` (retrieved bytes SHA-256
`88adb86c36dd527ea0dbe6a928e68ce230f1f84cc8c795efec2b29df470ea426`).
Current product selection auto/time defaults 07:00–19:00; optional
system method with visible time fallback, editable minute-level
overnight schedule, independent manual choices, and preference-only
cookie migration/reset. Effective palette never overwrites selection.
Three pinned color palettes unchanged. Ordinary account menu reuses
the existing local appearance panel even without settings.personal;
no general settings, admin, model, native or memory authority added.
Native dialog handles keyboard/focus return and mobile bounds.

Initial P0.08 dirty working-tree checks:
- 41/41 Node unit tests (31 added test cases), static contract and
  actual TypeScript/Vite build (55 modules) PASS; externally verified
  immutable DevStandards fixture 18 valid + 7 invalid cases PASS
  without copying central private source files.
- Registry 83 suite IDs, pinned test schema PASS.
- Actual Chromium, canonical CLI, loopback, SQLite and synthetic chat
  fixture: automatic default and 07:00 timer boundary; unchanged draft,
  focus/selection; ordinary appearance with disabled general Settings
  and no Admin; all three rendered palettes/option text contrast and
  keyboard; system query events and synthetic unavailable fallback;
  custom overnight, invalid equal times, reset and persisted schedule
  surviving reload; Escape returns account focus, mobile viewport
  bounds; actual DST/resume/timezone emulated in Chromium. Legacy
  manual cookie migration PASS. Existing project/chat/restart/reload
  denial/logout regression PASS. This is Linux Chromium and browser
  clock/OS fixture, not physical Windows.
- A first shell preflight command was syntactically invalid before
  product test start; corrected the grouping and ran the actual
  acceptance. No product failure concealed. The full clean candidate
  and final accessibility media smoke are separate evidence.

Remaining durable delivery candidate: actual Windows build/package and
installation/rollback, native security/platform matrix, real selected
local model evaluation and final CI. No production or merge authorization.

### P0.09 Windows portable QA candidate

Preflight baseline: `29c2d6698314449a682a6a95a5c2be5e33146e94`.
The test-only Windows x64 workflow checks out the exact same-repository
development revision and uses pinned official runtime/build input
hashes. Existing Foundation CI and security gates are unchanged.
Focused packaging and registry tests (17/17) and the 85-suite pinned
registry schema passed locally. Actual locked Windows vendor archives
were verified and safely extracted on Linux; PE x64 dependency
inspection covered 34 executables/libraries/extensions. These checks
are not Windows execution evidence.
The Windows runner must generate a fresh package, extract and verify
its manifest, execute the embedded runtime and canonical CLI, and
publish the candidate-specific receipt. Physical Windows interactive
WebUI/memory and real local model acceptance remain separate gates.
See [Windows portable QA](windows-portable-qa.md).

### P0.10 portable no-argument startup

Owner reported the P0.09 Windows EXE closed when double-clicked.
Root cause: the canonical CLI with no arguments printed help and exited.
The default packaged Windows EXE now enters the existing observation
WebUI lifecycle, using bundled absolute sibling paths and persistent
QA-only application state. Pairing is unchanged; browser launch is
restricted to its local root URL. Startup errors remain visible.
Explicit CLI commands and experimental authority behavior are unchanged.
New tests cover state isolation, inherited grant denial, browser URL
allowlist and failure fallback, plus extracted no-argument Windows
ConPTY/HTTP acceptance in the existing package job. Physical desktop
activation and real local model remain separately qualified.

Local preflight at parent a5356e5: 589 Python tests discovered, 588 PASS,
one existing SKIP; 22 focused tests and 87 registry groups/schema PASS.
Locked Rust 1.85.1 CLI 3 tests, rustfmt and Clippy PASS; Windows MSVC x64
target cross-check and Clippy PASS (no native execution on Linux).
Native packaged no-argument acceptance is required in the new CI run.

First native test a5356e5 -> e6526d2, CI run 52353274362: the
Windows package, extracted CPython, check-config and run-once smoke
passed; new ConPTY pairing gate failed QA_DESKTOP_PAIRING_NOT_READY
with no observed console diagnostic codes. Failed receipt artifact
18074352742 SHA-256
3fa7f152128e045d5189e7d4388d6a18a0d5b9b380490d0839077a604e858f48.
No failed ZIP delivered. The ConPTY harness closed client pipe ends
before CreateProcess, contrary to Microsoft's documented sequence:
https://learn.microsoft.com/en-us/windows/console/creating-a-pseudoconsole-session
Retain those handles until CreateProcess, add inexpensive native cmd
console-output preflight before package work and record bounded
output/exit/listener facts on a failure. No product or pairing guard weakened.

Second native run 52354011101, commit 995c070: independent ConPTY
transport probe passed, but actual no-arg process exited code 1 before
QA state or listener existed, with zero captured bytes. No ZIP delivered.
The same failing ConPTY app gate is not rerun blindly. Instead retain its
transport probe and qualify the actual Explorer-like new Windows console
with CREATE_NEW_CONSOLE, a private AttachConsole screen-buffer reader and
preflight on cmd.exe before building. Test the exact same unmodified
packaged EXE, with identical negative, pairing, state, model and shutdown
assertions. This tests ordinary native console startup rather than a
pseudoterminal. No physical desktop activation is claimed.

Second failed receipt artifact 18074177578 SHA-256 2dd00879134766b5372e3e0841b4c09b71d01992507312111bb28c59ef607ca2. Native console references: https://learn.microsoft.com/en-us/windows/console/creation-of-a-console and https://learn.microsoft.com/en-us/windows/console/readconsoleoutputcharacter.

## P0.11a - ordinary personal settings and scaled bounds (28 December)

Parent 19106bdec62630b6ec1ecd1503a276bff07d501c: user confirmed native EXE
launch but missing old settings. Correct Nova10 repo and draft branch verified.
Existing React SettingsCenter was present in compiled package, but the server
granted only chat.use/projects.view and GET/PATCH settings returned 404.
Reproduced with actual local HTTP/temporary SQLite before modification.
Permanent regression nova10.integration.personal-settings against parent:
one new test ran, failed as expected with absent settings.personal.
The candidate implements one transactional v4 settings row on the existing
WorkspaceRepository, explicit single-field validation, existing CSRF/session,
no admin/identity/model/native authority. New selected-default-model value
remains denied until verified local model inventory/activation is implemented.
Account/password/recovery and memory UI truthfully indicate unavailable access.
No private source copy, new branch, real data, dependency or workflow change.

Candidate-local evidence (Linux x86_64, Python 3.12.16, PyYAML 6.0.3,
psutil 7.2.2, Node 24.24.0, Rust 1.85.1, actual Chromium 151.0.7922.34
official archive SHA256 3cfc2bd00d1bafcf8a68dc74c9c92bb7150ddc8d26ade948a776316e1cec4f14):
52 focused real HTTP/repository/legacy regression tests passed;
592 discovered Python tests, 591 passed, 1 preexisting skip. Locked npm
install, typecheck, static contract, 41 Node tests, 55-module build; pinned
BURAK-TEST-002 schema 89 IDs validated. Rust default CLI actually built.
Actual Chromium normal workspace and restart passed; first fixture/theme
gate initial failures on asynchronous checkbox check (click then await
confirmed persisted state) and nonexistent expected nav label (Sohbetler,
not Sohbet). Focused actual browser settings persisted; corrected test uses
real route/label. A further distinct actual product failure on mobile bounds
at 125% zoom reproduced in focused runtime: viewport 390x740, dialog width
390 height 905 y=-82.5. Root zoom multiplied viewport-unit dimensions;
viewport dimensions in CSS now compensate for current zoom. Full actual
Chromium fixture/theme suite passed including mobile bounds, keyboard,
palette, settings persistence, reload denial, restart and logout. The model
response in the fixture is explicitly not AI. No same-failure blind retries.
Native Windows packaged test extends actual authenticated console HTTP with
settings defaults, write/readback, cookie-only denial and role escalation
denial; actual native CI remains pending. Physical browser and real local
Ollama inference distinct open gates.

## P0.11b — Paired-session local model selection

The normal launch now exposes an explicit, bounded local Ollama list and
activation in Settings / General. It performs **no** tag query or inference on
startup. GET /api/models still returns 404 until a model is active; the
chat route is implemented but refuses an unactivated session with 403,
including a forged activation without a prior inventory. Existing explicit
trusted process-configured model and test fixture retain their own contracts.
Inventory and activation are separate actions, tied to the current opaque
pairing binding; a new pairing or process restart cannot inherit selection.
Tag and digest are revalidated before sending a chat; no remote models,
pulls, credentials, tools or native grants. Model changes are denied while a
job is running. A thinking-only reply is not saved or presented as an answer.

The selection smoke adds an explicit --selection variant to the existing
canonical browser test; a synthetic Ollama HTTP service binds exclusively
to loopback and records exact requests. The default configured-model test
remains required. Actual installed LLM, physical Windows browser and native
package verification are separate; synthetic responses are not AI inference.

## P0.11c — Actual owner model inventory report

Nova9's approved historical Docker UI used the existing published
loopback Ollama service (127.0.0.1:11434). Nova10 used the same address but
the prior model identifier filter accepted only single-component tagged
names. Ollama's documented bare-name response and installed Hugging Face
GGUF naming are valid:
https://docs.ollama.com/api/tags
https://huggingface.co/docs/hub/ollama
The actual owner's inventory output is still needed to distinguish an
offline Docker container, an empty wrong-instance inventory and the
confirmed name-filter bug. No container, model store or user state is
modified. New test checks the historical failure, explicit selection and
long (over 128 characters) installed GGUF tag through real synthetic
loopback HTTP/Chromium. Canonical alias collision checks, contradictory
model metadata denial, digest and local-only/cloud guards remain in force.
Run the existing browser gate with --selection --qualified-models.

## P0.12 — Portable local Ollama host

The ordinary packaged Windows profile has an explicit portable engine
preparation capability. Selecting "Kurulu modelleri listele" first prepares
the engine if missing (no startup transfer, no model weight download).
The source is the immutable official 0.40.26 Windows AMD64 ZIP,
1812044673 bytes, SHA-256
29af00634c3e9122d0c48bc4973b96b5a1fd62ce359b0a25043c36c522bfc891
(official release API and publisher checksum file). Independently downloaded
and hash-verified vendor archive contains 75 files (plus directory entries),
2451386241 expanded bytes. Canonical sorted filename-to-SHA256 JSON digest
cbeded1d3f272f3052acc2342cac107631665ec7c4f0f06a5d6cd25ff79c22c2
is pinned for every installation and subsequent reuse. Real official
archive extraction and hash-verified reuse were run on Linux files;
this is not a Windows process acceptance claim.

The package installer uses bounded HTTPS download, no arbitrary URL/proxy,
known redirect hosts, disk preflight, OS install lock, safe path/ZIP limits,
staged atomic publish, per-file verified reuse, and no overwrite of unknown
or altered installations. The app-root engine and model/home/temp directories
are separate. A trusted fixed process is created suspended and assigned to
a Windows kill-on-close Job Object before resume. Exact owned listener
identity and version are checked before any model request; unrelated
listeners are not stopped, used or replaced. Cloud is disabled, no
model pulls, and no general/native worker execution permission.

Actual native Windows acceptance extends the existing portable test
package runner: isolated extra extracted copy, no arguments and paired
explicit preparation, first-time official download plus startup, version,
empty model store and owned stop, then a new isolated QA profile reuses
the same verified engine without downloading. The published test ZIP is
not inflated or mutated. Real installed models and GPU inference are
separate.

## P0.13 — Actual local model acquisition

The owner confirmed the P0.12 portable engine was ready but its deliberately
empty model store had no weights. The previously imported ModelDownloads
view is now connected to the ordinary paired portable-only operator's
Model Katalogu (no admin grant). A static, seven-model official Ollama
catalog is resolved from exact registry.ollama.ai manifests checked
2026-12-28, including approximate bytes and full manifest SHA256;
see services/local_model_catalog.py. Refresh/catalog/inspection never
pulls models. Only a selected ID with explicit confirmation may use the
owned local Ollama /api/pull stream, bounded line/byte/deadline and one
acquisition at a time. Progress reflects bounded provider layer counts.
New chat/activation is blocked while acquisition is running. Completion
requires the expected installed tag/digest; no overwrite of an existing
tag, cloud, URL, automatic pull or activation. A canceled pull is not
reported successful; existing/partial model bytes are preserved.
Official API: https://docs.ollama.com/api/pull and exact pinned
https://github.com/ollama/ollama/blob/v0.40.26/api/types.go progress response
(zero fields may be omitted).

Existing local-store import is explicit: user identifies a local
Ollama models folder and requests inspection; only manifests and relevant
blob metadata are examined. Source and destination must be distinct
regular local stores; no UNC/network drive, redirected path, remote model
layer, unlisted filesystem content, path traversal or overwrite. Paired
session binding and opaque inspection ID scope subsequent copy confirmation
to an inspected candidate. Revalidate manifest/size, verify SHA-256 of
all copied or reused blobs, publish the new manifest last, preserve
source/other models, and verify the resulting installed tag/digest.
Canceled import never publishes an incomplete manifest. The user can
import old models without registry download.

Native QA preserves the P0.12 empty-store and verified re-use gates, then
separately pulls the small official SmolLM2 135M test model, checks manifest
digest and explicit activation, obtains a real nonempty answer to an
isolated harmless prompt and verifies two persisted messages. A disposable
QA-only source model store is used for a fresh explicit local copy/import
and another real local turn; the original source remains intact. No real
user data/weights, GPU, physical browser or production deployment.

P0.13 native import root-cause evidence: Windows runs 52382952311 and
52384008336 reached real pull, exact digest, inference and persistence,
but rejected the legacy named manifest. The second run's independent
scan observed one legacy manifest, seven blobs and
MODEL_IMPORT_MANIFEST_INVALID. Ollama v0.40.26 writes canonical manifests
to manifests-v2/ollama.com and duplicates the exact manifest as a blob;
its legacy downgrade anchor adds a manifest descriptor that is not a
model layer. See pinned upstream
https://github.com/ollama/ollama/blob/v0.40.26/manifest/paths.go and
https://github.com/ollama/ollama/blob/v0.40.26/manifest/manifest.go
(WriteLegacyAnchor, linkManifest, resolveManifestPath). Prefer the
verified regular v2 manifest, never fall back to a stale legacy anchor,
and copy the content-addressed manifest blob along with every referenced
blob before publication. Legacy-only local files remain supported;
redirected entries, manifest lists and unsupported layer kinds remain
rejected rather than weakening existing guards. Synthetic dual-layout,
invalid-v2 and v2-only regressions supplement the original gates. Real
native acceptance must be rerun on the corrected exact candidate.

## P0.14 — Optional Bilge catalogue and tracking

29 Dec 2026. Verified official source metadata (Hugging Face API): both
[BILGEM-AI/Bilge-9B-base](https://huggingface.co/BILGEM-AI/Bilge-9B-base)
(revision e7579703dd60b6ad3b97630560cc4840f7ba755b) and
[BILGEM-AI/Bilge-gemma3-27b-translate](https://huggingface.co/BILGEM-AI/Bilge-gemma3-27b-translate)
(revision eeb5e232921a1a6c7e56f97a6e4d142fac020bd3) have gated=auto
and Transformers/Safetensors weights. Their public cards appear as tracked
official entries, non-downloadable through Ollama. Base is completion,
not chat; 27B Translate is a dedicated Turkish/English translation model.
No sign-in, license acceptance or credentials are delegated to Nova10.
These are not inferred to be directly runnable.

The independent community
[Kıvılcım Bilge 9B Instruct TR GGUF](https://huggingface.co/merterbak/Kivilcim-Bilge-9B-Instruct-TR-GGUF)
is not an official TÜBİTAK release. Revision
21a69a59855d967dc92580abfdb4516a1f202cc3, public ungated HF registry
GET https://hf.co/v2/merterbak/Kivilcim-Bilge-9B-Instruct-TR-GGUF/manifests/Q4_K_M
returned OCI-schema manifest HTTP 200, SHA-256
06600bbc0db1eefb0211085617b72e3b66080feb55720ce375cc575820bea29c,
config + five layers 5,531,069,624 bytes. The exact selected HF tag is
allowed only after the operator explicitly acknowledges the Bilge license
and confirms download. Keep bounded owned loopback pull, paid/remote
cloud denial, exact post-pull digest, no automatic download/activation.
Seven original downloadable entries remain unchanged; the two gated
official rows are not accepted by the pull endpoint. Model card states
GGUF/Ollama compatibility; actual Kıvılcım Windows/GPU inference remains
NOT_RUN until a separately authorized appropriate real-model test.
No multi-gigabyte BILGE weights in default CI, source or ZIP. The ordinary
small real-model Windows acceptance gate remains mandatory.

Built with Bilge — https://bilge.gov.tr/license/ . Display this notice
and link in the model catalogue; separate official and community names.
Monitor official model availability, instruct/chat releases, changed
license/gating and exact supported artifact identity; notify only
meaningful changes. No automatic upgrading, redistribution or default
routing. The optional Bilge integration branch remains independent.

## P0.15 — Focused personal settings workspace

Owner feedback (29 Dec): existing settings repeated the application sidebar,
page and section heading and mixed appearance with model operations. The
ordinary paired settings page now uses one dedicated settings navigation
and a clear return-to-chat action that preserves the current draft and
workspace. No permission changes; admin/SMTP and memory gates still apply.
General contains compact local-model status/actions; Appearance remains
the existing component inside Arayüz. The catalogue keeps all ten entries,
with search and all/downloadable/installed/Bilge filters, compact responsive
rows, a collapsed explicit import form, and the original per-download
confirmation/attribution controls. No automatic model operations.
Existing BURAK theme tokens, palettes and automatic behavior remain unchanged.

Actual browser validation: compare desktop 1440x900 and narrow 390x844
settings; assert single heading, hidden unrelated sidebar, no page horizontal
overflow, keyboard accessible controls, all palettes, filter counts, genuine
paired synthetic HTTP pull/import/activation, and back-to-chat draft
persistence. Existing theme, personal preferences, portable engine,
membership/permission, and native Windows gates remain in force. Update
selectors only where visual markup/explicit back and collapsed import
interaction changed; no acceptance assertion removed. Actual physical
Windows browser and large Bilge inference remain separate from the
native QA package test.

## P0.16 — Standard download confirmation for public Bilge derivative

Owner feedback: the standalone license acknowledgement introduced in P0.14
was unnecessary for the ungated Kıvılcım model. Remove that extra checkbox
and POST field. The normal explicit download confirmation remains mandatory,
and exact registry hash, fixed catalog, owned loopback and no auto-activation
remain unchanged. Keep the original source and Built with Bilge license link;
do not claim acceptance of terms on the operator's behalf. The two official
gated models still link to their upstream sources and cannot be pulled by
Nova10. Native QA tests source access denial and strict normal confirmation
without downloading the large model; real Kıvılcım inference remains NOT_RUN.

## P0.17 — Native Windows tray and automatic local handoff

The owner requested no visible one-use code entry and no persistent DOS
window. Default packaged Windows nova10.exe now selects the existing
observation lifecycle with a Win32 notification icon (Open/Exit). The
manual console flow stays available explicitly via --console; existing
CLI run and noninteractive denial remain. The dedicated console is hidden
only if its attached process list contains exactly the Rust launcher and
Python runtime; a shared shell is not changed. No execution, memory,
admin, model activation or remote access capability is added.

Open issues the existing one-use pairing proof and uses the fixed local
browser handoff fragment; React redacts it before the POST to the
unchanged login route, retains CSRF in memory, never logs or stores the
secret, and handles opening an already existing local tab. Reload or
expiry returns to tray-open guidance; explicit diagnostic console mode
still permits manual entry. Replay, bare URL and external origin do not
authenticate. Initial browser acceptance identified same-document hash
navigation (existing tab); a hashchange handler now drives the same
single bounded exchange. Native QA distinguishes actual tray/console
visibility and graceful exit from physical browser acceptance; developer
Chromium exercises both manual and tray handoff modes.

Native P0.17 first exact run 52391219850: native Windows portable QA
passed the actual shell tray registration, owned console hidden, default
launch without visible code, local handoff scope, Exit and port/window
cleanup, and existing real small model pull/import. The independent
Linux and Windows foundation jobs rejected formatting only in the Rust
portable mode selector at main.rs:264. Applied their exact rustfmt diff;
the subsequent exact commit must pass all four jobs, with no prior
artifact promoted.


## P0.18 portable directory consolidation

Keep the canonical executable and integrity manifest at the package root,
application internals and built WebUI inside `app/`, and embedded Python,
its wheels, and the pinned Ollama engine/model store under `runtime/`.
The native QA gate verifies the extracted two-directory layout and isolated
embedded Python imports using only package-local paths before running the
actual CLI, tray, engine preparation, reuse, model download, and import.
Existing legacy Ollama data is preserved; preparation refuses to download
a duplicate while a legacy directory exists without its verified relocated
engine. No external settings or system-language runtime installation.

## P0.19 interface menu audit

Observed with Chromium, the ordinary authenticated loopback Workspace and
isolated SQLite, on P0.18: project Reason/Work submit appeared enabled,
but the backend supports only Auto/Ask; submission silently cleared the
project prompt. Home Work was also enabled even when the provider could
not send. An existing authenticated tab did not open a pasted local project
fragment (initial load only). These are distinct from intentionally gated
features, not evidence of a broken model.

Fixes: a single mode/UTF-8 input contract for both composers (4096-byte
server limit, no unsupported submission), preserve draft on mode changes
and rejected project handoff, direct model center from empty inventory,
catalog navigation to engine settings and activation, local project link
hashchange, clipboard fallback, visible errors for history/delete actions,
menu Escape/outside dismissal, and busy-state protection for continue
and empty project chat. Existing Reason/Work records stay readable; no
execution, model privileges, admin or memory permission is granted.

Inventory:
- Active ordinary workspace: create/open/rename/pin/archive/restore/search/
  export/delete conversations, move to project, manual chat summary;
  project create/rename/settings/pin/list/delete (conversations preserved),
  local project link, sidebars and appearance, profile/display name, UI
  scale, bubbles, data/status pages; Auto/Ask.
- Portable model: engine preparation/list/status, model review, explicit
  download/cancel/import, activation. Official gated weights remain
  tracked only. Native engine and tiny model acceptance are distinct
  from synthetic fixture browser checks.
- Not implemented or deliberately restricted: Reason and Work execution,
  Tasks/Files/Skills, project file/resource upload and global restore,
  ordinary password/recovery/SMTP/admin, memory without separate grant.
  Data/about pages are informational. Local sharing is not remote sharing.
  No claim that these planned integrations are working.

Regression: `python -B -m tools.verify_menu_browser_smoke --binary <built
default Linux CLI> --chromium <verified Chromium>`. Real UI+API+SQLite;
AI response deterministic fixture, no live data or model download.
Initial harness miss: a nested relative locator repeated the history scope;
second miss: duplicate visible Projeler headings required level=2. Both
harness-only, narrowed selectors rather than weakening product assertions.

The first full suite also detected the newly added Node runner was not
registered (REGISTRY_RUNNER_COVERAGE_MISSING); registered a new permanent
ID without changing the existing coverage gate.
