<!--
Dosya Yolu: REPO_ROOT/docs/remaining-features-roadmap.md
Amac: P0.19 sonrasi eksik urun islevlerini sirali ve kanitli tamamlamak
Modul - Markdown | Version: 0.1.0
Aciklama: Kullanici onayli gelistirme plani; tamamlanmis is veya release kaniti degildir
Bagimli Oldugu Katman: WebUI | Controller | Service | Repository | Runtime | Test
-->
# Nova10 — eksik işlevleri tamamlama planı

Owner decision: 29 Aralık 2026, 08:03 Türkiye. P0.19 audit identified working and unavailable menus. Finish the missing product capabilities in the sequence below, not by exposing dead controls. Existing draft PR #4, `feat/nova9-revision`; baseline `903432b799b25166d9a297e73e46b1b802f0ff23`, [CI 52452288716](https://github.com/TurkuazSoft/Nova10/actions/runs/52452288716). Keep Nova9 read-only; canonical entrypoint `nova10.exe`; maintain current portable layout, themes, saved data, model catalog, and tray. No main merge or release.

| Sıra | Paket | Hedef ve tamamlanma kapısı | Durum |
|---|---|---|---|
| 1 | P0.20 Reason | Verify supported local Ollama model capabilities and the pinned API. Implement explicit Reason selection, persisted final response and UI mode/unsupported/error states; no fake reasoning, no auto activation/download, no tool authority. Genuine qualified local model smoke plus unsupported-model rejection; existing Auto/Ask unchanged. | COMPLETE — exact 7d7f133, CI 4/4 |
| 2 | P0.21 Work plan | Generate a bounded, persisted actionable plan using the existing planner/Goal contracts. Show intent, steps, prerequisites and proposed capabilities; editing/approval separate. Plan only, never automatically execute; restore after restart; proper failure/cancel and actual UI fixture/qualified model test. | COMPLETE — exact 64e05c3, CI 4/4 |
| 3 | P0.22 Tasks | Connect read-only Goal/Action Ledger/scheduler status to a paired authorized WebUI through the existing services; list, detail, progress, history, errors and durable draft creation with validation. Mutations only within explicitly established owner scope; no fabricated activity. Test status/restart/idempotence and negative authorization. | COMPLETE — exact 0634671, CI 4/4 |
| 4 | P0.23 Files & project resources | Existing artifact/file services or bounded local workspace repository, project-specific attachment/import, inventory, preview/download/remove of authorized copies. User chooses source; no implicit disk scan, traversal, symlinks, overwrite, executables, or model ingestion without intent. Tests for path containment, quotas, stable metadata and refusal. | COMPLETE — exact d1a2b2b, CI 4/4 |
| 5 | P0.24 Backup/restore and data | Real portable local workspace export, manifest/hash and version validation, dry-run restore into isolated state, transactional commit/rollback and restart checks. Never overwrite or delete original chats, model store, memory, credentials or files silently. No migration of real Nova9 data. | COMPLETE — exact d75fa5e, CI 4/4 |
| 6 | P0.25 Skills | Read-only approved catalog and per-capability status using existing plugin/worker registry; explicit owner-controlled enable/disable scope, fixed reviewed allowlist, provenance, tests for revocation and unauthorized paths. No arbitrary plugin download, shell, tool permission, or secret access. | COMPLETE — catalog/scope exact 2202d86, CI 4/4; runtime activation gated |
| 7 | P0.26 Controlled Work/Task execution | Integrate approved plans with existing Rust authority, worker lifecycle, Goal/Action Ledger and AURA adapter. Qualify an isolated, narrow non-destructive capability first; explicit action preview/authorization, exact parameters, cancellation, timeout, durable reconciliation, negative permission tests. No unsandboxed shell/ambient OS or network access; default deny stays intact. Any real host/external effect or broader capability needs its distinct authorization and qualification. | PARTIAL / GATED — exact c09c35a, CI 4/4; real AURA and native admission unqualified |
| 8 | P0.27 Memory and account | Offer clear local user-controlled enrollment/revocation using existing memory grant mechanisms; per-project isolation, edit/forget, persistence, no implicit cross-project/model access. Keep automatic tray login; password/recovery/SMTP/admin remain optional and are linked only if identity and explicit privileges are actually needed and qualified. Do not add mandatory login prompts. Test with isolated synthetic accounts, not real credentials or emails. | COMPLETE — optional local enrollment and session revocation, exact 0065496, CI 4/4; physical user-console enrollment remains separate |
| 9 | P0.28 Final acceptance | Verify every applicable visible control in actual browser and canonical portable platform package. Full locked dependency/security, Windows/Linux CI, native tray, real model/runtime and backup/rollback tests; explicitly list unqualified and optional items. Deliver verified ZIP/receipt; user-PC acceptance, merge/release remain separate. | COMPLETE — exact 8cdce7d, CI 4/4; actual workspace schema4→5, model reuse and rollback; physical PC and native AURA separately gated |

## Common acceptance contract

- Apply current verified BURAK DEV STANDARD main and project AGENTS.md, including user-approved portable, appearance and test inventory candidate contracts; distinguish candidates from released standards.
- Start each package by reading actual HEAD, route/service/repository contracts, and current test evidence. Do not introduce parallel duplicate storage, APIs, planner, CLI or permissions. Prefer the current SQLite repository abstraction; assess alternate database separately without removing working defaults.
- One serial development queue. Work continuously within the permitted run; no routine progress confirmation. If CI is pending, perform independent safe work without conflicting changes. Recheck remote HEAD/lock before every write; fast-forward/CAS only. Record point of failure and exact source/commands, actual result and next action in this plan or checkpoint docs. If a feature is gated, show why and continue the next independent safe step; do not call a hidden control "finished."
- Register every new test with permanent ID in `tools/test-registry.json`; before delivery test through actual UI/API/runtime, not mock-only or static-only; distinguish fixture and real model runs, local versus Windows/real user machine. Do not bypass current gates. Preserve QA-only package and pinned dependency integrity.
- Mark a row COMPLETE only for its documented scope with exact commit(s), passing evidence and honest remaining limits. Update its status when meaningfully blocked; reopen if prerequisites become available. Report major completed packages with GitHub commit, tests, remaining tasks and where appropriate the verified current portable QA ZIP.
- Stop automated development when all scoped rows are completed/explicitly resolved or when no independent safe work remains and a specific owner decision is necessary. This is product development, not permission to deploy, release, modify user machine or operate it autonomously.


### P0.20 candidate checkpoint — 29 Aralık 08:23 TRT

- Exact pinned vendor contract: [Ollama v0.40.26 ShowRequest/ShowResponse](https://github.com/ollama/ollama/blob/v0.40.26/api/types.go#L928-L964), [Thinking descriptor](https://github.com/ollama/ollama/blob/v0.40.26/types/model/thinking.go), [effective local model contract / legacy Qwen3 template](https://github.com/ollama/ollama/blob/v0.40.26/server/model_thinking.go). The registry's existing Qwen3 1.7B manifest SHA256 `8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7`, 1,359,293,444 bytes, template digest `ae370d884f108d16e7cc8fd5259ebc5773a0afa6e078b11f4ed7e39a27e0dfc4` was independently fetched and matched the catalogue and vendor legacy thinking entry.
- Reason explicitly enables advertised boolean true / standard named effort, with exact installed local model/digest and runtime guard checked again before inference. Unknown/malformed/remote/unsupported metadata fails closed. Only a complete **final response** is saved; no raw model thinking is exposed by the API/UI or persisted. Existing immutable conversation mode is authoritative and no schema migration is needed. Auto/Ask remain unchanged; Work is disabled.
- Real loopback HTTP + SQLite regressions (27 focused tests passed): capability/unsupported/malformed/remote, no final, truncated response, mode mismatch, idempotence/restart, fixture separation. Actual Chromium on the synthetic local model fixture verified qualified Reason through the visible controls, failed-closed unsupported, no private text in UI, no tools and Work disabled. Static, 44 Node, TypeScript/Vite passed. First static check failed only on obsolete prior UI label; replaced with an explicit no-raw-thinking contract and reran.
- Native Windows QA is pending at candidate creation. The existing pinned Qwen3:1.7b is pulled **only in isolated test CI**, not user installation; real Reason, non-thinking SmolLM2 rejection, durable final answer and actual model activation are now mandatory receipt gates. Do not mark COMPLETE until exact CI evidence and genuine Reason response are verified.

### P0.20 completed — 29 Aralık 08:28 TRT

Source [7d7f133](https://github.com/TurkuazSoft/Nova10/commit/7d7f133380d9fb571eeb0d370d635079e0865b34), tree `37a17b19149a7d799a0bb4e12201e2dbd5dfc3a9`, [CI 52456227618](https://github.com/TurkuazSoft/Nova10/actions/runs/52456227618) 4/4 success; 633 Python (632 passed, one preexisting skip), 44 Node and actual Chromium local menu/Reason fixture tests passed. Windows native actual pinned Qwen3:1.7b Reason inference, capability, unsupported SmolLM2 rejection and final-only persistence PASS. Portable tray, engine, tiny model and import PASS. No raw thinking, tool authority, automatic user model download or production release. Exact QA ZIP SHA256 `2413f2ea973f253a81f4c376a5207aad94f4263cd1571cdaa1493ee12e5b9c1c`; 433 payloads independently verified. User's physical Windows browser acceptance and other models' capability remain separate. Next P0.21 Work draft only; existing GoalPlanService requires READY + authority and writes ACTIVE plans, so ordinary Work must not invoke that submission before explicit authorization.

### P0.21 candidate checkpoint — 29 Aralık 08:36 TRT

- The existing GoalPlanService requires READY + a current authority envelope and creates an ACTIVE plan. Ordinary paired Work therefore persists only structured, informational drafts in the existing workspace conversation and chat job stores; it never registers a Goal, grants capabilities, writes an active plan or dispatches a tool. Revising the plan is a normal follow-up turn; prior versions remain in history. No new DB schema, execution path or permission is introduced.
- [Pinned Ollama v0.40.26 ChatRequest](https://github.com/ollama/ollama/blob/v0.40.26/api/types.go) supports JSON schema `format`, `think`, `truncate`, and `shift`. Work requires the pinned Qwen3:1.7b manifest digest already in the local catalog and qualified local completion/thinking metadata, never auto-downloads or activates a model. Strict validation of objective, steps, proposed capability labels and prerequisites rejects unknown/duplicate fields, malformed/truncated outputs and supplied tool calls. No raw thinking, execution claims or privileges are derived from proposal text. Other models remain unsupported until independently qualified.
- Work selection is now connected on home/chat/project surfaces. Revision and history reopening use the existing conversation; cancel atomically invalidates the running draft reservation and discards late responses (a bounded provider thread may need time to drain before a new job). Previously completed drafts survive cancellation/restart. Actual execution and authority handoff remain P0.26.
- Initial static test found expected fetch count changed from 15 to 16 for the paired Work cancel endpoint; the allowlist now explicitly verifies that exact cancel route and count. No gate was removed. Real Chromium paired HTTP/synthetic provider exercised Work enablement, structured plan, revision, cancellation, durable history reopen and unsupported model denial. 636 Python tests discovered (635 pass, existing single skip), 44 Node, TypeScript/Vite and static checks. Native Windows actual pinned Qwen3 structured plan + durable response still pending; do not mark complete until exact CI receipt passes.

### P0.21 completed — 29 Aralık 08:41 TRT

Source [64e05c3](https://github.com/TurkuazSoft/Nova10/commit/64e05c363786c7ed2cc3146a24a23112c58b04d7), tree `21d181a897c85ccfb7b6dce82773d79367dbfe9f`, [CI 52457825853](https://github.com/TurkuazSoft/Nova10/actions/runs/52457825853) 4/4 success. All 635 passing Python tests plus one existing skip; 44 Node, static/TypeScript/Vite, actual Chromium menu and local paired Work synthetic fixture including revision/cancel/reopen PASS. Actual native Windows packaged pinned Qwen3:1.7b structured Work draft + durable response PASS, Reason and existing tray/model/import gates PASS. Work execution remains NOT_ENABLED. Other model capabilities and physical user's browser remain unqualified. Exact QA ZIP SHA256 `2ac535a4e06580de14f1ed507879b2c5fdaa9282168823d1684917bf79912e04`, manifest `35329c001c071245490ca814378ebe2b96b5ae7ba5388bdf13f02035773211f2`, 434 payloads verified independently. 
Next P0.22: expose durable Work drafts/job status through the same workspace, and actual native Goal/Action/scheduler read-only records only when the paired session has explicit verified principal/scope. Ordinary local browser does not confer native owner identity. No fake active task, arbitrary native payload exposure or mutation.

### P0.22 candidate checkpoint — 29 Aralık 09:05 TRT

- Görevler now lists the latest 100 real Work jobs from the existing SQLite chat_jobs and conversation records, with validated plan objective, actual status, failure/interrupt/cancellation, completion time if present and explicitly labelled conversation update otherwise. Detail shows the exact validated historical draft and reopens its original conversation. Draft creation uses the same qualified Work route; no parallel task ledger, no implicit action or goal. Ordinary users can read history even when no compatible model is activated.
- Native Goal/Action Ledger/scheduler status is read-only and separate. Exact immutable principal/goal IDs must be approved by a trusted interactive host for one paired session, with an active principal, verified existing Windows account enrollment and live revocation. Native state is projected from the existing repositories, with action history (last 100), actual successful/registered action counts (not invented plan percentage), errors and scheduler status derived only from the matching active assignment. No raw payload, result, lease or secret; another principal's goal, lost binding, and ordinary admission are denied. No native mutation or execution.
- Optional foreground diagnostic host request: `NOVA10_WEBUI_TASK_GRANT` JSON with exact `principal_id` and `goal_ids` (1-32 IDs), with `NOVA10_WEBUI_ENABLED=1` and existing interactive canonical observation mode; requires separate exact terminal confirmation and previously enrolled active principal. This is not an automatic desktop capability. Portable QA strips inherited grant requests. Ordinary tray login is unchanged and does not require approval or a code entry.
- 642 Python tests discovered (641 pass, 1 existing skip), focused 30 after objective projection, 44 Node, TypeScript/Vite and static route contracts passed. Actual Chromium paired HTTP menu and local Work fixture passed; synthetic Windows enrollment plus real native SQLite/bound HTTP browser fixture showed only permitted goal and cleared status on revoke. Native physical Windows owner enrollment is not tested, nor any actual Goal execution. Native Windows packaged real Work history and exact detail/default-deny are now receipt gates, pending exact CI.
- Preflight system Chromium wrapper had no installed executable; verified pinned Chrome-for-Testing SHA and used it instead. Two menu harness failures were the wrong navigation label and accidental extra empty chat from using New chat; corrected to the actual Sohbetler navigation without mutating test history. All menu and paired browser checks passed; no product test gate weakened.
- Next P0.23 only after exact native package receipt confirms P0.22. No main merge/release.

### P0.22 completed — 29 Aralık 09:10 TRT

Source [0634671](https://github.com/TurkuazSoft/Nova10/commit/063467121dc714aef2cb3705274ad8db33421224), tree `1a9b3bae9de2fc97cc4563f3a18acfa9c6491356`, [CI 52461666574](https://github.com/TurkuazSoft/Nova10/actions/runs/52461666574) 4/4 success. 641 Python passed + one existing skip, 44 Node, TS/Vite/static, actual Chromium menu and Work/native scoped fixture PASS. Exact Windows native package: real Tasks history/detail/default deny PASS, actual Qwen3 Work/Reason and tray/portable engine/model import gates PASS. Native owner enrollment and actual Goal execution are not qualified on the user's physical machine; ordinary Tasks require no new scope. Exact QA ZIP SHA256 `a5bfbbc2f9eb71d1ba02e5fc64aaa8ab82b8c71b74d2b91df06a7bfc6138bffd`, manifest `6ae72bda68010376ce45afc6b62e534487eb094343017dd8cf642367fdbb088d`, all 436 payloads independently verified. No main/release.
Next P0.23: project-owned file copies and resources. No generic artifact repository exists; biometric provenance is unrelated. Use existing workspace repository/migration with bounded transactional metadata/content and project ownership, safe exact user-selected bytes only, resource-specific request cap without relaxing other routes, no filesystem path access, overwrite, executables, HTML rendering or automatic model ingestion. Explicit removal and non-destructive project deletion; validate quotas, hashes, persistence and negative access.

### P0.23 candidate checkpoint — 29 Aralık

- Files and project Resources share one actual local SQLite v5 repository. Atomic migration from v1–v4 preserves all previous project, settings, chat and job records. User explicitly chooses a project and a local file with the browser file picker; upload sends only selected bytes and safe basename, no OS path. No implicit scan, traversal, executable/active file format, automatic model ingestion, URL access or new authority. Initial supported files: nonempty UTF-8 TXT, MD, CSV, JSON and LOG, up to 256 KiB each, 32 files and 4 MiB per project, 32 MiB workspace-wide. Binary/PDF/office/archive uploads, folder access and automatic document processing are not qualified in this stage.
- Exact copies are held transactionally in the existing workspace database (no external file writes). Name normalization and casefold uniqueness, Windows reserved names, file byte integrity and quotas are enforced server-side. Only the exact scoped upload route has a larger bounded request envelope; all other routes keep 16 KiB or their stricter existing limits. Same-origin paired session and CSRF proof required. Metadata/digest and project ID are checked; the browser verifies SHA-256 before plain escaped text preview (16,384-character display bound) or exact-byte download. Explicit removal of the stored copy leaves the selected source file alone; project deletion is blocked while its resource copies remain.
- 69 focused existing/new tests passed after updating migration fixtures to recreate true historical schemas and extending exact permission assertions to the new ordinary local Files scope. Full Python discovery: 646, 645 pass, one existing skip. 44 Node, static/TypeScript/Vite, real Chromium user-file selection, safe preview, exact download, duplicate and unsupported file refusal, Files menu and explicit remove passed. Final focused resource regression includes Windows reserved alias and current CSS; native Windows exact package gate adds real scoped upload/content metadata, duplicate/unsafe rejection, project delete guard, explicit remove and reopen of actual SQLite state after app shutdown. Native gate pending until CI.
- Next backup/restore P0.24 only after exact current Windows candidate verified. Backups must include project resources using the same canonical database; other native stores, credentials and model store are separate. No main merge/release.

### P0.23 completed — 29 Aralık 09:38 TRT

Source [d1a2b2b](https://github.com/TurkuazSoft/Nova10/commit/d1a2b2b26fcf9341b799cbe0e3b318212cd61dd1), tree `55826ecf1861d2c67c192e75f62a146eec7d4324`, [CI 52465549222](https://github.com/TurkuazSoft/Nova10/actions/runs/52465549222) 4/4 success. 645 Python passed, one preexisting skip; 44 Node, actual Chromium and final focused tests passed. Actual native Windows packaged files receipt: selected bytes, metadata, scope refusal, no overwrite, removal, project preserved, reopened SQLite all PASS. Existing tray, engine, Reason/Work native model and Tasks gates PASS. Exact QA ZIP SHA256 `18c9cbf3b5d5f561a731d90ce58c22b043a03bb059488888be20d5f9ccf0c420`, manifest `2d78c6de1eb5cdf7147653532a09dd2b1d9fcaa84bd4958698498ce59c93caea`, all 437 payloads independently verified. Physical user Windows browser, binary document support and automatic model ingestion are not claimed. No main/release.
Next P0.24: use the existing local workspace database for an explicit logical backup/export, with validated version/hash, bounded resources, dry-run, isolated staging and non-destructive restore. No uploaded SQL execution, arbitrary paths, native authority, credentials, separate memory or model storage; no implicit Nova9 migration. Preserve all previous local records on conflict and rollback. Current Settings > Veriler has no actual workspace backup route.

### P0.24 candidate checkpoint — 29 Aralık

- Settings > Veriler now has actual local logical backup export, selected JSON file validation, counts/hash preview and a separate explicit restore. Format v1, schema v5. Fixed exact typed table fields and counts, canonical payload SHA-256 and exact raw selected-file SHA-256; no upload-provided SQL, SQLite file/schema, trigger, path, compression archive or native authority. This is integrity validation, not an authenticity signature. Backup is not encrypted; conversation content can itself contain sensitive information.
- One consistent read transaction includes local settings, projects, conversations, messages, fixture receipts, completed/failed Work/other chat jobs and project file BLOB copies. Running job or over-limit data refuses instead of producing a partial backup. 128 MiB maximum on only the exact two selected backup upload routes, pre-read same-origin/paired proof check and dispatch recheck; other request caps unchanged. Model weights, account credentials, native goal/plugin/memory/worker/authority stores and Nova9 state excluded. File integrity/quotas, request/answer references, schema/counts and ID/role/value domains verified. Job insertion order retained, no job resumed or executed.
- Dry run reconstructs current trusted SQLite schema in isolated in-memory staging and checks all foreign keys. Receipts contain only exact digest, session binding and a single-use token (5 min), no pending source copy on server; apply reparses exact bytes and rechecks target under a write transaction. Only empty content and default or identical settings are accepted. Existing content or different settings is refused, not replaced. Complete transaction or rollback. No implicit new data path or database plugin. Sidebar/setting state refreshes after successful restore without re-pairing.
- First full discovery found missing test-registry coverage because the newly created test file was not yet registered; added three permanent IDs and 15 focused registry/backup tests passed, then full discovery rerun. Actual Chromium source UI exported exact selected UTF-8 file and fixture conversation; separate fresh runtime selected JSON, invalid file refused, valid staging no mutation, explicit restore, byte-for-byte export, nonempty refusal, visible restored project/preview and exact restart round trip PASS. Existing real menu smoke and 44 Node/static/TypeScript/Vite passed. Native Windows QA now exports real model/chat/job and file data from isolated model-pull profile and restores exact bytes to separate fresh imported-model profile before any existing records, then checks altered bytes/replay/nonempty refusal and reopened persistence. No user PC acceptance claimed.
- P0.25 Skills next after exact CI/receipt verification. No main merge/release.

### P0.24 completed — 29 Aralık 10:13 TRT

Source [d75fa5e](https://github.com/TurkuazSoft/Nova10/commit/d75fa5e1c656b71903734f02f78fcf82e888e2f1), tree `a092e88aad00ec8a72e9037686898146d4fb5ab9`, [CI 52470327868](https://github.com/TurkuazSoft/Nova10/actions/runs/52470327868) 4/4 success. 652 Python passed, one prior skip; 44 Node/static/TS/Vite, both actual Chromium backup and menu smoke PASS. Native Windows model-pull profile actual source export, proof denial and source preservation PASS; separate fresh model-import profile dry run, changed bytes denial, restore, exact round trip, nonempty/replay denial, reopened DB PASS. Existing tray, actual engine/Reason/Work/Tasks/files gates PASS. Exact QA ZIP SHA256 `114450f61b922e5bbdc7389a26674fbb864cf2d9b354c357c650e8dc9a6abb21`, manifest `a7f239bcb85b96b066090ac60e826f30254be52b44fb2dd72821ab23128e54b2`, all 438 payloads independently verified. No physical user-PC acceptance or main/release.
Next P0.25: five bundled reference manifests (AURA Windows read-only, Git, Gitea, Qdrant, SearXNG). Existing runtime composes PluginQueryService/PluginCapabilityService and plugin recovery; PluginLifecycleService is currently only instantiated in an isolated smoke harness, not native runtime composition, and existing control-plane plugin endpoints are read-only. Catalog must use exact pinned reference manifests and actual registry state, no fake installed or executable status and no secret/config/path exposure. Whole-plugin enablement could enable mutating capabilities or network; default deny and explicit verified owner-scoped controls remain required. Do not grant execution or install arbitrary plugins. Qualify actual enable/disable only for a reviewed, narrow eligible scope; if lifecycle adapter or real prerequisites are absent show that status and preserve default deny. P0.26 is separate execution qualification.

### P0.25 candidate checkpoint — 29 Aralık

- Skills now has actual paired local catalog, five reviewed reference manifests / nine capabilities. Read exact known YAML filenames only, canonical LF UTF-8 SHA-256, pinned IDs; do not scan plugin paths or load arbitrary registry YAML. Existing PluginQueryService and SQLite plugin/version/worker registries provide actual state and exact active manifest provenance; ActionAdapterRegistry presence and bounded worker heartbeat are distinguished from authorization. Expose only safe reference names/capability IDs/effects/risk/reference digest/state/adapter/worker flags, never config, private manifest contents, paths, process tokens, worker IDs or credentials. Fresh ordinary desktop shows all five not registered, scope not granted. Unverified versions, changed manifests, missing adapters and worker health are never shown as executable.
- Explicit host-approved one-session capability scope for only AURA `windows.list`, active principal with existing owner-aura-readonly profile and existing verified Windows enrollment. Optional foreground diagnostic `NOVA10_WEBUI_SKILL_GRANT` with exact principal_id and capability_id, explicit terminal EVET; automatic portable tray strips inherited grant and stays ordinary. Scope starts unselected; UI select and remove require current bound session and exact capability, confirmed user action, validated reference and actual registered, current worker/adapter. Selection clears on worker/adapter generation, heartbeat or manifest loss, identity change/revoke, re-pair, logout/stop. No native execution authority is generated. No registry mutation, process start, external calls or plugin install. PluginLifecycleService is not composed in current runtime, and actual external AURA binary/config/isolation is unqualified. The UI states lifecycle and execution unavailable, rather than offering a fake activation button. Native execution scope P0.26 separate; other Git/Gitea/Qdrant mutating and network providers ineligible.
- 660 Python tests discovered (659 passed, one prior skip), seven focused skill tests use actual SQLite with explicit synthetic owner/worker fixture; first fixture attempted same Windows SID for two principals, correctly rejected by existing unique enrollment; fixed fixture to distinct SID and tested wrong profile. Removing last unreachable static empty screen exposed obsolete string assertion; replaced with actual TasksPanel/action denial contract, TypeScript/Vite/static and 44 Node passed. Actual Chromium scope selection/revocation, worker loss and normal catalog validated using real SQLite and synthetic Windows identity/worker (no adapter call). Existing menu audit exposed genuine sidebar flex-shrink at 125% with additional navigation and expanded project menu, fixed by preserving scroll child section heights. Old static bundle browser run was not accepted; rebuilt current source first. Native Windows package gate requires five exact verified references, nine capabilities, actual fresh unregistered registry, ordinary scope and lifecycle denial, pairing proof and unchanged catalog; no real external AURA activation claimed.
- No main merge/release; P0.26 qualify controlled actual narrow execution without letting local browser mint native authority or dispatch model-proposed arbitrary parameters.

### P0.25 completed — 29 Aralık 10:42 TRT

Source [2202d86](https://github.com/TurkuazSoft/Nova10/commit/2202d86f09afe8bd6efa549c69c92ea8bf312e3c), tree `6b46f90485d4a450e567bd11c76a925914b16bd1`, [CI 52474489398](https://github.com/TurkuazSoft/Nova10/actions/runs/52474489398) 4/4 success. 659 Python passed, one existing skip; 44 Node/static/TS/Vite and actual Chromium ordinary menu (including sidebar layout regression), scoped selection and provider/owner revocation fixture PASS. Native packaged Windows catalog (five exact references, nine capabilities), fresh registry unregistered, ordinary scope/proof/lifecycle denial and unchanged state PASS. Prior actual model, Reason/Work/Tasks/files/backup native gates PASS. Exact QA ZIP SHA256 `a5d60171a3af7acab8575063c084c9bce59144ee4132f2e69c045544a19ee380`, manifest `129dcffc606469a406c5ac79e40386b24bd55d9fa04b25684a001d1d776eaa51`, 440 exact payloads independently verified. Scope selection is not execution permission. Actual AURA external binary/install/lifecycle, user-PC OWNER enrollment, and OS/network execution are not qualified. No main/release.
Next P0.26: prior observation-only composition explicitly bars actual execution, and Rust action-authority query is a read-only assessment, not process admission. Existing isolated AURA goal ledger uses real SQLite GoalAdmission/GoalPlan/ActionLedger but synthetic worker RPC, optional genuine pinned external binary. Keep actual live execution closed until qualification; use explicit exact fixed action preview and approval, genuine isolated non-effectful test of existing Rust gate and durable ledger as applicable, not a second execution engine. No arbitrary shell/network/OS or fabricated native grant. If live AURA or Rust worker admission cannot be qualified, clearly report remaining gate and continue independent memory/final acceptance.

### P0.26 controlled execution checkpoint — 29 Aralık

- Tasks exposes the exact fixed pilot preview from the paired API: `windows.list`, `aura:desktop:local`, empty object, READ_ONLY, risk 1. Provider record readiness and currently selected owner scope are derived from the existing verified Skills projection, not from model prose. Both are insufficient for an execution grant. The preview explicitly reports observation mode, unqualified native admission/isolation and external AURA binary, and required distinct action approval. No execution or approval endpoint, no arbitrary parameters, no local/remote desktop access. Actual canonical runtime remains observation-only.
- Extend the existing disposable AURA Goal/Plan/Action Ledger fixture, not a second goal database or product executor. Seven independent cases: approved synthetic transport success, permission failure, malformed response, fixed adapter timeout, transport denial (effect unknown), declined preview (no plan/action), cancellation after materialization (no adapter call). Recreate handler/repository to verify durable terminal result and no second adapter call. Test harness approvals and Windows identity/worker are synthetic, not actual product permission.
- The actual existing Rust `action-authority` CLI now also reads a consistent temporary copy of the fixture SQLite ledger, through the actual trusted snapshot exporter. It confirms scope eligible but native session unassigned, execution disabled; a revoked envelope injected solely into the disposable copy is denied. This is real native policy assessment, not a worker admission or execution grant. The exact Windows packaged CLI and embedded interpreter must pass this fixture gate plus real paired API preview and execution/approval route denial; actual AURA binary and worker admission still NOT_RUN. No real user data or desktop, no AURA external binary requested, no permission or isolation relaxation.
- Local focused and browser checks: exact native Rust CLI observation fixture PASS; seven isolated cases PASS; 23 focused Python tests, 44 Node, static/TS/Vite and actual Chromium preview/default denial/menu audit PASS. Local standalone Cargo tests NOT_RUN because cargo is unavailable in this environment; exact hosted CI runs locked native tests. Product CI/receipt pending.
- P0.26 cannot be marked fully COMPLETE until actual AURA binary, independently pinned configuration, native worker admission and conclusive isolation/authorization gates qualify. On exact candidate acceptance, mark preview/fixture complete and native execution gated; advance independent P0.27 and P0.28 rather than misreport successful desktop execution or repeat unsafe attempts. No main/release.


- First exact Windows portable job 162346637874, run 52478394492, candidate 1951f7d, failed at `native-controlled-execution-fixture` before executing cases: ModuleNotFoundError in runner's unprovisioned host Python. Local dependency-free `python -S -B -c 'from tools.smoke_aura_goal_ledger import run'` independently reproduced absent PyYAML. Correct packaging harness to execute the exact embedded interpreter with already hash-verified wheels and add only the two committed developer fixture scripts to a separate manifest-verified extraction, remove them in finally and reverify the copy and delivered ZIP. No new product dependency or gate bypass; require both exact fixture success markers. Retry only at the corrected source SHA.


### P0.26 partial acceptance — 29 Aralık 11:12 TRT

Exact corrected candidate [c09c35a](https://github.com/TurkuazSoft/Nova10/commit/c09c35aed08623340e844908e0e83bd0236df57c), tree `c982a68031cf0c6a02a9b5920b75680a6424db62`, [CI 52478761373](https://github.com/TurkuazSoft/Nova10/actions/runs/52478761373) 4/4 success. 661 Python passed and one existing skip; 44 Node, static/TypeScript/Vite, actual Chromium menu and preview PASS. Exact Windows embedded-interpreter fixture seven synthetic cases PASS, real Rust scope observation on disposable SQLite and revoked-envelope denial PASS, real paired Windows API exact preview/default-denial PASS; existing model, Reason/Work/Tasks/files/backup/Skills gates PASS. Native admission NOT_RUN, AURA binary/config and native isolation not qualified, actual OS execution intentionally unavailable. Exact QA ZIP SHA256 `d1031130645c17d575e26889bd21ca76f2bec64e02085c6d1e62f5ef9da7a484`, manifest `a9cf13df543c3eec55cd6d246831915ddb4d4e1ae170509cac3f196a65e1fc08`, all 440 payloads verified independently; developer fixture scripts absent. The P0.26 row is PARTIAL/GATED, not full completion. Actual AURA execution requires independently pinned real AURA binary/config, qualified native worker admission and conclusive sandbox isolation, exact trusted action approval and genuine acceptance. Do not reopen that gate using synthetic evidence. Continue independent P0.27 memory/account and P0.28 final acceptance. No main/release.

### P0.27 candidate checkpoint — 29 Aralık 11:34 TRT

- Optional canonical Windows `nova10.exe --memory` foreground path only. Separate interactive storage consent before composition, physical console observation before/after, existing durable enrollment and exact project/record grant; no default tray or inherited scope change. Automatic local fragment handoff after trusted consent, no printed pairing code. Manual memory path remains opt-in; ordinary tray does not create storage. Real account enrollment remains a physical Windows acceptance item.
- Session-scoped revoke API permits only the current binding, no enable/grant route. Logout clears exact scope inside the session lock; persisted records are not deleted. UI provides permission status and optional setup instructions, revoke from both memory and settings, no mandatory password/recovery/SMTP or model access. Existing edit/forget, separate project membership, read permissions and restart persistence retained.
- Candidate gates: existing permanent memory test groups extended, actual Chromium enrollment/restart/automatic fragment handoff and UI revoke, native Windows default denied + redirected optional invocation denied, exact packaged Python synthetic account/SQLite suite. No native worker admission, real physical account or production claim.

First local browser run on the in-progress dirty candidate (run 20261229T083452Z): both actual browser behavior gates passed, but postflight rejected changed test inputs during local development. This is not a valid delivery receipt. Freeze the exact candidate and rerun with commit and browser executable hash; do not count that first run as acceptance.

Exact f16f4dc: pinned Chromium memory browser receipt 20261229T083655Z passed both behavior and postflight, verifying source and browser pins. The ordinary menu smoke first failed at the obsolete recovery-copy assertion (expected “E-posta kurtarma henüz bağlı değil.”, observed the explicitly optional local recovery label with password inputs absent). Root cause is the test's prior text, not a missing control or product grant. Correct just this assertion and additionally verify the new password status; rerun against exact corrected candidate, including actual memory browser postflight and hosted CI.

The next ordinary smoke reached Personalization and found its second obsolete text assertion; the new disabled heading and actual PowerShell opt-in instruction were present. Correct that specific assertion too, not the permissions or code. No retry without this new evidence.

### P0.27 completed — 29 Aralık 11:44 TRT

Exact corrected candidate [0065496](https://github.com/TurkuazSoft/Nova10/commit/006549649adffc6246a8c37bb71ec2fc150573bf), tree `6e4a99f991083656b08e0e327d095d411cc9a41c`; [CI 52483465149](https://github.com/TurkuazSoft/Nova10/actions/runs/52483465149) all four success. Local 665 discovered (664 passed, one prior platform skip), 54 focused, 17 registry/package, 44 Node, static/TypeScript/Vite. Actual Chromium exact clean source and pinned browser receipt 20261229T083906Z-d014d2c06fc443fc9c32ed52003b6b07 PASS: scoped edit/forget/search and revocation, automatic local fragment, separate consent, restart persistence; ordinary browser menu audit PASS. Exact native Windows default memory/redirected optional mode denied, packaged embedded synthetic account/SQLite suite PASS, physical-account consent NOT_RUN. Normal tray stays automatic and unprivileged; optional local `nova10.exe --memory` only explicit console storage/enrollment/project confirmation, no inherited grants and no model/admin/account recovery requirement. Existing scope revoke and logout preserve stored records. Native AURA execution remains gated (P0.26). Exact QA ZIP SHA256 `506d575948d430271f9d33580a611737ccaa9c929eb212c121c144bcd76cc72d`, manifest `2771cde7906b369580a4e637c98fc3dd7868257174dee1f1bf18ff4ca7873734`, 440 verified payloads; no developer fixture files included. Prior real native model/tray/Reason/Work/tasks/files/backup/skills/controlled preview pass. Continue P0.28 final acceptance with exact P0.22 older schema-v4 artifact ID 18119382463, outer/inner SHA and manifest pinned; preserve pre-upgrade snapshot, actual old and new EXE on independent synthetic profiles, real reused installed model, rollback only against untouched pre-migration copy. No main/release.

### P0.28 — final acceptance candidate

- Verify exact P0.22 artifact 18119382463/run 52461666574: outer c76fdfe6557202c9fb1d54b08f2eaadc1cbf30508b7f176cf600b0fd4af1d699; inner a5bfbbc2f9eb71d1ba02e5fc64aaa8ab82b8c71b74d2b91df06a7bfc6138bffd; manifest 6ae72bda68010376ce45afc6b62e534487eb094343017dd8cf642367fdbb088d; 436 payloads. Authorized repository artifact read with pinned ID, never arbitrary upload or URL; job-specific actions:read, no write permissions. Artifact unavailable or digest mismatch prevents acceptance.
- Native upgrade test uses actual earlier EXE seeded via paired HTTP with a real installed small model, project/chat/preferences, schema 4 read-only snapshot; new exact EXE opens separate profile copy, schema 5 and record preservation, installed tag unchanged and actual new answer, separate rollback old EXE reopens copy of untouched schema 4 snapshot; original snapshot remains byte-exact. Existing real model pull/import gates retained; reused test-owned runtime/model directories moved within isolated stopped processes to conserve disk, hashes before and after. No user profile, model download during upgrade, main or release.
- All other product gates must pass exact candidate, including optional memory default-deny and synthetic consent, previous native tray and actual local model, full browser smoke; P0.26 actual AURA worker admission remains separate, not qualified by any fixture. Final user-PC test separately required.

First exact candidate d933d7d, CI 52484856690 native job 162368176991: all previous package/model/backup/memory gates PASS, exact baseline artifact download and preflight PASS, but `native-cross-version-upgrade` failed with PermissionError (QA_UNCLASSIFIED; failure artifact 18129097256, SHA256 b10ace885ae8a164dddd92ff9843367f63f4f017bca226d6694757c0ccce296a). No cross-version package accepted. Original diagnostic did not identify the failing operation. Native directory renames of an engine recently used by Windows are an avoidable sharing-lock risk; switch to independent read-only hash-verified copies of the already verified engine/model files, preflight free space and no existing target, retain candidate and earlier copy unchanged, test negative target refusal. Add explicit substage checkpoints, sanitized OS error errno/winerror and function/line to distinguish any remaining filesystem or runtime failure. The native acceptance scenario itself, original snapshot and rollback tests remain mandatory.

Second candidate c7f274b, exact CI 52485815178 native job 162371392593: prior gates PASS, pinned old baseline extraction PASS, verified engine/model copy PASS, real older EXE/model seed PASS, schema 4 read-only integrity and old records PASS. At `upgrade-schema4-snapshot` PermissionError errno 13 at verify_cross_version line 261 -> sha_inventory -> digest/open (failure artifact 18129467294, SHA256 0ed61ef2abd69da6134fae5b2997eeb7d97414ca846e91bf1155620c4af2d29e). The failing scope is profile inventory, not source/engine migration. Old Rust launcher's Ctrl+C exit and closed ports don't guarantee the Python child released its byte-range lock; the inventory also incorrectly attempted the empty runtime coordination lock. Correct by explicitly acquiring the existing application OS lock with bounded recheck before snapshot, excluding only that exact verified zero-byte coordination file from the copied profile and its inventory (all durable data, including similarly named files elsewhere, preserved). Independent upgrade/rollback clones get fresh runtime locks, no forced process kill or user data overwrite. Regression reproduces held lock denial and Windows-style read refusal for the empty lock, validates all durable source/target bytes and rejects nonempty lock. Native retry at new exact source, no skipped database integrity or upgrade gates.

Third candidate 5f2b8d2, exact CI 52486815646 native job 162374793406: old baseline, engine copy, actual old model seed and schema4 SQLite record integrity PASS again. Acquired runtime OS lock, exact lock exclusion worked, but profile inventory still received PermissionError errno13 in other-durable-profile (separate native state, not workspace DB or workspace sidecar), at copy_closed_profile -> profile_inventory -> digest/open. Do not retry blanket raw copying of separate native/credential files. Source diff from old 0634671 shows only repositories/sqlite_workspace.py and workspace_repository.py changed among repositories; native authority/goal/identity repository schemas are unchanged. The actual migration acceptance is canonical workspace SQLite schema4→5 (project/chat/settings, tasks), independently copied byte-exact under the OS lock, no separate native credentials or authority state cloned to a fresh QA identity. Keep entire original old profile untouched; only promote independent copies of one verified canonical DB, fail if workspace journal/extra file exists; new and rollback runtime identity created separately. Engine and installed model exact copies verified as before. Record snapshot_scope WORKSPACE_SQLITE_ONLY and native_credentials_copied false, not a full native profile backup claim. User instructions still recommend full pre-upgrade backup on closed physical PC; actual full-profile/native authority migration is separate, no security bypass. Regression simulates unreadable non-workspace native state, proves no credential clone and sidecar/extra-file refusal. Re-run at corrected exact source; no skip of old/new real native runtime, DB migration, data preservation, real model reuse or rollback.

### P0.28 final acceptance — 29 Aralık 12:14 TRT

Exact corrected candidate [8cdce7d](https://github.com/TurkuazSoft/Nova10/commit/8cdce7d0f686d68f024fffec6af31f3dc72d0c12), tree `16ec5e54f18a0e3adfb9c5d1a1a9c7358ddedf9a`, [CI 52487960206](https://github.com/TurkuazSoft/Nova10/actions/runs/52487960206) all four success. 670 Python discovered (669 passed, one prior skip), 22 focused cross-version/registry/package controls, 44 Node/static/TypeScript/Vite; seven actual browser/product groups including exact pinned memory receipt 20261229T090816Z-5c06ca1e0d314e11a328264cd704a067, menus, backup, skills, model-handoff, appearance and product lifecycle PASS. Native hosted Windows exact tray, model pull/import, real Reason/Work, tasks/files/backup/Skills, default memory deny plus synthetic account, controlled preview and seven synthetic worker cases PASS. Actual P0.22 artifact 18119382463 older native EXE created real local model response and schema4 project/conversation/settings; exact current EXE migrated isolated canonical workspace DB clone to schema5 and returned another actual answer using identical verified engine and model bytes without a pull; rollback actual old EXE reopened separate unmigrated snapshot copy; original workspace bytes and artifact hashes unchanged. Native credentials not cloned, separate authority/full physical user profile backup NOT_RUN; physical user Windows account and actual AURA execution NOT_RUN. Receipt explicitly records WORKSPACE_SQLITE_ONLY and native_credentials_copied=false. Artifact 18130378954 outer SHA256 `ed9f1b584e9bb1d925494dd1154f1159c040490478a914a775de37fac2c3507c`, exact ZIP `Nova10-Windows-x64-QA-8cdce7d0f686.zip` SHA256 `301d76e393249c2bb499602ca742724639cbe5023ffe70556077c39b45ee62f7`, manifest `4b717a0942816cb45e545f04e7e6d309d5c28875cc6a6aae627e274ad259fb9c`, all 440 files independently verified; receipt SHA256 `ebcc99cc5749136c502ca40ea268fbecf1a76b91656b69589a4529fc2447722f`. Test-only ZIP and checksum delivered; no main merge or production release.

Development plan outcome: eight rows COMPLETE, P0.26 remains PARTIAL/GATED for real AURA worker admission and isolation. No native privilege, actual physical operating-system execution or public distribution of the private AURA implementation. No additional repeated native acceptance retries while that independent qualification is absent. Normal Nova10 portable user test and explicitly authorized AURA pilot are distinct next activities. Bilge tracking remains independent.

### P0.29 reopened — 29 Aralık 12:40 TRT
Owner asked to continue remaining development before physical use/acceptance. First qualify the real private AURA binary denial in an isolated hosted Windows CI. The independent AURA integration branch already has an exact successful native package and canonical windows.list v1 contract. Keep private source/binary/paths and logs in its authorized private context. Nova10 adds an explicit developer-only `--expect-denied` path to the existing isolated ledger harness (hosted Windows, autonomy forced off; no grant issuance, native worker admission or live desktop). Verify exact exit 4 and empty stdout from the genuine independently pinned binary, persisted DEAD_LETTER, one call and stable restart/replay, no result or external reference. Existing simulated cases and manual operator path unchanged. Positive physical local consent test, production native admission/isolation and Nemotron integration remain separate; no main or release.


### P0.30 – AURA binary pin preflight hardening
The fixed Windows read-only pilot rejects relative and parent-traversal paths,
UNC/device paths, non-fixed drives, reparse-point ancestors and leaf entries,
nonregular or empty binaries, and sizes above 128 MiB. It checks file identity
and byte length before and after streaming the pinned digest. Linux fixture
symlinks and Windows NTFS junction/fixed-drive negative tests do not launch
AURA. This is preflight only, not proof of native process custody or isolation:
a post-check path race is not eliminated. Genuine native denial, positive
physical consent and production admission remain separate gates. No new
desktop capability, network use, or permission grant.


### P0.30 accepted
Exact [5992f3f](https://github.com/TurkuazSoft/Nova10/commit/5992f3f9ac7f8d6ceff85de8ca2b3e48a8928f3f),
[CI 52495330313](https://github.com/TurkuazSoft/Nova10/actions/runs/52495330313) all four successful.
672 Python passed, one prior skip. Genuine AURA hosted refusal still NOT_RUN:
the independently owned private Windows CI failed before executing its steps.
Do not infer native custody or production admission.

### P0.31 — portable installed-model inventory
The old admin inventory queried the active chat model endpoint without paired
credentials; the ordinary catalog counted only catalog entries, hiding imported
noncatalog models. Both now use the existing paired read-only portable installed
inventory. The Kurulu filter shows exact provider names, actual installed count,
search and independent empty/unavailable states; registry/namespace/tag aliases
are compared for catalog badges without duplicate downloads. Native Windows QA
asserts the actual read-only installed endpoint before engine start, ready-empty,
and after real pull/import before activation; no download or activation on list. Catalog and official gated models remain separate. No new API or storage,
no credentials exposed, no platform or model permissions granted.

### P0.31 accepted — 29 Aralık 13:11 TRT
Exact [9ba149f](https://github.com/TurkuazSoft/Nova10/commit/9ba149f25ae91a55c2ec308c481c6d05b612dcd5)
(tree `f5334687540d4f31bd990ec33f2e634c09533335`),
[CI 52497646804](https://github.com/TurkuazSoft/Nova10/actions/runs/52497646804) all four successful.
673 Python discovered (672 pass, one existing skip), 48 Node, static/TypeScript/Vite.
Actual pinned Chromium manual and automatic local browser pairing model acquisition
fixtures pass, including unknown vs empty, exact noncatalog names and alias
recognition before activation, search, no additional pulls. Ordinary menu browser
audit passes against unchanged native Rust binary and freshly built WebUI;
direct privileged admin-screen acceptance remains NOT_RUN.
Exact hosted Windows native paired inventory before engine and ready-empty, actual
pull and imported local model inventory before activation PASS; retained real model,
Reason, Work, file/task/backup/Skills, memory/controlled preview and workspace-only
old-to-new schema migration/model reuse/rollback gates PASS. Physical user PC
and actual AURA positive consent/native worker admission NOT_RUN.
Artifact 18134686784 outer SHA-256
`7b060f3a335dcd135a7995f475227d111c0a0e64cb0c514e0b627652a2d45942`.
QA ZIP `Nova10-Windows-x64-QA-9ba149f25ae9.zip` SHA-256
`cc1ecf6b5d554ffeaa86ed2d40ee00c62551175c0e1a5ee486f1b17c8ae7aaed`;
manifest `7ec22994c568f1d509837987f7ec5b8cca9ace27a089bb60e9a12303fa197e5b`,
all 440 payloads independently verified; receipt
`6b1e686be7315c31749c1903767c16dd90fa2e2c2ba377bc80138137c770f3ea`.
New package delivered to owner. No main merge/release.


### P0.32 — stale active model recovery
The paired active-model endpoint could continue advertising a selected model
after its pinned bytes changed or the local tag disappeared; the chat worker
already refused the mismatched digest but the UI kept the stale selection.
Read-only active refresh checks the existing local tag/digest when no in-flight
job owns the provider. A verified stale selection invalidates its previous
inventory proof, including when first discovered by the worker, and rechecks the same digest before persisting a returned answer, while a
temporary unreachable runtime reports unavailable without silently replacing
the pin. Re-list and explicit activation are required for changed bytes. The
browser refreshes model state after refusal and reconciles the draft against
durable history without resubmitting. No auto download, activation or new
authority. Real paired HTTP/SQLite + synthetic local engine regression and
actual browser recovery required; physical user PC separate.

First full portable browser run reached and passed the new stale-digest
refusal/draft/explicit-reselection sequence, then failed on an older
`.task-detail` test locator that matched both the task article and the newer
controlled-execution preview. Target only the actual article; do not remove
the preview or relax authorization. Re-run the exact test and focused API
regressions.


First hosted P0.32 candidate 314be67, CI 52502196249, Windows job
162426674173 failed at earlier independent native-controlled-execution-fixture:
embedded Python exited 1 in controlled-fixture-embedded-python, no stable
diagnostic codes and raw output deliberately not logged. Build, package,
manifest integrity, original native observation all passed; actual model
and product acceptance NOT_RUN. Failure artifact 18135279614 SHA256
dbf0b8dc38d1bd76e6933ecdcf93d072950f215b897aceb53f6cb62494a2eb82.
This does not establish a product-model regression or a particular AURA
cause. Add safe fixture-only failing frame/exception and typed outcome
markers to the existing command receipt, plus negative redaction regression.
No weakened checks or bypass; one corrected diagnostic candidate may
recover the actual root cause or pass the full unchanged gate. If the same
stage repeats use the new exact evidence before retrying.

### P0.32 accepted — 29 Aralık 13:43 TRT
Exact [fc56cb6](https://github.com/TurkuazSoft/Nova10/commit/fc56cb6baf37d31d1bf8b5ad7fad81f43204ae75)
(tree `82c91ce2c02a24de7d388f0e6ff65daccc4976ec`),
[CI 52502763204](https://github.com/TurkuazSoft/Nova10/actions/runs/52502763204)
all four successful. 677 Python discovered (676 pass, one existing skip),
30 focused model/registry and 13 diagnostic/registry, 48 Node and static/TS/Vite.
Actual Chromium portable recovery and desktop acquisition groups PASS
with synthetic provider, including changed digest before inference, preserved
draft and fresh explicit activation; paired HTTP/SQLite regression also
refuses a changed digest during inference without durable answer.
The first independent native fixture failure did not recur; its exact cause
remains unknown, not claimed fixed. Safe diagnostic coverage is retained.
All previous exact hosted native Windows real model, portable inventory,
Reason/Work, file/backup, tasks/Skills, memory/preview and actual old-to-new
workspace-only upgrade/rollback gates PASS; actual AURA worker admission,
physical consent and physical user PC NOT_RUN.
Artifact 18137017472 outer SHA256
`3a387617ddc76e44109a25861d3a507ff5ba74c0a55e52a6a083250dcef823ef`.
QA ZIP `Nova10-Windows-x64-QA-fc56cb6baf37.zip` SHA256
`8e0d843c4c843fba1f41d2cef10a9a99555314d5277d1ecd3fbba70dc3f52930`;
manifest `8a28e695b86deab75dfe583f2c83d5879b8d38fded4c73dd24e007e0f49edf36`,
all 440 files independently verified. Receipt
`5090ce1f4c59422da4b0a02b874a14deb96d2967579f3cc3ac634543b2c111fd`.
Exact test package delivered. No main merge or production release.

### P0.33 — local Nemotron candidate, not decision admission
The owner-approved Nemotron decision target was still unspecified; the existing
`config/nemotron.yml` remains disabled, with null model and endpoint. NVIDIA's
[4B GGUF model card](https://huggingface.co/nvidia/NVIDIA-Nemotron-3-Nano-4B-GGUF)
and [Ollama's exact 4B tag](https://ollama.com/library/nemotron-3-nano:4b) establish
a smaller, local candidate. The official registry GET on 29 Dec 2026 returned
a 745-byte schema2 llama.cpp GGUF manifest SHA256
`d94b6dfae26d340fd16599d8cd5301945bb42b6bd7a7c70f2078559562f60cbe`,
model layer `527db2cf6c705d8fabb95693d038d9c06b4a2b0b8b0a4bbdbd01212d37242970`,
total 2,837,597,147 bytes including config/layers. Pin exact tag and digest,
not the MLX, mutable latest, 30B or cloud variant. Show the exact
[packaged license](https://ollama.com/library/nemotron-3-nano:4b/blobs/355e036064fa)
separately from Bilge; no model weights redistributed in Nova10, no mandatory
unrelated license checkbox. Download and model activation remain individually
explicit. A clear candidate badge does not claim qualified Work, decision
provider, AURA execution or GPU performance. No secret, cloud inference,
host action, automatic download or default configuration change.
Existing model catalog, paired loopback, registry digest, browser and native
Windows acceptance gates extend to the metadata and explicit pull boundary;
real Nemotron inference and decision proposal acceptance are separate.

### P0.33 local model evidence — 29 Aralık 14:10 TRT
Exact catalog product [44c37e0](https://github.com/TurkuazSoft/Nova10/commit/44c37e07d096f5de33ecd9bed1bf3ea5c59b6a81),
tree `b862e91666eda0f856f0cfe9ce88e9b4223114ac`,
[CI 52506840177](https://github.com/TurkuazSoft/Nova10/actions/runs/52506840177)
all four successful. 678 Python discovered (677 PASS, one existing skip), 48
Node, static/TypeScript/Vite. Actual Chromium manual and desktop paired model
catalog browser groups passed with synthetic provider. The current native
Windows standard QA uses a real small model, not Nemotron.
Separate isolated Linux CPU test: official Ollama 0.40.26 Linux x64 archive
SHA256 `af4d3fd9162092b20626fcf1c28903d45fffe4b32a58a10343121467122a802d`;
cloud disabled, new isolated store, exact real 2.84 GB model pull PASS through
existing pull_stream and /api/tags. First QA hash assertion incorrectly treated
the 1063-byte legacy downgrade anchor as the 745-byte selected manifest.
This is a genuine format distinction, not a changed model: the actual index
SHA256 `28e2e9e36b77f48c4862b7293b6e4b984906e54ded4fac2163641cde93fe625c`,
legacy anchor `0f08538f4a107095718324abf183c9c15a979807b6df8138b8fc8eb90779d3cc`,
exact selected GGUF manifest, every referenced blob and size verified.
Reopened owned engine with same bytes, no new download. Actual Ask (61.7 s
including cold load) and Reason (53.72 s) through LocalOllamaProvider PASS
on the two harmless arithmetic probes; descriptor valid, Work not qualified.
The actual existing NemotronGoalProvider /v1/chat/completions proposal
failed at its unchanged 30-second transport deadline (30.05 s, no plan
or action); no deadline bypass, no retry with weaker settings. No Windows
Nemotron, GPU performance, actual decision admission or AURA claim.
Private AURA branch still exact 2eecd3d; CI 52494584244 remains failed
before work. No further unchanged retry, private transfer or authority grant.

### P0.34 — exact local GGUF from Ollama multi-runner store
The real downloaded Nemotron tag exposed a reproducible import problem:
the Linux V2 named manifest is a vendor-relative content-addressed symlink
to a manifest list, with a legacy downgrade anchor; previous inspection
reported zero candidates. Ollama 0.40.26
[official manifest source](https://github.com/ollama/ollama/blob/v0.40.26/manifest/manifest.go)
documents selected child identity and legacy anchors. Recognize only the
exact POSIX named V2 leaf link shape to its own store; do not follow it,
verify the separately checked plain blob and SHA. Windows reparse paths
remain refused; regular V2 index must match its content-addressed blob.
Select exactly one explicit llama.cpp GGUF child with strict schema, no
remote URL, no duplicate runner, no implicit MLX sibling pull. Verify the
selected child bytes and all payload digests, copy only that child plus its
local blobs, publish exact regular V2 name last; source index identity is
part of inspection and revalidation, previously installed names not
overwritten. No fallback to downgrade anchors even for corrupt or dangling
V2 entries. Real isolated Linux copy/read-back through the owned engine,
paired API synthetic regular-index and negative path/hash tests required;
native Windows actual index runtime inference remains separate.

P0.34 first exact candidate 3a3f3a6, [CI 52508299465](https://github.com/TurkuazSoft/Nova10/actions/runs/52508299465)
native Windows job 162447291048 failed earlier at native-controlled-execution-fixture,
before actual portable model acceptance. Build, package, native observation and
integrity passed. Exact failure artifact 18138678050 SHA256
`7043e8a05267e20e0e2687e3a32fef45f877c4ed9531f0a134ec23a21d41c466`.
Prior P0.32 diagnostics now identify the assertion at _run_case line 582:
one synthetic negative case observed a different terminal error code than expected.
Which case/error and underlying cause were not yet captured. Do not infer the
new import code or AURA production fault from this independent fixture.
Add strictly allowlisted expected/observed errors, fixture-call counters and
independent binary pin-after status to the negative mismatch diagnostics.
Flush the newly created disposable fake executable before native pin checks;
real executable checks and all fail-closed/terminal assertions unchanged.
One new diagnosed candidate, no blind same-gate repeats if it fails again.

### P0.34 accepted — 29 Aralık 14:20 TRT
Exact corrected candidate [152577f](https://github.com/TurkuazSoft/Nova10/commit/152577fc30895b6cf193249ca87682d737a1e109),
tree `321af11dc6f41ca36b623377a2eba4fd8da3d2e9`,
[CI 52508802499](https://github.com/TurkuazSoft/Nova10/actions/runs/52508802499)
all four SUCCESS. 684 Python discovered (683 PASS, one prior skip); 29 focused
import/acquisition/registry, 21 final path/registry, 14 corrected fixture/registry
PASS; 48 Node, TypeScript/static/Vite and both actual acquisition browser groups
PASS with synthetic provider. First candidate independent negative fixture
failure did not recur; underlying cause remains unknown. Diagnostics and
fsync precondition stay, no waived gate.
Actual isolated Linux Nemotron index copy: original source inventory unchanged
including symlink/metadata and payload hashes; verified selected child and all
copied blob bytes, destination actual Ollama reports exact selected digest.
Initial cold copied-model response timed out at 90s while CPU tests were
running (cold load 36s); no claim of cold performance. Reopened exact already
copied bytes with no download, separately preloaded model successfully and
actual ordinary warm chat passed in 51.16s with unchanged product timeout.
A separate fixed local structured proposal experiment on the warmed model
with explicit no-thinking and strict JSON schema again hit the unchanged
30-second deadline, no authority or action. No retry or timeout relaxation.
Thus ordinary Ask and Reason of actual local candidate proven on Linux CPU;
decision provider admission and Windows/GPU Nemotron remain unqualified.
Separate sanitized Linux model evidence SHA256
`f10ac9511824a38e9d7becafcce47c9a139adde2971af9414339b40cc6bbe30f`.
Native hosted Windows exact portable standard gates (real small model,
inventory/import, Reason, Work draft, tasks/files/backup/Skills, memory
default deny and preview, workspace-only migration and rollback) PASS;
actual Windows Nemotron, actual AURA worker admission, physical user
consent and physical user PC NOT_RUN. No model weights in ZIP.
Artifact 18139248856 outer SHA256
`52bdf449946efe11d62d67058a58b78cf65393f09f6e89fce1119d2d39e217ca`,
ZIP `Nova10-Windows-x64-QA-152577fc3089.zip` SHA256
`ef7c8c1cb8357abbd1062d0c1e9da19b26a515b61802be27099cacdbb278375d`,
manifest `cd655743a3cfd25c9b330e661a9dfdbf200fe825081932644111bef8345965dd`
all 440 payloads verified; native QA receipt
`ef3181859ec535fffcce4c9e0be08bdb54bcd7aee7b62ab7e29ebf8143c5c0fe`.
The current package supersedes P0.32; P0.33 was kept as an intermediate exact
accepted source, not distributed separately. No main merge or release.
Remaining next owner prerequisites: actual Windows device/model latency
measurement and explicit local AURA pilot authority plus qualified native
isolation; private AURA CI must be able to execute before genuine hosted
denial evidence. Existing default deny and disabled Nemotron decision config
unchanged. Do not repeat unchanged scheduled build/model tests without new
evidence or user-facing defect. Bilge daily tracking remains independent.

### P0.35 — Nova10 identity and persistent conversation instructions
Owner request 29 Dec 14:56 TRT: an assistant prompt system so the model knows
itself as Nova10, e.g. "Adın ne?". Keep a versioned code-owned base identity,
explicitly distinguish application name from the selected underlying model.
Use exactly one server-composed system message before stored user/assistant
history in Auto/Ask/Reason. A normal paired local operator can edit a bounded
2,048 UTF-8-byte additional instruction in Settings > Personalization, save or
reset it. SQLite schema6 adds an empty default field transactionally, preserving
previous v1–v5 workspace records; logical schema5 backups remain accepted only
after exact original checksum/schema validation, then receive the empty
preference. System text is not added to conversation transcripts; settings and
local workspace backups intentionally retain the user preference. No external
model calls or memory disclosure are added. A job snapshots the preference
when its accepted turn starts; repeats retain their existing receipt, changed
preference only affects future turns. Work retains its separate exact JSON
planner prompt, and no preference may confer identity/account, memory, OS,
model, plugin or execution privileges. Prompt text is not a security boundary.
No guarantee that every arbitrary installed model obeys the prompt; require
actual pinned Qwen model name-answer acceptance, real paired browser editing,
reset, provider payload and durable migration/backup tests. No merge/release.

P0.35 first exact product 67780a8, CI 52516230618: native build, package,
integrity, actual standard model/Reason/Work, memory and preview all PASS,
including actual pinned Qwen3:1.7b answer to "Adın ne? Yalnızca adını yaz."
with Nova10 in output, settings save/reset and only user/assistant rows.
Native old EXE real model, schema4 copy, candidate schema6 migration,
old rows and new real answer all PASS. First failure
QA_UPGRADE_REUSED_ENGINE_BYTES before rollback, exact failure artifact
18143300539 SHA256
`3d7816d2f2a76afbf97746161b41d300869ee760e0d444cf3e6d9a7b7addf404`.
Root established in new QA code: row validation reused variable `expected`
that previously held the engine/model hash inventory, replacing it with a
list of rows and making the dictionary comparison necessarily false.
Extract pure verify_preserved_rows, retain the original engine inventory,
unchanged byte/mtime and old snapshot/rollback gates. Regression verifies
schema6 default field and rejects a changed preference. No product bytes
changed; re-run exact candidate and do not deliver initial failed package.

### P0.35 accepted — 29 Aralık 15:12 TRT
Exact corrected product [8c7549f](https://github.com/TurkuazSoft/Nova10/commit/8c7549f1ea9e8b7a8d2c405d3258fbf72754010d),
tree `6beaac74bc08ee4c70b33a20a0905c670cf181b8`,
[CI 52517096686](https://github.com/TurkuazSoft/Nova10/actions/runs/52517096686)
all four success. 687 Python discovered (686 PASS + one prior skip), 56 focused
workspace/prompt/backup/upgrade and 13 corrected upgrade/registry PASS;
48 Node, static contracts, TypeScript/Vite PASS; actual paired Chromium
prompt save/reopen/next Ask/Reason/reset with synthetic transport and existing
Work/portable tests PASS. First browser test followed the saved personalization
tab when it expected General; explicitly selected General and reran exact
corrected test successfully. Actual scoped memory browser and enrollment
receipt `20261229T120233Z-7ca24cbde2124482ae0ce744cb91347d` PASS on initial
product (corrected candidate only changes QA fixture/docs); actual desktop
model acquisition browser PASS.
Real hosted native Windows Qwen3:1.7b answered with Nova10 to Turkish identity
probe, actual prompt settings save/reset and user/assistant-only durable
transcript PASS. Full existing real model/Reason/Work, tasks/files, backup,
Skills, memory default deny and preview gates PASS. Actual old P0.22 Windows
EXE schema4 seed, independent new schema6 migration with empty assistant prompt,
old rows preserved, actual new model response reusing exact engine and model
bytes, old rollback copy and untouched original bytes PASS. Actual physical
user PC and real AURA/native admission NOT_RUN. Artifact 18142896882 outer
SHA256 `168fbd6a7fdfa395aa371c854bafe5dc06d2d24990ec49094c27ad026117b6e9`;
ZIP `Nova10-Windows-x64-QA-8c7549f1ea9e.zip` SHA256
`157a98415a20adc8621d792f44532f4c24e3410a5b81fbefd61eac7972af286d`,
manifest `4ff1b562835bfbf5d6f2daa5322b6c30acf3ff3c40a4952a22c390c89d135129`
all 441 payloads independently verified; receipt
`b653032b425b718fa1319863222fe5f4f77509b87785c36a581f6f1c219b3f5d`.
Exact QA package delivered; no main merge or release. Existing development
schedule remains paused; prior actual AURA/decision/physical acceptance
prerequisites are unchanged. No further feature expansion without owner scope.

### P0.36 — fixed identity, user preference and bounded conversation context

Owner request 29 Dec 15:31 TRT: deepen the two prompt types without a second
product or authority path. Source review showed P0.35 concatenated raw user
preferences into one system text and rejected valid long recent histories
instead of preserving the newest complete turns. Keep one immutable base,
one separately JSON-quoted user preference, and the selected locally
validated model label as application data (not an assistant name). Encode
common template delimiters within preference values; this is only framing,
not prompt-injection prevention. No secrets, capability grants or actual
memory/file content enter the chat system prompt. Work's structured planner
prompt and native authority remain unchanged.

For Auto/Ask/Reason validate every candidate message, keep the complete
current question and immutable prompt, remove oldest whole turn pairs only
when exceeding the existing 32,768 UTF-8-byte request-content budget.
Keep the actual SQLite conversation unchanged. This is an application byte
limit, not the provider's token window, and does not guarantee that each
installed model sees every byte. Work retains its original fail-closed
overflow behavior. Explain recent-history and separate memory behavior in
the existing Personalization panel; no new menu, data migration or automatic
memory grant. Exact native/model acceptance still requires fresh evidence.

References: [OWASP LLM01](https://genai.owasp.org/llm2026/llm012026-prompt-injection/),
[Ollama context length](https://docs.ollama.com/context-length).

P0.36 first candidate 2e7db3d: Linux and Windows foundational checks
passed. Windows package build, embedded import, canonical observation
passed, then the synthetic controlled-execution fixture failed before
real model tests (run 52522034645, artifact 18143419213 SHA256
`9c30e81d4364374393348c51436c2a7926519733ab2f3ccbda3855ee5fc2e720`).
Receipt: timeout expected, binary pin unverified observed, runner calls 0,
IPC calls 1, independent pin recheck refused. This is a pin preflight
failure, not a timeout or actual AURA permission failure. Source compares
path lstat and descriptor fstat ctime as though they mean the same thing.
[CPython issue 157671](https://github.com/python/cpython/issues/157671)
documents the different creation/change timestamps on Windows 3.14. This
is a concrete suspected root cause, not yet field-level proof from the
failed runner. Correct the comparison semantically: explicit birthtime
and nonzero device/file index, size, mtime, type, regular/non-reparse
across views; retain exact ctime comparison within each view before and
after reading and SHA-256 byte pin. No tolerance, bypass, retry loop,
grant, runner or authority change. Add synthetic cross-view negative
fixtures and a real packaged Windows metadata-change probe reporting
only equal/different timestamps and pin acceptance (no path, raw times
or credentials); actual qualification requires the fresh CI.

### P0.36 accepted — 29 Aralık 15:57 TRT

Corrected exact product [aa1a39c](https://github.com/TurkuazSoft/Nova10/commit/aa1a39cd78e183c6c8c9dc6fceab4235755317e6),
tree fe3c91354ccef8191dae0d74e870b5bc472fc0c9,
[CI 52523102055](https://github.com/TurkuazSoft/Nova10/actions/runs/52523102055) 4/4.
692 Python discovered, 691 pass and one existing skip; 48 Node, static,
TypeScript/Vite and actual paired Chromium synthetic transport pass.
Windows metadata probe PASS and path/descriptor ctime observed EQUAL on
this runner (the failed earlier runner's actual differing field is not
proven); seven controlled fixture cases and real native model and
identity/upgrade/rollback PASS. Actual model Qwen3:1.7b identity, save/reset
and no system transcript verified. Artifact 18146640244 outer digest
8f2ad2a7ed79878e30a02055cc2158772ddfbd9bce5c0344ef88a1293daca9b7;
ZIP SHA256 d6b51b59d79f4e31883de3aaad3c876d86ae4a4e169995c9ba22e2e273e5188d,
441 payloads verified; manifest 650b930218797ed42ba4307dc831b8c3195fb28d36f702a8388e1df816647677,
receipt e756f0b41710a28429dde6e1c70962f652947057dc603680cc1da511866936f7.
Delivered QA package; physical PC and actual AURA admission not verified.

Next owner request 29 Aralik 15:56 TRT: [Open WebUI feature gap and staged
development plan](openwebui-feature-gap.md). P0.37–45 extend existing
canonical product only; no new authority, release or parallel pipeline.

### P0.80 native paket regresyonu — Ask ve Reason ayrimi

6efa71e Windows paket adayi model varyanti kabulunde
`QA_DESKTOP_VARIANT_MODEL_FAILED_MODEL_NO_FINAL_ANSWER` ile durdu
(53223265138; PostgreSQL, native OCR, Linux/Windows genel ve dependency
kapilari basarili). Qwen3 1.7B / Ollama 0.40.26 varsayilan thinking
etkin oldugunda Ask token butcesi final metin olmadan bitebilir.
Kanonik yerel provider, kurulu digest ile bagli dogrulanmis `/api/show`
descriptor'inda yalniz gercek boolean false secenegi varsa Ask (Auto
normal sohbet dahil) icin `think:false` kullanir. Reason ayni
dogrulanmis on/effort kontrolunu, Work mevcut yapilandirilmis sonucu
korur. Eski, desteklemeyen veya effort-only motor icin off uydurulmaz.
Gercek final alamama hatasi, uzunluk siniri, digest degisimi/no-final
persist etmeme ve ham thinking gizliligi degismez. Yeni model veya
runtime varsayilan indirilmez. Windows exact paket CI yeniden
kosulacak; fiziksel kullanici kabulü ve production release degil.

Exact resmi Linux CPU archive ve registry modeli ile ayni sentetik
variant girdisinde kontrollu eski/yeni karsilastirma: 128 token /
temperature 0, eski implicit thinking `done_reason=length`,
128 token ve sifir final karakter, MODEL_NO_FINAL_ANSWER (86.38 s).
Yeni dogrulanmis false secenegi, ayni girdi/butce: stop, 2 token,
bos olmayan final (2.09 s). Varsayilan 512 token variant, Nova10
kimlik, proje ozeti ve profil tercihi icin ayri gercek final kabul
testleri de Linux'ta basarili; Windows exact paket kapisi ayri.
Bu sabit fixture olcumleri genel hiz garantisi degildir.
