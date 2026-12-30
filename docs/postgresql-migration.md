<!--
Dosya Yolu: REPO_ROOT/docs/postgresql-migration.md
Amac: Nova10 PostgreSQL gecis ve sistem/kullanici veri ayrimi
Modul - Markdown | Version: 0.1.0
Aciklama: Karar, mevcut kaynak envanteri ve kabul kapilari
Bagimli Oldugu Katman: Repository | Runtime | Authorization
-->
# Nova10 — PostgreSQL geçişi

31 Aralık 2026: Kullanıcı MySQL yerine PostgreSQL'i seçti. OCR, Web
Search ve headless Chromium görevleri korunur. Mevcut SQLite kayıtları
kaybolmadan taşınacak; bu doküman veritabanı kurulumu veya migration
kanıtı değildir. Nova9 salt okunur, canlı ortam/main/release yok.

## Goal / kanonik akış

Tek Nova10 portable uygulaması, tek PostgreSQL sunucu instance (veya
yetkili mevcut sunucu), ayrı kullanıcı ve yönetim veri sınırı, gerçek
PostgreSQL repository uyumu ve kontrollü migration/restore. Mevcut
Yönetim Merkezi ve kullanıcı ekranları korunur; yeni launcher, ikinci
admin uygulaması, global servis/registry/PATH yok. Model yetkisi artmaz.
PostgreSQL ve driver doğrulanmış stable sürümlerle sabitlenir.
[Resmî Windows binary ZIP](https://www.postgresql.org/download/windows/),
[EDB binary archive](https://www.enterprisedb.com/download-postgresql-binaries)
kaynakları; Windows gerçek portable kabulü ve runtime lisans/inventory
zorunlu. Linux gerçek PostgreSQL testi ayrı. pgvector ileride isteğe
bağlı; temel exact OEM için Qdrant/embedding zorunlu değildir.

## Kaynak envanteri (exact 0d45df0)

| Alan | Gerçek mevcut kaynak | Hedef ve koruma |
| --- | --- | --- |
| Native control/authority | tools/runtime_composition_root.py, config.sqlite.database_path; principal, goal/assignment/admission/plan/completion, action ledger, command, plugin, worker, lease, scheduler, semantic milestone repository | system; mevcut atomik authority/recovery/idempotency ve fail-closed kurallar aynen; ek yetki yok |
| Workspace | tools/workspace_storage.py, repositories/sqlite_workspace.py, workspace.sqlite3 (schema 12); projects, conversations, messages, chat_jobs, workspace_settings, project_files, prompt_templates, project_notes | data; kullanıcı UUID, gerçek soru/cevap, dosya hash, tarihçe ve backup korunur; sistem ayarı ise sahiplik incelemesiyle ayrılır |
| Persistent memory | tools/project_memory_storage.py, repositories/sqlite_project_memory.py, sqlite_memory_sweep.py, project-memory.sqlite3 (opt-in) | data; izin/consent, kayıt sahipliği ve sweep bağımsız test; sessiz enable yok |
| Knowledge | tools/runtime_composition_root.py, repositories/sqlite_knowledge.py, knowledge.sqlite3; collections, documents, pages, page_revisions | data; exact source bytes/hash, original text, correction chain, owner/grant ve backup/restore korunur; OCR sürümü ayrı |
| Admin/identity/config | Existing AdminPanel, web + paired controller guard, native principal, runtime provider/config | system; mevcut account/config storage kaynak incelemesi tamamlanmadan tablo veya biçim varsayma; credentials mevcut secure store, plaintext DB/log yok |

Doğrudan SQLite referansı taraması repositories altında 22 Python
kaynağı, services altında 1 ve composition root altında 1 buldu.
Bu sayı kaynak referansıdır, tablo sayısı veya tamamlanmış adapter
envanteri değildir. Workspace ve knowledge'da PRAGMA user_version/
application_id/foreign_keys, sqlite_master, SQLite transaction ve
lastrowid gibi davranışlar var. PostgreSQL migration version ledger,
parametrized SQL, RETURNING, explicit constraints ve transaction
conformance gerekir; SQL metnini mekanik değiştirip PASS sayma.

## Önerilen ilk teknik aday

Open WebUI'nin [gerçek şeması](https://docs.openwebui.com/reference/database-schema/)
tek ana SQLite/PostgreSQL, user/chat/config ayrı tablolarda ve opsiyonel
vektör storage ayrı. Nova10'da kullanıcı özel verisi ile instance
yönetimi ayrı tutulmalı. PostgreSQL [database/schema ayrımı](https://www.postgresql.org/docs/current/manage-ag-overview.html)
ve [şema yetkileri](https://www.postgresql.org/docs/current/ddl-schemas.html)
nedeniyle ilk aday **tek cluster, tek nova10 database, iki ayrı system
ve data şeması**: ilişkili account/owner/authority işlemleri gerektiğinde
aynı transaction ve foreign key kullanabilir. İki fiziksel database
daha güçlü bağlantı izolasyonu sağlar ama cross-database FK/atomik
transaction ve bağımsız restore/reconciliation maliyeti getirir; gerekirse
ayrı candidate ölç. Nihai sınırı gerçek repository sahiplik analizi,
kullanıcı ayrım isteği ve test sonucu belirler. Her iki durumda ayrı
roles/service logins, explicit grant, no implicit public CREATE,
restricted search_path, app non-superuser/no DDL, migration role ayrı;
user ID/tenant check ve gerekirse RLS eklenir. Admin UI erişimi kişisel
sohbeti otomatik okuma yetkisi değildir. Testler cross-scope reads,
writes, privilege escalation, transaction atomicity ve stale grant'i
gerçek PostgreSQL'de reddetmelidir.

## Sıralı çalışma

1. Stable sürüm/driver/ABI/lisans/SBOM ve exact artifact SHA. Portable
   runtime/postgresql/ ayrı, private data root ayrı (workspace değil).
   Testte benzersiz loopback port ve owned process, random credentials,
   system service/registry/PATH değişikliği yok; mevcut cluster'a
   çakışma/overwrite yok; temiz kapanma ve yeniden açma.
2. Disjoint scope role/schema negative tests, explicit UTF-8, collation,
   IDs, binary hash, time, monotonic receipt semantics. Gerçek PostgreSQL
   transaction tests; test-only synthetic schemas, no production write.
3. Bounded repository adapter (knowledge ve workspace en erken aday),
   existing Python interfaces and typed service error mapping. Native
   authority, idempotency, plan/worker/memory semantics independent
   conformance. Existing auth and native guard preserve, no broad grants.
4. SQLite source read-only consistent snapshot, dry-run exact counts,
   per-table canonical digest, relationship and version verification.
   Preserve IDs, record times, blobs, corrections, action authority.
   Staged PostgreSQL data, atomic validated migration as applicable;
   both scopes consistent snapshot, explicit cutover, rollback and
   reconciliation; do not silently downgrade or dual-write.
5. Real Windows portable open/read/write/close/restore and migration,
   Linux real PostgreSQL conformance, auth/role UI, exact OEM, backup,
   local permissions, restart, fail/revoke. pgvector later only with
   exact source-built pinned extension and native compatibility tests.

**Durum:** PLAN; PostgreSQL product adapter, real PostgreSQL instance,
migration, pgvector ve portable Windows acceptance NOT_RUN. Önceki
SQLite native package ve OCR local proof ayrı; hiçbir kullanıcı verisi
değişmedi.
