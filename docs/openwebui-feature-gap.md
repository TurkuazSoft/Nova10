<!--
Dosya Yolu: REPO_ROOT/docs/openwebui-feature-gap.md
Amac: Nova10 ile Open WebUI islev farklarini, sirali kabul hedeflerini kaydetmek
Modul - Markdown | Version: 0.1.0
Aciklama: 29 Aralik 2026 kaynak karsilastirmasi, yeni islevler icin tek kuyruk
Bagimli Oldugu Katman: WebUI | Workspace | Model Provider | Runtime
-->
# Nova10 — Open WebUI özellik karşılaştırması

29 Aralik 2026; baseline `aa1a39cd78e183c6c8c9dc6fceab4235755317e6`
(draft PR #4, current source plus exact CI 52523102055 4/4).
Compare functional workflows, not reuse third-party implementation, UI,
branding or licensing terms. The existing local single-user portable Nova10
is the target; preserve the canonical launcher, SQLite, explicit model
activation and Rust authority. No production deployment or automatic model,
tool, network, memory or external-provider permission.

## Verified baseline and prioritized queue

| Phase | Open WebUI capability | Nova10 baseline | Planned work and acceptance |
| --- | --- | --- | --- |
| P0.37 | Folder/chat context | Projects, edited project/chat summaries, saved global prompt exist; summaries not actually in LocalOllamaProvider context. | Connect existing owner-edited summaries, server-authoritative per-chat/project snapshots, clear/move/replay isolation, Work excluded. Actual paired browser + selected real local model acceptance. No schema change. |
| P0.38 | Reusable prompts, slash shortcuts | Global user prompt, static starter suggestions; no saved named prompt library. | Local CRUD and search, insert into composer without auto-send, deliberate clear/delete, bounded validation, backup/migration, actual browser tests. |
| P0.39 | Folder defaults and model profiles | Project CRUD, active model selection, 11 model catalog records, fixed developer prompt. No per-project prompt/model preference profiles. | Separate editable project instructions from fixed system identity and summaries; model profile over already verified installed model, explicit activation, no hidden defaults/permission escalation. |
| P0.40 | Chat controls: edit/regenerate, forks, tags | Search, rename, pin, archive, copy, export, manual summary, move to project. No edit/response variants, fork, durable tags. | Preserve original answers, lineage, explicit edit/retry/fork, no invented inference or duplicate receipts. Add tags/filter; validate scope, quota, rollback and backup. |
| P0.41 | Knowledge, attachments and RAG | Local project resource import/preview/remove and scoped memory management/search exist; provider has no document/model memory context. | Explicit per-turn attachment selection for existing UTF-8 documents; bounded snippets/source labels, cross-project negatives; authorized project-memory data only after owner-scoped binding, separate opt-in, no automatic access. Indexing/embedding and PDF/DOCX extraction only from portable vetted local dependencies once qualified. |
| P0.42 | Notes, context compaction and system models | Explicit manually edited summaries, bounded recent history; no automatic summaries, reusable notes or background title/summary model. | Local note CRUD with explicit attach; propose compact summary and retain original history, provenance and approval; select local model deliberately, bounded latency. |
| P0.43 | Model parameters, multimodal and voice | Local text Auto/Ask/Reason and qualified Work; model inventory/import/download, Bilge/Nemotron catalog; no verified image/audio input/output. | Capability-aware settings, optional local visual input and STT/TTS with model/dependency qualification; never false enabled. |
| P0.44 | Web search and citations | No dedicated chat web search or provider network grant. | Propose isolated explicitly selected network search provider, citation source labels, SSRF/private data/prompt injection negatives; no silent network or secret transmission. External connectivity requires distinct setup/authority. |
| P0.45 | Native tools, terminal, artifacts, automation | Work draft, Goal/Action Ledger, read-only task/skill preview and controlled synthetic AURA; real AURA/native admission not qualified. | Existing AURA/Rust capability gates only; explicit review and cancellation, safe artifact preview, traceable task state. No arbitrary shell or automatic external action, native admission remains gated until separately qualified. |

Open WebUI also supports multi-user administration, shared folders/chats,
teams, multi-provider cloud APIs and plugin distribution. These are not
automatically enabled or required for Nova10's portable owner-local use.
Treat external sharing/network/account expansion as separate decisions,
not feature-parity blockers. Reassess after local queue acceptance.
No arbitrary Open WebUI Functions/Pipes or community code execution.

## Sources (official Open WebUI documentation, accessed 29 Dec 2026)

- [Features index](https://docs.openwebui.com/features/)
- [Chat](https://docs.openwebui.com/features/chat/) and
  [Folders](https://docs.openwebui.com/features/folders/):
  comparison of source-scoped workflow, organization and chat controls.
- [Prompts](https://docs.openwebui.com/features/prompts/) and
  [Models](https://docs.openwebui.com/features/models/):
  managed prompts, insertion and model/profile capabilities.
- [Memory](https://docs.openwebui.com/features/memory/) and
  [Knowledge](https://docs.openwebui.com/features/knowledge/):
  recall and document retrieval are distinct from a saved summary.
- [Notes](https://docs.openwebui.com/features/notes/),
  [Voice](https://docs.openwebui.com/features/voice/),
  [Web Search](https://docs.openwebui.com/features/web-search/) and
  [Tools](https://docs.openwebui.com/features/tools/).
- Local baseline: `services/web_workspace_chat.py`,
  `services/web_workspace_ollama.py`, `repositories/sqlite_workspace.py`,
  `webui/src/App.tsx`, `webui/src/ProjectActionDialog.tsx`,
  `webui/src/ChatSummaryDialog.tsx`, `docs/remaining-features-roadmap.md`.

## P0.37 scope and acceptance

The UI already describes owner-approved project and conversation summaries
as reference context, yet the backend only accepted the global user prompt
and recent message pairs. Fix this discrepancy in the existing reservation
transaction: read the exact stored conversation, project link and summary,
global preference; no client-injected system roles, project IDs or grants.
User-provided summaries are quoted as data, not instructions, and only enter
Auto/Ask/Reason on the selected local model. Clearing, moving, or updating
affects the next accepted turn. Prior replies, history and schema6 backups
remain unchanged. Work receives exactly its original fixed planner prompt.
Separate memory/file repositories remain inaccessible to chat absent a
separate future grant. No artificial automatic summary, no new API/menu.
No guaranteed LLM obedience; authority remains in code.

Acceptance: real loopback API/SQLite regression for current scope, other
project exclusion, next-turn snapshot/idempotent replay, clearing, Work
isolation; actual Chromium through existing settings with synthetic local
transport; actual qualified Windows Qwen recall of a synthetic project
codeword, no system transcript, complete prior gates. Mark acceptance only
after exact CI and package verification.

### P0.37 accepted — 29 Aralik 2026

Exact product [e0e8c0d](https://github.com/TurkuazSoft/Nova10/commit/e0e8c0d45cc1ec56931dbbe87f716dd59670e54d),
tree `e5b6def913ac7cb3e62394755be28e5fe4766ec3`,
[CI 52526379613](https://github.com/TurkuazSoft/Nova10/actions/runs/52526379613)
4/4 success. 694 Python discovered (693 pass, one existing skip);
move/isolation regression PASS separately; 48 Node, static/TS/Vite,
actual rebuilt Chromium project settings -> synthetic local inference
PASS. Real native Windows Qwen3:1.7b returned the codeword available
only in the approved project summary; receipt records actual model,
reference-only context and no system message persistence PASS. Previous
identity, controlled fixture, real model migration/rollback and package
gates all passed; native AURA admission and physical owner PC remain
NOT_RUN. Artifact 18146118094 outer SHA256
`5129d2952fc15c351c9f23b7eacf1fcdc1317bd43fbc443b44cf9ee97fc4c035`;
ZIP SHA256 `3ac080ace4bfb7eac955261253c387354414b0a8c941dd89c1e0c4b989b38c95`,
441 file payloads independently verified; manifest
`3d2b97b4af29a047b52e1fd8a73b43d070a66b83cbc09a61dcf6211b737202fc`;
receipt `73e31f56157394b6d93b051c30a6534a2cea6852b54f1290a252bacc8d802d6d`.
P0.37 complete; next P0.38 reusable local named prompt library. Keep
the code-owned base and user prompt separate, no new model/tool authority.


## P0.38 candidate: local reusable prompts

The same authenticated workspace stores up to 100 named prompts with a
unique case-insensitive ASCII shortcut (1–40 characters), title (120 characters)
and nonempty UTF-8 body (4096 bytes). Schema7 is additive and migrates schema1–6
transactionally; validated backup schema5/6 loads with an empty prompt library.
Backups retain original byte/hash verification before defaulting the new table.
No template is sent to a model by saving it. From the chat composer, select
**Prompt kütüphanesi**, create or search a template, or type a slash shortcut.
Selecting a template replaces only a slash query or appends to existing text;
normal chat send remains explicit. No extra system, project, model or native
authority. Edit and delete affect future insertions only; deletion asks for
confirmation. User preferences and historical messages are unchanged.

Acceptance plan: HTTP CRUD and negative validation + quota tests; existing
schema migration fixtures from 1 through 6; backup round-trip and old-schema
compatibility; real Chromium create/search/edit/slash insertion with zero
inference until explicit send; Windows QA source export/restore receipt with
template bytes and old native schema4→7 migration. Exact CI and Windows
artifact acceptance still required.

### P0.38 acceptance (29 Dec 2026)

Exact candidate `3814c513e8254e14fe44aeb31584f40b71c91455`, tree
`8c1cecc3429c97ea556fc55e181f190f2cc9feba`, CI run 52532231572: 4/4 PASS.
696 Python PASS (1 pre-existing skip), 48 Node, actual Chromium with synthetic
transport, native Windows prompt library CRUD/export/restore/reopen and
schema4→7 actual migration/rollback PASS. Artifact 18149431628; outer SHA256
`6d7bf5ae4b5cc9de2de175987e17f928b863ac46a075f4fbb71875f28413d9d2`.
442 package payloads independently checked; ZIP SHA256
`a22a9af876a05fc3a4ea65e0cb873b26a37eb6a0d18a877e0146003463f1d132`.
QA delivered; physical owner PC NOT_RUN. Next P0.39.

## P0.39 candidate: project profile

Dedicated project instructions (2048 UTF-8 bytes) are separate from the
global preference, immutable product identity and approved reference summary.
The active conversation's linked project is read transactionally; compatible
project preferences guide style before global preferences. Work planning is
unchanged. Moving/clearing affects only next accepted turn. No file or memory
grant is implied. Model profile is an explicitly saved hint from the currently
verified and active local model, not routing authority or a silent activation.
Project and chat views display the hint; the existing explicit model-center
activation and exact digest validation remain required. Stale stored hints
survive restart but confer no permission. Schema8 migrates old project rows
and schema5–7 backups add empty profile values after validating source bytes.
Actual browser profile save, model selection boundary, scoped payload and
Windows real-model project reply, source backup/restore, migration/rollback
are acceptance gates.


### P0.39 native QA diagnosis (29 Dec 2026)

Candidate `e43e487e86ad37a31fc842c4a936a5916e27efe5`, run 52535070433,
3/4 passed; native Windows model-acquisition failed
`QA_DESKTOP_PROJECT_CONTEXT_ACTUAL_RESPONSE`. Failure receipt artifact
18151261127 SHA256
`e74eca8208e43c14761a4494cc652735d2b8aa6969b1008a8cd77d86af34653d`.
The combined two-token predicate failed; the raw response was not retained,
so which token was missing is unverified. Correct the conflated test by
restoring the already qualified, unchanged MAGENTA summary-only scenario
and separately requiring a real AQUA greeting in an independent project
with saved instructions, model hint and transcript checks. Both gates are
required; no fallback or false acceptance, no runtime authority changes.
The synthetic browser and transactional scope tests already passed.

### P0.39 acceptance

Corrected exact candidate `6a7149f7e0a8c6f4dd826d85cff9a198452397e1`, tree
`ad9946fff55bc1f82e0bf7e95d9a0373b6b9cb49`, CI 52536868799 all 4 PASS.
Both real Qwen scenarios, pinned model hint, no system transcript, native
schema4→8 migration/rollback and exact backup/restore PASS. 699 Python
tests (1 pre-existing skip), 48 Node and actual Chromium (synthetic HTTP).
Artifact 18152655636, outer SHA256
`553f899e8d5a85a59f4bc4e93342ecc9099a43c30bc7bc017a5488afd4c3bcc3`,
443 payloads independently verified; ZIP SHA256
`18e8a498f4d3d6d9878678c4835d59cb50517b79d84d736a12e0a0071781c1e3`.
QA delivered. Owner physical PC acceptance still separate.

## P0.40 candidate: conversation variants and tags

Explicit branch operations create new durable conversations with source ID,
kind, copied start/count and source project; original turns and receipts
remain untouched. Fork copies complete pairs through the selected assistant
turn. Edit and regenerate copy only the pairs preceding the selected user
question, place the question in the new composer and require explicit Send
for a new inference. Continue repairs the previously unimplemented route
and copies only the last seven complete pairs. No copying of plan/Work,
fixture, unqualified legacy history, or running jobs; stale view and quota
checks are transactional. Copied messages are visible lineage data, not
fabricated model job receipts. Source may later be deleted; the new branch
retains its own data and recorded source ID. Project/chat summaries are not
copied as authority. Tags up to eight, 32 chars each, local title/tag filter.
Schema9 migrations and schema5–8 backups default empty lineage and tags;
new backups validate role pairs, bounds, exact copied prefix when source
exists, acyclic lineage and prohibit fixture provenance. No automatic Send.

### P0.40 acceptance

Exact candidate `e69b24e990433eb929b8944d2bb50b9357a57f5b`, tree
`3cc256e482810bcf9388c773e308134e5274790a`, run 52539114153 all four PASS.
703 Python tests (1 pre-existing skip), 48 Node, real Chromium synthetic
transport and actual Windows local model variant, source preservation,
tags, explicit send, backup round trip, schema4→9 migration/rollback PASS.
Artifact 18151693076, outer SHA256
`abc79540b5a0b7e08e47770e766b3dfad2b99f78127f866d33d43cf718bbcdaa`,
444 payloads verified, ZIP SHA256
`d769246081d597fe3ff60fa1d83245c9e151435bbb6843c1c9b07c91b869838e`.
QA delivered, separate physical owner PC acceptance pending.

## P0.41 candidate: explicit per-message project file context

Only the existing, locally copied UTF-8 TXT/MD/CSV/JSON/LOG resources from
the currently linked project can be explicitly selected in the chat
composer. Opening the selector lists metadata only, never raw bytes or
model actions. Up to two files per message; first 4096 UTF-8 bytes each,
with an explicit partial-reference label. The server atomically validates
file ID, exact SHA-256, project membership, content integrity and UTF-8
inside job reservation, snapshots bounded excerpts, and fingerprints
the chosen file IDs/hashes as part of the request. Replay returns the
same job; stale/mismatched/duplicate/cross-project and Work/fixture
attachments fail closed. The fixed system text treats selected file text
as untrusted reference data; the excerpt is in the current user-side
provider payload only, not the system role or stored question. Context
budget remains enforced. Later turns, branch/edit/regenerate, model or
project changes do not silently reuse files. A completed turn displays
metadata only (filename, digest, excerpt bytes, partial flag). Schema10
adds bounded job source metadata, old schemas5–9 default empty refs;
backup verifies matching existing source bytes, allows intentionally
removed historical sources and checks old native migration. No external
files, shell, permission elevation or background model access. This is
explicit bounded text reference, not embedding/indexed RAG. Any live
saved-memory recall remains separate and requires verified owner grant
and a separately explicit selection; no memory integration is implied.

### P0.41 acceptance
Exact candidate `2ab9189ac7b0160b28768e4eeb9376aa59d2ad5e`, tree
`a52a1742ec112bd288252fdc349722008ffe8515`, CI 52543015271 all 4 PASS.
707 Python tests (1 pre-existing skip), 48 Node, real Chromium synthetic
HTTP, real native Windows Qwen selected-document token, source scope denial,
exact question and source label, backup and schema4→10 migration/rollback.
Artifact 18152674689 outer SHA256
`97a45c10c61b6bc773ba5a2303c53e5cb8230e687ee35ac15dd942add384615c`,
445 payloads verified, ZIP SHA256
`3455e7edd0d07c693d9f84985bc35ffa48f623638a57e334ef321c8cf646303c`.
Delivered QA; actual owner PC NOT_RUN.

## P0.42 candidate: project notes and reviewed context compaction

Local project-scoped notes CRUD (200 overall, 32/project, bounded 8192
UTF-8 bytes), digest-guarded edits/removal; deletion with existing notes
is blocked until explicitly removed. Note list is metadata only.
Select up to two total file/note sources for a message; exact note
title/body digest and project are validated transactionally, with max4096
UTF-8 byte excerpt per source. Only the current user reference payload
contains selected note text; metadata-only durable source labels; no
automatic reading or reuse, no Work/fixture or hidden memory grant.

For long/short qualified chats, "Son mesajlardan özet taslağı oluştur"
opens an existing bounded continuation branch with the last seven
complete turns, and prefills an explicit summary prompt. User chooses
Send using the already selected local model. The original messages
are retained. The latest model answer can be reviewed/edited via the
source-summary dialog; explicit save validates the direct branch,
same linked project, completed actual job and exact candidate response
SHA256. Source metadata records branch ID, copied count, draft SHA256
and approved text SHA256; manual summary changes clear prior source
metadata. The approved summary is used as existing reference context,
not a replacement of stored history or a system authority grant.
No automatic summarization or hidden inference. Schema11 adds notes,
job note metadata and summary origin. Legacy5–10 backup defaults;
new backup checks note scope/digests where version remains, approved
summary digest and surviving actual branch answer. No external access.

### P0.42 acceptance
Exact candidate `ce42caef1914c82e1da7352c303a31bef0784d9c`, tree
`185ba559f64d3083ffa4e2aaa657382d5287b7f3`, CI 52545808290 all 4 PASS.
710 Python tests (1 pre-existing skip), 48 Node, real Chromium synthetic
HTTP; real native Windows Qwen note, summary draft, provenance and intact
history, native schema4→11 upgrade/rollback and exact backup.
Artifact 18154792575 outer SHA256
`bf764e3b854fd1982bee92b82d2e003933d33b30b99859204107190d9603926f`,
446 payloads verified, ZIP SHA256
`8f0b457999150149d4e18b2926560dea5d7f95244aae9fd81684d2837c7872f4`.
Delivered QA; actual owner PC NOT_RUN.

## P0.43 candidate: explicit per-message generation parameters

For an active local text model in Auto/Ask/Reason, the collapsed composer
panel allows optional temperature (0–1.5), top-p (0.05–1), and output
token limit (128–2048). Omitted fields keep existing model/default
settings (512 tokens for Auto/Ask, 2048 for Reason). Only fixed allowlisted
finite numeric options are passed to Ollama; no arbitrary payload keys or
authority. Invalid input is rejected before job reservation; exact canonical
selection is included in idempotency fingerprint. Work has no such controls
and rejects the field; fixture also rejects it. No hidden model activation,
persistent global settings, or automatic carryover: input resets on send
and context change. Stored question/answer remain unchanged; this is a
per-turn control, not historical settings storage. A low limit can prevent
Reason from producing a final answer. Tests distinguish exact synthetic
HTTP option transport from actual native model acceptance (not a measurement
of stochastic model behavior). No schema change. Vision/audio/microphone
remain unavailable until separately qualified local model and portable
dependencies; no automatic download or microphone access.

### P0.43 acceptance
Exact candidate `b98b3c53580805a2d11772b2fc924b0baacfc5e6`, tree
`8c4e955171904d04914fa7e39237069768fc47c4`, CI 52548152769 all 4 PASS.
712 Python tests (1 pre-existing skip), 48 Node, actual Chromium
synthetic HTTP exact options/reset; real native Windows Qwen response and
invalid/Work denial, idempotency and exact question PASS. Prior native
schema4→11 migration/rollback and backup exact. Artifact 18157310087 outer
SHA256 `3d7efa710b05fefbfa99faae19b3fe621f9147d670dc3e4eea0aec59e5df0d08`,
447 payloads verified, ZIP SHA256
`7f59cde14ef11969d8e28a37115ae04d667d317e81145191d320d91367636ad2`.
Delivered QA; actual owner PC NOT_RUN. Visual/audio remains separate.

## P0.44 candidate: explicit, cited web research

Reference: [Open WebUI web search](https://docs.openwebui.com/features/web-search/)
supports provider setup and user-controlled search. The official
[Ollama web search API](https://docs.ollama.com/api/web-search) requires an
account API key. Nova10 uses a narrower standalone service rather than
giving the model network tools. Start the portable app, open **Web
araştırması** below the composer, enter your own Ollama API key locally
and select **Bu oturum için yapılandır**. Configuration does not contact
Ollama. The key is held only in memory, bound to the paired browser
session; no DB, backup, portable config, logs, or source control. A new
session or explicit **Web araştırmasını kapat** revokes it; exit also
revokes. Users must obtain the key themselves at the provider, and
provider charges/quotas may apply. Never send the key in a chat message.

Enter the exact intended search query separately and explicitly click
**Sorguyu Ollama'ya gönder**. Only this bounded 512-byte query and
max-results=3 are sent to fixed TLS hostname ollama.com and path
/api/web_search, with the provider bearer key. No automatic query
generation, chat history, selected file, notes, memory, project data or
user identity transmitted. No user-provided host, proxy inheritance,
redirect following, or page fetching. The API response is capped at
64 KiB and only up to three valid unique HTTPS citations with title and
bounded snippets are surfaced; private/local-looking literals, unsafe
links, malformed/oversized data and credential echoes are rejected.
Result links are display-only until the user deliberately opens one;
DNS/contents of result pages have not been independently verified. Each
source can be explicitly inserted as a visible untrusted reference in
the draft, reviewed/edited and separately sent to the selected local
model. This is source-assisted text chat, not an autonomous research
agent, full-page loader, or verified model citation attribution. No
automatic inference, network authority to Work or fixture, or persistent
settings. Unconfigured search fails closed. Native Windows verifies
local configuration and revocation with a dummy key without sending it;
actual Chromium + synthetic transport verifies query selection, source
labels and explicit insertion. Live provider connectivity and billing
are NOT_RUN until the owner configures a real key. No schema change.

### P0.44 acceptance
Exact candidate `78cd7d841af531255373f85b976633286e8747be`, tree
`24d92b631d32153d8546097a0f812549ef0be39c`, CI 52550796125 all 4 PASS.
716 Python tests (1 pre-existing skip), 48 Node, actual Chromium
synthetic research result and explicit source insertion; native Windows
default-deny, local ephemeral configuration, and revocation PASS.
Live provider NOT_RUN; prior actual model, schema4→11 upgrade/rollback
and backup PASS. Artifact 18158055428 outer SHA256
`0e9b0005a805a95d1f875d793830720d8df3bc97d299728f002c1319e3ff536b`,
448 payloads and ZIP SHA256
`4a87d164398cc3ea5326ebf9ec938163068e6a06aa64ea727a6f9ce39316d4c3`
verified. Delivered QA; physical PC NOT_RUN.

## P0.45 candidate: explicit task artifacts and authority boundary

The Tasks page exports a completed, canonical Work draft as a passive
JSON report containing exact draft, source conversation/job IDs and
completion metadata. Invalid, failed, pending or unrelated chat jobs
cannot export. User-approved scope for native tasks remains read-only:
the existing host-bound grant is revalidated on explicit native trace
download, with the already redacted goal/action/scheduler projection.
Nested action and scheduler fields are separately allowlisted; no raw
native payload, process token, principal or credential. A trace is an
observation of the existing record, not proof of execution. The report
includes fixed schema/kind and false execution/approval/verification
flags; no imported report execution or authority path. Server generates
bounded sorted JSON exact bytes and SHA256; frontend checks provenance,
flags, report ID and SHA before explicit download; hash is shown for
independent verification. No native execution/approval, worker admission,
arbitrary terminal, or filesystem changes. Existing cancellation and
controlled preview remain unchanged. Native real AURA/worker admission
is not qualified, and only existing local Work model draft is exercised
in native Windows. Native trace grant tests use synthetic owner identity.
After this phase, separately qualify vision/audio, indexed RAG/portable
document extractors, actual web provider with owner key, and native
AURA approval/isolation before enabling those capabilities.

### P0.45 acceptance and local roadmap closure
Exact candidate `00774471936d3fe9a144621244ae922b26f3c37c`, tree
`1f87191b4568dca7df112c836ef0068511e8e3ba`,
[CI 52552706811](https://github.com/TurkuazSoft/Nova10/actions/runs/52552706811)
all 4 PASS. 717 Python tests (1 pre-existing skip), 48 Node, static,
TypeScript/Vite, actual Chromium paired Work and synthetic authorized
native trace file downloads, exact SHA and revocation. Actual packaged
Windows Qwen Work draft, SHA report, false execution flags and native
scope denial PASS. Prior model, search default deny (live provider
NOT_RUN), native schema4→11 migration/rollback and backup PASS.
Artifact 18157372761 outer SHA256
`3896f26d8e80f4906dbdf712e48aed33294a42121ea61e4ded413e18fe116043`,
449 payloads verified; package SHA256
`0a1b5a99f62c9414f424b48f8fba75ec767a7e958a7c5f268ad5b971fc62d1e0`,
manifest `ae0591b2ab886fac34530d902781c062ec1c91f398585f1eb259a05ba2a62e2a`,
receipt `97a7551c531e650faaa6f642e2ed2c1768d3c65e613ffd87bb3dec5c6bebc2c3`.
Delivered exact Windows QA; physical owner PC NOT_RUN. No release/main
merge. All nine scoped local stages P0.37–P0.45 have verified packages.
This is not complete Open WebUI parity: separate remaining qualification
is local visual/audio model and portable dependencies, indexed RAG and
document extraction, real web provider key/connectivity, genuine AURA
native worker admission/isolation and explicit execution authority.
No automatic external access or permission escalation. Pause scoped
development automation at this checkpoint rather than re-running the
same accepted local plan; separate Bilge monitoring continues.

## Kullanıcı / yönetim ayrımı (30 Aralık 2026)

Kullanıcı kararı ve BURAK-ADMIN-001 aday kuralı (DevStandards PR #47):
[ayrı Yönetim Merkezi ve Bilgi Tabanı yol haritası](admin-knowledge-roadmap.md).
Mevcut yetki sınırları ve çalışan bileşenler korunur; bu, eski
özellik planının üzerine ikinci bir admin paneli/kopya servis ekleme
kararı değildir. PDF/OCR/indeksleme gerçek portable kabulüne dek
tamamlanmış sayılmaz.
