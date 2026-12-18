<!--
Dosya Yolu: REPO_ROOT/docs/project-memory-integration.md
Amac: Kanonik Nova10 runtime kalici hafiza entegrasyon kaydi
Modul - Markdown
Version: 0.1.0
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
