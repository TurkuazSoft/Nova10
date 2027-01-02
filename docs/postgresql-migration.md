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

## Open WebUI kaynak deneyimi — 31 Aralık

Güncel upstream exact commit
[8f8ff29](https://github.com/open-webui/open-webui/commit/8f8ff29b4c6e869049ccc915b2d73ab5ff3f03d4),
resmi [şema](https://docs.openwebui.com/reference/database-schema/),
[ölçekleme](https://docs.openwebui.com/getting-started/advanced-topics/scaling/),
[migration](https://docs.openwebui.com/getting-started/advanced-topics/database-migration/),
[backup](https://docs.openwebui.com/tutorials/maintenance/backups/).
Mimari deneyimden yararlan; uygulama kodunu kopyalama.

| Gözlem | Nova10 kararı / kabul |
| --- | --- |
| [DB adapter](https://github.com/open-webui/open-webui/blob/8f8ff29b4c6e869049ccc915b2d73ab5ff3f03d4/backend/open_webui/internal/db.py): psycopg 3, ayrı süreç başına pool, kısa session/transaction, mevcut aktif transaction paylaşımı | Mevcut repository interface koru; küçük bounded pool ve toplam connection budget. Model/network/OCR sırasında DB transaction tutulmaz. Cancel/restart ve pooled role/owner isolation test. Async rewrite/Redis/PgBouncer ancak ölçülmüş ihtiyaç. |
| [Config](https://github.com/open-webui/open-webui/blob/8f8ff29b4c6e869049ccc915b2d73ab5ff3f03d4/backend/open_webui/models/config.py): her ayar kendi kayıt anahtarı, atomik upsert | Typed per-key instance/user ayarı, güvenli precedence, concurrent update/version, no plaintext credential export. Export Config'in secret içerdiği upstream uyarısını Nova10'a taşımama. |
| [ChatMessage](https://github.com/open-webui/open-webui/blob/8f8ff29b4c6e869049ccc915b2d73ab5ff3f03d4/backend/open_webui/models/chat_messages.py): mesaj başına satır, meta-only projection, chat/parent ve user/time indexes | Mevcut normalized messages ve exact question/answer receipt korunur; user/conversation/sequence index, bounded page/list projection, kaynak revision/hash ve idempotency, no chat-wide JSON blob. Bounded flexible metadata JSONB, exact bytes/hash ayrı. |
| [Resource grants](https://github.com/open-webui/open-webui/blob/8f8ff29b4c6e869049ccc915b2d73ab5ff3f03d4/backend/open_webui/models/access_grants.py): normalize owner/group/resource grant | Owner identity ve explicit read/write source scope, no default public/admin bypass, no imported rights. PostgreSQL [RLS](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) defense in depth: app not owner/superuser/BYPASSRLS; default deny/USING/WITH CHECK; connection reuse tenant leakage test. |
| [Chat migration](https://github.com/open-webui/open-webui/blob/8f8ff29b4c6e869049ccc915b2d73ab5ff3f03d4/backend/open_webui/migrations/versions/8452d01d26d7_add_chat_message_table.py): stream old rows in 1000 fetch batches, bulk insert 5000 messages | Prior user-reported OOM prompted bounded processing pattern; require bytes/rows caps, staged import, resumable checkpoint, one migration writer, preserved counts/digests/IDs/refs. Upstream may skip/normalize invalid legacy records; Nova10 explicitly quarantine/report and keep original, no silent loss. Real large synthetic RSS/duration/cancel/rollback and schema-head mismatch deny. |
| File metadata plus separate storage, knowledge/file relation, memory explicit/context & folder ownership, independent derived vector indexing | Keep exact source bytes/hash and revisions currently stored in SQLite initially; only consider immutable content-addressed blob storage after measured load. B-tree exact OEM with owner/collection/page revision, full text optional; pgvector later scoped recall/latency, never fuzzy OEM substitute. Derived index rebuilt or invalidated on edit/delete/revoke. |
| [PostgreSQL dump snapshot](https://www.postgresql.org/docs/16/backup-dump.html): multiple databases lack synchronized pg_dump snapshots; global roles not in per-DB dump | One DB system/data schema candidate reinforced by account FK, atomic revoke, backup consistency. Separate roles and tightly qualified schema names; role/extension manifest and actual restore; physical separation only if proven necessary. |

## Kullanıcı taşınabilir verisi — açık kullanıcı onayı 01:10

Kullanıcı Ayarları > Veriler, kendi kayıtlarını indirebilme ve yeniden
yükleme. Yönetim Merkezi > Sistem Bakımı ayrı, yalnız gerçek system
yetkisi. Mevcut schema12 `services/workspace_backup.py` fixed table
manifest, digest, reference/quota ve controller inspect/restore
akışlarını genişlet; tek-paired mevcut yedeği multi-user sahibi
varsayarak sunma. Kullanıcı scope export kişisel ayarlar, sohbet,
projeler, dosya/not/prompt, izinli personal memory ve kendi knowledge/OCR
orijinalleri/düzeltme tarihçesi; ortak belge erişimi sahiplik veya export
yetkisi değildir. Exact source/IDs korunmalı; completed history
pasiftir, pending jobs ve execution authority geri yüklenmez.
Kimlik/parola hash, session, grants/roles, global/panel config, audit,
provider/API key, system prompt veya native authority dahil edilmez.
Bundle version/checksum, limits, immutable provenance, explicit preview
and confirm, no overwrite by default, authenticated destination
owner bound server-side, no imported owner/credential, ID collision
preserve or explicit deterministic remap with references. Malformed
bundle, SQL/script/path/zip bomb and forged/cross-user records denied.
Large bundle bounded streaming with legacy compatibility; distinct
system backup, per-user export never raw DB dump. Real PostgreSQL
roundtrip of two isolated owners, deny A/B cross-data, import
duplicate/stale and rollback, user ownership unchanged. Migration to
PostgreSQL and export/restore acceptance not yet implemented.

## Schema 13 hazırlığı (31 Aralık)

SQLite legacy schema12 üzerine additive messages.knowledge_citation_json
aday geçişi: kaynaklı model metni ve tarihsel kaynak kimliği ayrı.
PostgreSQL data şemasında mesajın owner kimliği ve typed citation
aynı transaction'da korunmalı. İçe aktarılan kaynak kimliği herhangi
bir koleksiyon grant'i veya canlı erişim hakkı değildir; kaynağı
açmak için current owner/grant ve hash/revision ayrıca doğrulanır.
Gözcü sistem gözlemleri yalnız system şeması; Veri Seti Merkezi
owner scope ve açık export izni ile ayrı. Bkz.
[gelecek özellikler](future-owner-features.md).

## Gerçek PostgreSQL 17.12 izolasyon fizibilitesi — 03:03

[verify_postgresql_owner_boundary.py](../tools/verify_postgresql_owner_boundary.py)
gerçek, geçici, rootless Linux PostgreSQL kümesi ile çalıştırıldı:
Debian PostgreSQL 17.12 (17.12-0+deb13u1), loopback, SCRAM,
açık bin/share/library yolu, rastgele test parolaları ve boş sentetik DB.
Sistem/kullanıcı verisine veya kurulu DB'ye bağlanılmaz.

- İki schema, ayrı login rolleri, NOLOGIN schema sahibi; FORCE RLS,
  default deny. Transaction-local owner bağlamı aynı bağlantıda commit
  ve rollback ardından temizlenir. Global owner/proje id karışmaz.
- `(owner_id,id)` anahtar + `(owner_id,conversation_id)` FK: başka
  sahibin sohbetine mesaj ekleme, owner değiştirme, diğer kullanıcı
  update/delete, yetkisiz schema/DDL/SET ROLE reddedildi; kendi
  create/read/update/delete ve join gerçek DB'de çalıştı.
- Sadece seçili owner'ın ID/label/message/citation örneği JSON export;
  sistem/kimlik/şifre/izin yok. Sınırlı sentetik import shape ve
  ilişki kontrolü, preview SHA, değişen/bozulmuş payload reddi;
  hedef owner bağlamı server tarafında bağlanır, imported owner yok.
  Aynı owner içinde mükerrer ID overwrite edilmez; ikinci statement
  çakışırsa ilk insert dahil bütün transaction geri alınır.
- İki schema birlikte pg_dump/pg_restore, kullanıcı verileri ve
  kaynak kimlikleri birebir, RLS ve sistem rol sınırı restore sonrası
  da doğrulandı.

GUC yalnız **güvenilir server** transaction'ı tarafından belirlenebilir;
bu RLS modeli data rolünün parolası çalınırsa veya kullanıcılar serbest
SQL çalıştırabiliyorsa güvenlik sınırı değildir. Ürün için parametreli
SQL, server-authenticated owner, connection checkout reset ve en az
yetki gerekir; hiç bir istemciye DB kimliği veya GUC kontrolü verilmez.
Sentetik citation fixture ürünün schema13 citation contract'ı değildir;
gerçek adapter aynı typed citation codec ve migration kurallarını
kullanmalıdır. Linux test dört grup PASS; PostgreSQL ürün adapteri,
gerçek kullanıcı import/migration, Windows portable, CI gate ve
gerçek kullanıcı kabulü **NOT_RUN**. Sonraki: gerçek repository
adapter tasarımı + exact parity, migration ve portable Windows.

Schema14 aday: `messages.completion_status` optional typed length
cutoff; PostgreSQL data adapter exact raw answer, citation and
completion status aynı transaction/owner scope içinde saklanmalı.
Historical empty means unknown/no recorded cutoff, no false full
answer confirmation. Migration/export/fork/restore lossless.

## Gerçek Python sürücü adayı — 31 Aralık

Linux rootless PostgreSQL 17.12 testine isteğe bağlı `--python-driver`
kapısı eklendi; normal uygulama/SQLite başlangıcı değişmez. QA modülü
`tools/postgresql_driver_qa.py`, sentetik mesaj şemasında yalnız sınırlı
parametreli read/update/create işlemleri sunar. Server fixture bağlamı
opaque binding ile owner UUID'ye eşler, client owner alanı yoktur.
Connection aynı anda tek transaction; işlem başlangıcında bağlam boş
olmalı, sonunda bağlam yeniden doğrulanır. Revocation rollback,
cross-owner update/FK rejection, commit/rollback sonrası farklı sahip,
parameter injection fixture ve persistent GUC poison durumunda connection
kapatılması gerçek PostgreSQL üzerinde doğrulanır.

Pin: [Psycopg 3.3.11](https://pypi.org/project/psycopg/3.3.11/),
pure Python wheel `psycopg-3.3.11-py3-none-any.whl` (229589 bytes),
SHA-256 `df7bcaeacddfe33dd05bf8d83b1ea575af3a1f79346f6a675f5f78d32eccc94e`.
[Official install contract](https://www.psycopg.org/psycopg3/docs/basic/install.html).
Isolated private Debian PostgreSQL17 libpq.so.5.17, API 170012,
SHA-256 `12d76c9f131d8857e4c465300a1a1bc08307a9d4b580d2c0c1cbc7cf21e66135`.
Do not use host libpq implicitly; check mapped file. No global install.
For explicit Linux QA after verifying exact wheel and isolated binaries:

```sh
python -m pip install --no-index --no-deps --target "$DRIVER_DIR" "$VERIFIED_WHEEL"
PYTHONPATH="$DRIVER_DIR" PSYCOPG_IMPL=python LD_LIBRARY_PATH="$PRIVATE_LIBPQ_DIR" \
  python tools/verify_postgresql_owner_boundary.py --bin "$PG_BIN" \
    --share "$PG_SHARE" --library-dir "$PRIVATE_LIBPQ_DIR" --python-driver
```

Python 3.12 requires compatible typing-extensions dependency (already
present in isolated QA; do not assume available in product). Portable
Windows CPython3.14, signed pinned libpq DLL, licenses and actual
migration are NOT_RUN. A real durable principal mapping and full schema14
repository parity must precede any application wiring or user DB cutover;
the fixture's revoke callback is not a product authorization protocol.

## Schema14 gerçek mantıksal yedek turu — 31 Aralık

`--python-driver --workspace-stage` isteğe bağlı kapısı, disposable QA
cluster içinde mevcut SQLiteWorkspace API ile oluşturulmuş gerçek
schema14 sentetik yedeği, dokuz normalize aday tabloya aktarır. Mevcut
`export_bundle/parse_bundle` codec ve doğrulama kuralları aynen kullanılır.
Sıra indeksi, özgün TEXT içindeki JSON bytes (JSONB normalizasyonu yok),
sayısal message ID, proje/chat/notes/files ilişki ve BYTEA birebir
korunur. User ve system rolleri ayrı; her staging tablo FORCE RLS ve
owner composite key, ilişkiler owner composite FK. Sadece insert/read,
üstüne yazma yok. İki owner aynı mantıksal ID'lere sahip olabilir.
Synthetic QA: 9 tablo/21 satır, 16 KiB UTF-8 cutoff, typed citation,
fork, notes, dosya BLOB, prompt, tamamlanan/başarısız chat job'ları;
her iki owner ayrı exact export. Son tabloya kasıtlı geçici CHECK
kısıtı ile gerçek statement failure ardından önceki sekiz tablo da boş;
preview SHA mismatch ve tekrar import reddi; cross-owner FK ve system
read reddi; yeni bağlantı, schema14 SQLite geri dönüşü ve iki şema
pg_dump/pg_restore sonrası her iki logical SHA birebir. Kaynak SQLite
dosyasının SHA değişmez. Bu bir **staging QA**, tam canlı repository
CRUD/constraint parity, büyük veri performansı, Windows runtime ve
gerçek veri migration henüz NOT_RUN. Normal uygulama bu kodu yüklemez.

Linux komutu önceki private driver/PG pinleriyle, proje root dahil:
```sh
PYTHONPATH="$PWD:$DRIVER_DIR" PSYCOPG_IMPL=python LD_LIBRARY_PATH="$PRIVATE_LIBPQ_DIR" \
  python tools/verify_postgresql_owner_boundary.py --bin "$PG_BIN" \
    --share "$PG_SHARE" --library-dir "$PRIVATE_LIBPQ_DIR" \
    --python-driver --workspace-stage
```

### Gerçek kimlik sınırı (kaynak 6a5961f)

- `services/web_workspace_session.py`: token+CSRF, tek geçici binding
  object, login yanıtı "Yerel operatör", role user, permissions boş;
  binding yeni pairing/reset ile değişir. Bu nesneyi kalıcı account
  UUID saymak, username/display_name veya client parametresinden owner
  üretmek **yanlış**. Session lock ile revocation/son commit sıralaması
  korunmalı; uzun model, OCR ve ağ işlemi lock dışında.
- `tools/runtime_composition_root.py`: tek local WorkspaceData ve
  SQLiteWorkspace; `services/knowledge_owner.py` binding/lookup scope
  yönetir ama koleksiyon DB'sinde durable user ownership yok. Admin
  ekranını açmak, başka kullanıcının sohbetine erişim vermez.
- `repositories/sqlite_principal_repository.py`: native principal,
  presence, memory project membership ve Windows memory account SID
  hash/revision/active ayrı. Memory-only principal genel workspace
  hesabı veya native execution grant değildir; ControlPlane bearer
  tek yerel transport authorization, user hesabı değildir.
- Sonraki ürün kapısı: native güvenilir enrollment tarafından açıkça
  doğrulanmış kalıcı user account/owner ve workspace association;
  server-only mapping opaque session binding -> owner UUID/revision,
  revoke ve expiry read/commit sınırında kontrol; migration preview
  eski **tek** workspace'i onaylı tek hedef owner'a bağlamalı, herhangi
  bir yeni login'e otomatik miras veya tüm kullanıcılara kopya yok.
  Eski kayıtların owner bilgisi yoksa varsayma; doğrulanmış kaynak
  snapshot ve owner onayı korunmalı. PostgreSQL login bilgileri
  istemciye verilmez. Mevcut native principal/memory consent
  yetkileri genişlemez. Tam adapter ve user-specific backup/export
  yeni bu gerçek auth contract tamamlanınca aktive edilebilir.

## Native workspace owner admission adayı — 31 Aralık

`services/workspace_owner_admission.py` uygulamaya henüz bağlanmamış ayrı
workspace-domain kontratıdır. Mevcut WindowsAccountObservation biçimi
(SID hash + logon authentication ID + console session) yeniden
kullanılır, fakat memory principal veya native OWNER grant olarak
yorumlanmaz. Server-only pre-enrolled owner UUID, active revision;
mevcut WorkspaceSession pair callback ile opaque binding, cookie/CSRF
ve session lock; her kısa data transaction öncesi ve commit öncesi
native observation/enrollment tekrar kontrolü. No HTTP owner selector,
no automatic enrollment, no client-supplied identity or privilege.
Native account token insanın fiziksel varlığı/onayı anlamına gelmez.

`--owner-admission` gerçek PostgreSQL17.12 disposable QA:
`system.workspace_owner_enrollments` mevcut synthetic accounts'a FK,
ayrı least privilege auth login sadece enrollment SELECT + sabit
`SECURITY DEFINER` exact active/revision lock function (fixed
search_path, no PUBLIC execute, no dynamic SQL). Row FOR SHARE auth
transaction içinde kalır; trusted caller data commit/rollback sonlanana
kadar auth transaction kapatmaz. Concurrent revoke gerçek 150ms lock
timeout ile reddedilir; data commit sonrası revoke başarılı ve eski
session artık erişemez. System role/data credentials yeni yetki almaz;
data role enrollment ve function'a, auth role kullanıcı mesajına ve
enrollment update'e erişemez. Native gözlem değişirse, aynı SID dahi,
eski pairing reddedilir; yeni owner aynı logical store'a karışmaz.
Native observation final commit kontrolünde kaybolursa gerçek UPDATE rollback olur.
Revision değişikliğinde eski oturum geçerli olmaz; logout, reissue,
CSRF, unknown binding, persistent revoke/reopen gerçek DB ile sınanır.
Pure Python testler expiry, identity validation ve failed hold kapsar.
Örnek CLI önceki `--python-driver --workspace-stage` komutuna
`--owner-admission` ekler. WindowsAccountObservation bu QA'da **sentetik**;
gerçek native enrollment UI/approval, Windows token ve driver portable,
full product adapter ve cutover hâlâ NOT_RUN. Önceki SQLite korunur.

### Windows portable isolated candidate (not product activation)

An explicit `[postgresql-windows-qa]` Foundation candidate job exercises the
same seven synthetic PostgreSQL groups on Windows 2025 x64 using official
[PostgreSQL Windows binaries](https://www.postgresql.org/download/windows/)
linked to the EDB 17.12-4 archive and its
[SHA-256](https://get.enterprisedb.com/postgresql/postgresql-17.12-4-windows-x64-binaries.zip.sha256).
Exact archive and executable hashes are pinned in
`tools/verify_postgresql_windows_qa.py`; the fixture excludes pgAdmin and
StackBuilder, retains the verified static bin PE closure, lib/share and license notices, and tests
the verified embedded CPython / Psycopg pure driver. It checks the actual
DLL handle used by Psycopg, not only a library file on disk. No global PATH,
service, registry, installer or existing database is changed. This is a
disposable loopback/SCRAM fixture; its synthetic enrollment does not authenticate
an actual Windows user. The selected archive is not a product distribution
or minimal dependency inventory. Native execution remains NOT_RUN until a
successful exact receipt. Product repository parity, real owner enrollment,
portable lifecycle and explicit existing-database migration remain separate.

#### Windows initdb first failure (31 December 2026)

Exact candidate `d0b39611a7fa6f398aab4ee568d9b5b92e623527`, workflow
[52891245273](https://github.com/TurkuazSoft/Nova10/actions/runs/52891245273),
job 163743498348: official ZIP/embedded CPython/driver verified; actual
`initdb` failed before test database creation (`PG_QA_INITDB_FAIL`).
Other five Foundation jobs passed; there is no PostgreSQL acceptance receipt.
The prior wrapper discarded the native exit status and phase, so the cause
cannot yet be attributed to locale, Windows token, DLL, or permissions.
PostgreSQL 17.12 upstream
[`initdb.c`](https://github.com/postgres/postgres/blob/REL_17_12/src/bin/initdb/initdb.c)
re-executes using a restricted token, resolves the exact backend and source
paths, and implements `--show` before database creation. The new bounded
read-only preflight exercises that path and checks no data directory appeared.
The full initializer and all original seven fixture groups remain required.
Only fixed subprocess exit/status, matched error categories and phases are
reported; no raw SQL, passwords, path, user names or trace text.
This diagnostic change is not a proven initdb fix. No user database,
privilege, global install or authentication gate changed.

#### Windows preflight DLL status (31 December 2026)

Second exact candidate `329e24baba644eacae3ab93e1287727bfe75f08e`,
[workflow 52894332769](https://github.com/TurkuazSoft/Nova10/actions/runs/52894332769)
job 163753740584: native `initdb --show` returned NTSTATUS
`0xC0000135` (DLL not found) before any observed initialization phase.
Earlier `postgres --version` and actual private Python libpq custody
passed. The failed native subprocess does not identify a missing module.
Static PE analysis of the exact archive found no delay imports for the
seven pinned executables and 12 bin DLLs, and all direct private imports
are present. Do not infer that a missing OS DLL or ACL is already proven.

The next bounded, read-only diagnostic runs native `initdb --version`
before restricted-token re-execution, checks the twelve separately pinned
private DLLs with explicit safe Windows loader flags and actual module
origins, reports system-only CRT availability, and checks file read/execute
access using a temporary restricted copy of the current process token with
the same two deny-only groups as PG17 upstream. All outputs are validated
against a fixed schema, module names and error codes. The restricted thread
always reverts or exits; no privilege enablement, ACL, registry or global
search-path change. This does not replace the untouched full initdb and
seven actual PostgreSQL tests. A failed/missing proof is not a migration.
References:
[LoadLibraryExW](https://learn.microsoft.com/en-us/windows/win32/api/libloaderapi/nf-libloaderapi-loadlibraryexw),
[CreateRestrictedToken](https://learn.microsoft.com/en-us/windows/win32/api/securitybaseapi/nf-securitybaseapi-createrestrictedtoken),
[PG17 restricted token source](https://github.com/postgres/postgres/blob/REL_17_12/src/common/restricted_token.c).

#### Windows restricted-token access root cause (31 December 2026)

Exact candidate `3d9897115a06e2cf1f486a37a49080c13c335956`,
[workflow 52897828794](https://github.com/TurkuazSoft/Nova10/actions/runs/52897828794),
job 163765151971: `initdb --version` PASS, all twelve private DLLs load
with correct origin, all twelve system-only CRT/Windows DLL checks PASS.
The restricted token read/execute probe returned WinError 5 for **every**
binary and the bin directory. The real restricted `initdb --show`
continued to return NTSTATUS 0xC0000135. This isolates the observed
access failure rather than a missing archive DLL. Correct the newly owned,
empty, direct CI temp stage only by adding a direct inheritable current
TokenUser SID ACE (no inherited ACL removal, group grants, recursive
changes, administrator workaround or token bypass). Place the unique
empty database fixture under that same stage, and recheck restricted
read/execute for the binaries and share and create-file/subdirectory
access on the fixture before declaring success. The original full native
seven-group gate, private libpq custody, no existing data and no release
remain. Native Windows execution of this correction is pending.

#### Settings and project repository parity candidate (31 December 2026)

`repositories/postgresql_workspace_preferences.py` is a partial, unwired
repository candidate. It uses a trusted `WorkspaceOwnerAdmission`
binding inside the existing `WorkspaceSession` boundary, not user-selected
owner IDs. Owner enrollment stays locked until the data transaction
commits; a changed native observation rolls the update back. A fixed
per-owner settings row lock serializes writers across connections, including
the count/insert limit. All values are bound SQL parameters, dynamic field
names are from existing fixed allowlists. No new credential, enrollment
route or generic SQL interface.

With rootless verified PostgreSQL 17.12 and pinned Psycopg, the optional
`--python-driver --owner-admission --preferences-parity` fixture uses
separate disposable candidate tables with owner keys, forced RLS, exact
five settings-field limits and current project defaults/profile constraints.
It compares the actual SQLite public methods for settings read/patch and
project list/create/patch (100 cap), Turkish content, invalid fields,
constraint rollback, same logical ID under owner B, cross-owner/missing
denial, actual concurrent writer row lock and final native observation
withdrawal rollback. Other owner lock remains available; unscoped reads
return zero. The existing seven full fixture groups still pass. These
tables are distinct from the staging/migration evidence and have no
production schema authority. Project delete (refuses existing notes/files,
sets existing conversations' project_id to NULL) and all other repository
methods, actual login, portable lifecycle and migration cutover remain
NOT_RUN. No existing user data changed.

#### Native Windows ACL correction confirmed; fixture lifetime hardening

Exact candidate `8891e0f3b3e1e71cea5588090222796235ad588f`,
[workflow 52901430584](https://github.com/TurkuazSoft/Nova10/actions/runs/52901430584),
job 163776903906: all 21 restricted-token read/create-access targets PASS,
12 private DLL origins and system CRT PASS. The earlier access-denied
root cause is corrected. The full fixture then timed out at 240 seconds;
its newly created cluster directory was held by a descendant process on
wrapper cleanup. Exact command phase is not yet known; inherited pipe EOF
waiting is a plausible Windows subprocess mechanism, not a proven phase.
The new private fixed child starts suspended in an owned kill-on-close Job,
with no inherited parent capture handles. Its full initdb/pg_ctl/SQL
subprocesses use bounded file-backed stdio rather than capture pipes.
Only a closed phase vocabulary and recognized failure codes are retained.
The wrapper terminates and drains only this owned job if timeout or orphan
is observed, and refuses success if an owned descendant survives or the
complete phase is missing. No global service, PID search, user DB or
changed SCRAM/role/access gate. The 240 second overall limit is unchanged.
A synthetic inherited-output regression demonstrates why file capture
does not wait for descendant EOF; native Windows still requires actual
CI success. The independent preferences parity remains Linux only until
the Windows seven-group baseline is proven.

The same exact CI Windows portable app run failed at
`QA_DESKTOP_VARIANT_MODEL_FAILED` (job 163776903757, failed receipt
18304146647). No valid package published. Prior runs passed; the specific
stored model failure code was not recorded, so no speculative provider
behavior or generation settings change. The QA now exposes only a fixed
allowlisted status error code, preserving the original real-response,
lineage, persistence and source-preservation gates.

#### Native process lifetime correction accepted; text transport parity

Exact candidate `5854a1f0e18629864ee1ca653f6d46cfc88bd81f`,
workflow [52906316357](https://github.com/TurkuazSoft/Nova10/actions/runs/52906316357)
job 163792870742: all 21 restricted access targets PASS. The real fixture
reached a PostgreSQL data-role assertion and exited after about 4 seconds
with `PG_QA_ASSERT_data PHASE_PG_CTL_STOP`; no overall timeout, orphan
or locked-directory error. This is evidence that bounded process ownership
and cleanup worked for that failed run, not a passing database receipt.

The new file-backed capture decoded raw UTF-8 bytes but did not apply
the previous `subprocess.run(encoding="utf-8")` universal-newline conversion.
Windows CRT text stdout may emit CRLF; the existing data-role reset test
compares four exact LF-separated rows. A deterministic synthetic
subprocess regression reproduces this semantic mismatch and checks both
stdout and stderr (including Turkish text). File capture now uses the
same universal newline semantics as prior text-mode subprocess; escaped
JSON CR/LF in serialized fields is not altered. No SQL, expected row,
scope or security check changed. The two early data-role assertions now
have separate fixed codes, and Windows SQL errors preserve sanitized
failure class. Actual native seven-group receipt remains required.

#### Native Windows baseline PASS; project deletion parity candidate

Exact candidate `3e860e0733fc6e925d0959aa584ef8fd121ac40c`,
workflow [52908892881](https://github.com/TurkuazSoft/Nova10/actions/runs/52908892881)
job 163801317176, artifact 18306087881 (outer SHA-256
`798bee00cf4f3603e874f97787679dfa3597a88f67671d427e1918adb19e39c6`):
actual PostgreSQL 17.12 native Windows seven baseline groups PASS, 21
restricted access targets, all private DLL origins, job custody and
file stdio PASS; 9 tables / 21 rows schema14 migration fixture and dump
restore PASS. No user data, native user identity, product adapter or
release. The universal newline transport correction resolved the
previous data-role assertion failure without relaxing expected rows.

The next optional preference candidate now covers project deletion as
well as read/patch/create/list. Three small synthetic relationship
projections exercise composite owner FK ON DELETE SET NULL (project_id)
for conversations, and RESTRICT for note and file relationships; full
conversation/note/file CRUD and production schemas remain unimplemented.
The trusted repository explicitly refuses own notes first, then files;
a successful delete counts and detaches only own conversations. Actual
SQLite API and PostgreSQL fixture agree; owner B with same logical ID
remains intact, even its notes/files; missing project denied; final native
observation withdrawal rolls the project deletion and detach back
together. Linux PostgreSQL actual eight groups PASS. Native Windows QA
now requires exactly eight groups and the full preference receipt
including new deletion guards; no product activation.


### Konuşma meta verileri aday paritesi

Mevcut sentetik konuşma projeksiyonu gerçek SQLite alanları, varsayılanları
ve kısıtlarıyla genişletildi; ayrı paralel tablo yok. Sahibi doğrulanan
create/list/patch işlemleri; 200 konuşma sınırı; pin/archive, etiket,
özet kaynak bilgisinin elle özet güncellemesinde temizlenmesi; aynı
mantıksal ID'nin iki sahip için bağımsızlığı; çapraz proje/konuşma erişimi
reddi ve gözlem iptalindeki işlem rollback'i gerçek PostgreSQL ve mevcut
SQLite metotlarıyla karşılaştırılır. Mesaj, job, fork geçmişi ve sohbet
silme işlemleri henüz uygulanmadı; kullanıcı verisi ve ürün DB'si değişmez.


### Salt okunur sohbet geçmişi aday paritesi

Aynı aday konuşma tablosuna bağlı sahip + mesaj ve tamamlanmış iş referansı
projeksiyonları salt okunurdur. Tek repeatable-read snapshot, önce 200
mesaj/256 KiB sınırı, ardından mevcut gerçek SQLite API ile aynı mesaj
sırası, kaynak alıntısı, kesilme durumu, dosya/not referans meta verileri.
Sahip değişir veya gözlem iptal olursa sonuç verilmez. Sentetik içe aktarılan
geçmiş gerçek model çalıştırma kanıtı değildir; iş oluşturma, mesaj yazma,
silme, tam ilişkisel CRUD ve ürün aktivasyonu NOT_RUN.

### Sınırlı sohbet işi rezervasyon ve başarısızlık aday paritesi

Önceki salt okunur geçmiş davranışı korunur; gerçek Windows PostgreSQL
17.12 adayında sekiz kontrol grubu ve geçmiş paritesi başarılı
([52924172870](https://github.com/TurkuazSoft/Nova10/actions/runs/52924172870),
commit `bd6d62d6f161437b2b011b889498d89f6bb3b361`).
Aynı iş projeksiyonunda yeni, yalnız ek dosya/not seçimi olmayan
reserve/read/fail kontratı: isteğin tekrarında ikinci iş başlatılmaz;
farklı fingerprint reddedilir, her sahip için tek çalışan iş ve sohbet
başına 300 sınırı; geçmiş 198 mesaj, 256 KiB bütçesi (16 KiB cevap payı),
sıra ve son 14 kayıt, mevcut prompt ve proje/özet kuralları. İki ayrı
sahibin aynı iş ID'si yalıtılır. Başarısız işin soru metni temizlenir;
tekrar fail değişiklik yapmaz, gözlem iptali insert ve update'i geri alır.
Veri rolü mesaj yazamaz veya answer_id atayamaz. Mevcut SQLite API
ile sentetik karşılaştırma, gerçek model çalıştırılmaz. Fixture-result
importu, dosya/not seçimi, tamamlanma, mesaj yazma ve ürün adapteri
ertelendi; kullanıcı verisi veya DB geçişi yapılmadı.

### Sınırlı iş tamamlama ve atomik mesaj çifti

Önceki rezervasyon/hata adayı gerçek Windows PostgreSQL kontrolünde
başarılı: [52927774072](https://github.com/TurkuazSoft/Nova10/actions/runs/52927774072),
commit `8c8e4347001e3539ff14886d4934a4a35037a78b`.
Aynı aday tablolarındaki trusted finish işlemi tek sahip kilidi/işlem
içinde kullanıcı mesajı + yanıt + tamamlanan iş + sohbet güncelleme
zamanını kaydeder. SQLite INTEGER PRIMARY KEY mevcut maksimum ID + 1
davranışıyla eşleşir; mevcut ID'ler değişmez. Kaynak, kesilme durumu,
UTF-8 16 KiB yanıt bütçesi ve toplam geçmiş sınırı doğrulanır.
Terminal iş güncellemeleri engellenir; FK aynı sahip/sohbet/assistant
rolünü gerektirir. Aday rolü mesajları değiştiremez veya silemez,
yalnız çalışan kendi sohbetinde insert yapabilir. İki sahipli sentetik
SQLite/PG paritesi, yinelenen/başarısız iş, iptal sonrası rollback,
geçersiz alıntı/kesilme ve yanlış rol FK rollback test edilir. Gerçek
model kullanımı veya kaynak yetkisi kanıtı değildir. Fork, edit/delete,
dosya/not seçimi, gerçek fixture-result ayrımı, ürün bağlantısı ve
kullanıcı DB geçişi henüz yapılmadı.

### Sohbet silme ve kesilen iş kurtarma aday paritesi

Önceki atomik iş tamamlama Windows ve Linux gerçek PostgreSQL fixture
kabulünde başarılı: [52931425822](https://github.com/TurkuazSoft/Nova10/actions/runs/52931425822),
commit `a8279b5af30e7780363a6d5b960800ca9fcbb9de`.
Adayın güvenilir repository çağrısı SQLite davranışıyla aynı: onaylı
sohbet silme yalnız sahibin hedef sohbetini ve bağlı mesaj/işleri
kompozit FK ile kaldırır; çalışmakta olan iş dahil, kopyalanmış fork
geçmişi ve tarihsel kaynak kimliği korunur. Doğrudan mesaj düzenleme
ve silme yetkisi verilmez. Kesilen iş kurtarması yalnız doğrulanmış
sahibin running kaydını JOB_INTERRUPTED yapar, soru metnini kaldırır;
otomatik tekrar yoktur. Ürün entegrasyonunda mevcut açık kullanıcı
onayı ve özel runtime recovery kilidi zorunludur; bu testler
sentetik fixture ile sınırlıdır. İki sahibin aynı mantıksal ID'leri,
cascade, iptal/rollback, tekrar kesme, tamamlanmış kayıt ve lineage
korunumu karşılaştırılır. SQLite adaptörü kalıcı test/referans backend
olarak korunur. Kullanıcı DB, ürün adapteri, fork oluşturma ve tam
ilişkisel CRUD henüz etkin değildir.

### Proje notları aday paritesi

Önceki sohbet silme/kesilen iş kurtarma aşaması gerçek Windows
PostgreSQL kontrolünde başarılı ([52936242156](https://github.com/TurkuazSoft/Nova10/actions/runs/52936242156)).
Mevcut aday not tablosu SQLite alanlarıyla genişletildi; ayrı ikinci
not tablosu yok. Gerçek SQLite/PostgreSQL karşılaştırması: listeleme,
okuma, oluşturma, güncelleme ve silme; ortak Unicode casefold başlık
anahtarı, 8192 UTF-8 bayt, SHA-256 ve eski hash ile değişiklik koruması,
32/proje, 200/sahip sınırı, aynı ID'nin farklı sahiplerde ayrılması,
yanlış proje/bozuk hash reddi ve son sahip gözlemi kaybında rollback.
Not silme, tarihsel sohbet içindeki kaynak meta verisini yeniden yazmaz.
Dosya CRUD, canlı not seçimi/model erişimi ve ürün adapteri henüz
etkin değildir; SQLite referans/test backend olarak korunur.

### Proje dosyaları aday paritesi

Önceki proje notları Windows PostgreSQL kabulünde başarılı
([52940352241](https://github.com/TurkuazSoft/Nova10/actions/runs/52940352241)).
Aynı aday dosya tablosunda SQLite ile ortak doğrulayıcı, NFC/casefold
dosya adı, değişmez bytea içerik, boyut ve SHA-256 kontrolü; oluşturma,
listeleme, okuma ve silme. 256 KiB/dosya, 32 dosya ve 4 MiB/proje,
32 MiB/sahip sınırları gerçek iki veritabanında karşılaştırılır.
Sahipler arası erişim, hatalı içerik, isim çakışması, doğrudan UPDATE
ve son sahip gözlemi kaybında işlem rollback'i test edilir. Mevcut
proje silme koruması ve tarihsel kaynak referansları korunur.
Canlı dosya/not seçimi, model erişimi, ürün adapteri ve veri geçişi
henüz etkin değildir. SQLite kalıcı test/referans backend'dir.

### Seçili dosya ve not aday rezervasyonu

Önceki dosya CRUD ve gerçek kapasite sınırları Windows/Linux kabulünde
başarılı ([52944981721](https://github.com/TurkuazSoft/Nova10/actions/runs/52944981721)).
Aday rezervasyonunda yalnız sohbetin bağlı projesinden açık seçilmiş
en fazla iki dosya/not, sahip kilidi altında ID ve SHA-256 ile doğrulanır.
Ortak UTF-8 snapshot doğrulayıcıları en fazla 4096 bayt alıntı üretir;
iş kaydına yalnız kanonik kaynak meta verisi yazılır. Work, yerel saat,
yanlış proje/sahip, eski hash, tekrar eden ve fazla seçim reddedilir.
Son sahip gözlemi kaybında iş rezervasyonu geri alınır; replay ikinci
iş başlatmaz. Kaynak silinse bile tamamlanan işin tarihsel meta verisi
kalır, sonraki sohbet otomatik kaynak seçmez. Yalnız sentetik QA
repository paritesi; gerçek model çalıştırma, kaynak yetkisi, kullanıcı
verisi, ürün adapteri ve fixture-result geçişi henüz doğrulanmadı.

### Kişisel prompt kütüphanesi aday paritesi

Önceki seçili dosya/not rezervasyonu Windows/Linux fixture kabulünde
başarılı ([52948837512](https://github.com/TurkuazSoft/Nova10/actions/runs/52948837512)).
SQLite prompt şablonları ile aynı oluşturma/listeleme/güncelleme/silme,
ortak başlık/kısayol/metin doğrulayıcısı (120 karakter başlık, 40 ASCII
kısayol, 4096 UTF-8 bayt metin), sahip başına 100 kayıt ve eşsiz
kısayol. SQLite NOCASE yalnız ASCII katlar; PostgreSQL sıralaması
ASCII translate + C collation ile Türkçe dahil aynı sonucu verir.
Sahip değişimi izni yok, RLS bağımsız sahip kapsamı ve son gözlem
kaybında oluşturma/güncelleme/silme rollback kontrol edilir.
Kütüphane aktif asistan promptundan ayrıdır; otomatik model bağlamı
yoktur. Gerçek kullanıcı verisi ve ürün adapteri henüz etkin değildir.

### Sentetik fixture makbuzu ayrımı

Önceki kişisel prompt kütüphanesi Windows/Linux fixture kabulünde
başarılı ([52952163071](https://github.com/TurkuazSoft/Nova10/actions/runs/52952163071)).
SQLite `chat_results` kayıtlarının ayrı salt okunur QA karşılığı,
aynı sahip/sohbet/asistan mesajına birleşik yabancı anahtarla bağlıdır.
Aday uygulama rolü makbuz oluşturamaz, değiştiremez veya silemez.
Makbuzun istek kimliğiyle yeni bir iş başlatılmaz; fixture geçmişi
gerçek model rezervasyonuna giremez. Bu iki koşul hem repository
hem RLS INSERT politikasıyla zorlanır. İki bağımsız sahip için
gerçek SQLite fixture API'siyle makbuz ve geçmiş eşdeğerliği,
sahip gözlemi kaybı, sohbet silme rollback/cascade test edilir.
Fixture makbuzu gerçek iş sonucu değildir. Gerçek kullanıcı
verisi, model çalıştırma, fixture yazımı/ithalatı ve ürün adapteri
bu aşamada etkin değildir.

### Work görevleri okuma ve listeleme

Önceki fixture makbuzu ayrımı Windows/Linux fixture kabulünde
başarılı ([52957614383](https://github.com/TurkuazSoft/Nova10/actions/runs/52957614383)).
Work iş kaydı okuma ve listeleme gerçek SQLite repository ile
karşılaştırılır. Aynı sahip satır kilidi altında iş ekleme sırası için
pozitif, sahip içinde eşsiz sıra numarası ayrılır; tarih/saat sıralaması
ve global sayaç kullanılmaz. Sıra istemciye verilmez ve güncelleme izni
yoktur. Liste son 101 kaydı Work modunda gösterir; eski kayıt tekil
kimliği ile okunabilir. Ask işleri görünmez; başlık, proje, arşiv,
güncelleme ve tamamlanma zamanı, durum/hata ve cevap alanları korunur.
İki sahip, aynı istek kimliği, running/failed/completed durumları,
103 iş, geriye alınan sohbet zamanı, erişim iptali ve silme cascade
testleri vardır. Sentetik işlemler gerçek planlayıcı/model çalışması
değildir. Ürün adapteri, kullanıcı verisi ve geçiş henüz etkin değildir.

### Sohbet geçmişi arama aday paritesi

Önceki Work görevleri Windows/Linux fixture kabulünde başarılı
([52961452808](https://github.com/TurkuazSoft/Nova10/actions/runs/52961452808)).
SQLite `instr(lower(...),lower(...))` davranışı korunur: yalnız ASCII
büyük/küçük harf eşlemesi, joker karakter olmayan düz alt dize araması,
360 Unicode karakterlik başlangıç alıntısı, mesaj ID'sine göre azalan
sıra ve en fazla 12 sonuç. Seçili proje gerçekten o sahibe ait olmalı;
sahip kilidi altındaki salt okunur snapshot'ta rol, tarih, başlık ve
mod alanları döner. Türkçe İ/i, Almanca ß/ss, yüzde/alt çizgi ve
tırnaklı literal sorgular, çok baytlı alıntı, aynı kayıt kimliğine sahip
iki ayrı sahip, proje ayrımı, arşiv, silme ve erişim iptali karşılaştırılır.
Mevcut fixture geçmişi SQLite gibi kullanıcı aramasında okunabilir,
ama gerçek model işine veya otomatik model bağlamına dönüşmez.
Aday arama gerçek kullanıcı verisi veya ürün adapteri etkinleştirmez.

### Sohbet dallandırma: salt okunur ön kontrol

Önceki sohbet geçmişi araması Windows/Linux fixture kabulünde başarılı
([52965346581](https://github.com/TurkuazSoft/Nova10/actions/runs/52965346581)).
SQLite'ın mevcut fork/edit/regenerate/continue geçmiş doğrulamasını
paylaşılan iç plan fonksiyonuna ayırdık. SQLite aynı atomik yazımı korur;
PostgreSQL ön kontrolü ise yalnız sahip kapsamlı okunabilir snapshot
üretir, hiçbir sohbet, mesaj veya iş yazmaz. Kaynak mod/arşiv,
çalışan iş, fixture makbuzu, 200 sohbet sınırı, tam beklenen geçmiş
sayısı, sıra ve yeni cevapların tamamlanmış iş makbuzu doğrulanır.
Continue son 14 mesajı seçer; kopya 198 satır ve 236 KiB sınırında
kalır. Başlık, etiketler, proje, ham alıntı/tamamlama meta verisi ve
düzenleme taslağı SQLite gerçek test dallarıyla eşleşir. Uygulama
rolünden doğrudan lineage alanları ekleme/değiştirme izni kaldırıldı;
mevcut iş tabanlı mesaj INSERT kuralı değişmedi. PostgreSQL atomik
fork yazımı, güvenli özel kopyalama yolu ve gerçek ürün bağlantısı
henüz etkin değildir. Ön kontrol gelecekteki yazma izni sayılmaz;
yazma aşaması kaynak koşullarını yeniden doğrulamalıdır.

### Sohbet dallandırma: atomik aday kopyalama

Önceki salt okunur ön kontrol Windows/Linux fixture kabulünde başarılı
([52970249213](https://github.com/TurkuazSoft/Nova10/actions/runs/52970249213)).
Aday repository sahip yazma kilidinde aynı planı yeniden hesaplar.
Sabit SQL kopyalama fonksiyonu NOLOGIN/NOSUPERUSER/NOBYPASSRLS
tablo sahibine aittir; tüm tablolar FORCE RLS altında kalır. Fonksiyon
sahibi istemciden değil mevcut işlem bağlamından alır, yeniden kilitler
ve kaynak koşulları, sıra, makbuzlar, kopya aralığı ve limitleri bağımsız
doğrular. Sabit search_path, şema nitelemeli SQL, PUBLIC execute iptali,
sadece mevcut aday veri rolüne özel execute izni kullanılır. Genel
mesaj yazma ve lineage izinleri genişletilmez. Yeni sohbet ve tam
kaynak mesajları aynı işlemde kopyalanır; yeni iş, makbuz veya
model çalışması yaratılmaz. Repository sonucu planla karşılaştırır,
sahip erişimi iptal edilirse tam işlem geri alınır. SQLite ile gerçek
dal/düzenleme/yeni yanıt/devam, ham citation/tamamlama ve ID paritesi,
tekrar kimlik reddi, doğrudan SQL olumsuz kontrolleri ve kaynak silinse
de zincirlenmiş dalın korunması sentetik fixture'da test edilir.
Bu aday ürün adapteri veya gerçek kullanıcı verisi geçişi değildir.

### Onaylı sohbet özeti: aday repository paritesi

Atomik dallandırma Windows/Linux fixture kabulünde başarılı
([52973142027](https://github.com/TurkuazSoft/Nova10/actions/runs/52973142027)).
Özet kaydetme mevcut SQLite kontratına göre aynı sahip yazma işleminde
doğrulanır: aynı proje, hedefin devam dalı, kopyalanmış geçmişten değil
tamamlanmış yeni cevap makbuzundan en son cevap SHA-256 değeri ve açıkça
onaylanan özetin ayrı SHA-256 değeri. Çalışan iş, yanlış/stale kaynak,
başka sahip ve yetki iptalinde yazım yapılmaz. Özgün mesajlar değişmez;
kaynak sonradan silinse de tarihsel özet kaynağı korunur, manuel özet
kaydı kaynak bilgisini temizler. Mevcut trusted repository patch
kontratı ve rol izinleri genişletilmez; API yalnız onaylı özet yolunu
kullanmalıdır. Bu sentetik aday gerçek model çalışması, kullanıcı veri
taşıması veya ürün adaptörü etkinleştirmesi değildir.

### Ortak eşzamanlı veri portu ve tek istek bağlamı

Onaylı özet kaydı Windows/Linux fixture kabulünde başarılı
([52978599355](https://github.com/TurkuazSoft/Nova10/actions/runs/52978599355)).
Mevcut geniş WorkspaceRepository sözleşmesinden 27 eşzamanlı veri
metodu ayrı WorkspaceDataRepository protokolüne ayrılır. Mevcut SQLite
aynı uygulama ve test adapteridir; WorkspaceData artık yalnız bu dar
portu ister. PostgreSQL adayının açık metotlu isteğe özel adapteri
mevcut WorkspaceSession token/CSRF kilidinde çağrılır. Opaque binding
istemciden gelmez, her SQL işleminde native owner admission aynı kalır.
Okuma/yazma modu ayrıdır; kapsam yalnız aynı thread ve tek repository
işlemi, callback dönüşünde kapanır. Kullanıcıya açık metot seçici,
genel forwarding, kalıcı binding veya yeni yetki yoktur. Testler mevcut
SQLite imzaları ve 27 gerçek veri işlemini PostgreSQL adapteri üzerinden
karşılaştırır; WorkspaceData servisinde aynı ayar doğrulaması, yanlış
CSRF/mod/başka sahip, tekrar/kaçan kapsam ve yetki iptalinde geri alma
kontrol edilir.

Bu port yalnız eşzamanlı veri içindir. Tam ürün protokolünde henüz
startup/initialize, backup snapshot/inspect/restore ve fixture yazımı
yoktur. Model reserve/read/fail/finish ile interrupted-job recovery
aday SQL metotları ayrı native/async owner bağlamı gerektirir; bu port
bunları sunmaz. Fixture result read de ayrı chat portunda kalmalıdır.
Gerçek kullanıcı kimliği, şema/migration, portable lifecycle, adapter
seçimi ve ürün aktivasyonu yapılmadı; global SQLite varsayılanı değişmedi.

### Sohbet işi: ayrı aday rezervasyon ve sonuç portu

27 eşzamanlı veri metodu Windows/Linux fixture kabulünde başarılı
([52982220919](https://github.com/TurkuazSoft/Nova10/actions/runs/52982220919)).
Model işlerinin kısa veri işlemleri ayrı tutulur. Rezervasyon mevcut
session token/CSRF ve native owner işlem kilidinde yapılır; aynı istek
replay için yeni izin veya sonuç bileti üretmez. Yeni iş için PostgreSQL
aday tablosunun ürettiği değiştirilemez UUID generation alınıp sadece
process içi opak binding, istek, sohbet, fingerprint ve port kimliği
ile eşlenir. Bilet HTTP yanıtı, model izni veya çalışma yetkisi değildir.
Mevcut session run_current_binding_write, aynı owner yazma işlemi ve
generation karşılaştırması geçerli olmadan sonuç/başarısızlık yazılmaz.
Aynı oturumda sohbet silinip aynı ID ve fingerprint ile yeniden
yaratılsa bile gecikmiş eski worker yeni sonuca dokunamaz. Rolün
generation alanını yazma izni yoktur. Terminal sonuç yeniden yazılmaz.
SQLite davranış karşılaştırması, iki owner aynı ID, hatalı CSRF,
yeniden eşleme, exact replay, başka port/boş bilet, rollback, sil-yarat
ve ayrı thread'den sentetik sonuç testleri; model çağrısı yoktur.

Eski SQLite ve aday PG iç repository metotları korunur; bu port gerçek
controller/worker entegrasyonu değildir. Fixture yazımı, lifecycle,
backup, native kullanıcı kaydı ve ürün seçimi ayrı kapılardır; mevcut
SQLite varsayılanı ve veri değiştirilmez.

### Kullanıcı yedeği: PostgreSQL salt okunur aday portu

Ayrı sohbet iş portunun 52986329576 Windows/Linux CI kabulü 6/6 başarılıdır.
Yeni salt okunur yedek portu, mevcut session token/CSRF ve native owner
admission altında aynı repeatable-read işleminde dokuz schema14 tablosunu
sabit kolon listeleriyle projekte eder. Aktif sohbet işi varsa reddeder.
Tablo satır sayısı ve açılmış mantıksal byte uzunlukları (sıkıştırılmış
disk boyutu değil) gövdeler driver'a taşınmadan önce sınırlandırılır;
ortak export_bundle doğrulayıcısı gerçek JSON/base64 uzunluğunu,
ilişkileri, not/dosya SHA'larını ve kaynak geçmişini kontrol eder.
Owner ID, reservation generation ve SQL-only sütunlar yedeğe girmez.
Mesaj kimliği ve iş sırası korunur; SQLite rowid karşılığı olmayan
diğer aday tablolarda sabit mantıksal anahtar sırası kullanılır.
Yalnız bu sıralaması eşleşen fixture için byte/digest eşitliği iddia edilir.
İki sentetik SQLite kaynağının aynı ID'li, farklı içerikli yedeği
aday PG'ye seed edilip bağımsız export ve tekrar SQLite restore ile
karşılaştırılır; fixture receipt, iş sırası, seçilmiş kaynaklar,
not/dosya, kısmi yanıt/citation ve onaylı özet/branch korunur.
Hatalı CSRF, yeniden eşleme, işlem sırasında revoke, aktif iş,
sınır aşımı ve bozuk kaydın export edilmemesi test edilir.
PostgreSQL restore, ürün controller bağlantısı, gerçek kullanıcı
verisi ve ürün aktivasyonu bu aşamada yapılmaz.

### Kullanıcı yedeği: salt okunur geri yükleme ön incelemesi

Dokuz tablonun export, iki owner izolasyonu ve SQLite'a birebir
geri yükleme kontrolü Windows/Linux CI 52991283754 ile 6/6 başarılıdır.
Aday PG backup portunun inspect işlemi yalnız yetkili session token/CSRF
sonrası ortak parse_bundle ile doğrulanmış byte dizisini kabul eder.
Tam girdi SHA-256 ve sayılar döner; hiçbir veri, bilet veya restore
yetkisi saklanmaz. SQL öncesi PostgreSQL text tipinde temsil edilemeyen
NUL karakterleri reddedilir (SQLite dosyası değiştirilmez).
Admitted repeatable-read read-only işleminde yalnız mevcut owner'ın
sekiz veri tablosunda boşluk ve settings satırında ortak varsayılan
veya tam eşleşme kuralı kontrol edilir. Aktif iş de dolu hedef demektir.
SQLite'ın mevcut staging + target kontrolüyle karşılaştırılmıştır:
boş hedef, tam eşleşen ve farklı settings, mevcut veri, aktif iş,
iki owner, değişmiş/bozuk girdi, exact-byte SHA, tekrar pairing ve revoke.
Aday, mantıksal inceleme ve target_compatible bilgisidir; PostgreSQL
üzerinde staging/restore, kalıcı receipt veya uygulama entegrasyonu
değildir. Her dönüş restore_supported=false; gelecekteki writer,
hedefi ve tam girdiyi yeniden doğrulamadan yazamaz.

### Izole PostgreSQL geri yükleme adayı (QA)

Salt okunur ön inceleme native Windows/Linux CI 52996648379 ile 6/6
başarılıdır. Bu yeni aday gerçek kullanıcıya açılmaz. Test harness'ı
ayrı, NOINHERIT/NOSUPERUSER/NOBYPASSRLS restore login ve yalnız aday
dokuz tablonun sabit SELECT/INSERT kolonları ile settings UPDATE
yetkisini verir; sistem/genel veri tablolarına erişim, DELETE, terminal
job UPDATE veya running job INSERT yoktur. Normal data rolüne üyelik,
yeni grant veya restore RPC verilmez. Restore credential yalnız güvenilir
izole test bağlantısındadır; istemciye verilmesi yasaktır.

Aday prepare/apply aynı mevcut session/CSRF ve native owner admission
ile çalışır. Prepare yalnız logical validation ve hedef uygunluğu,
5 dakikalık tek kullanımlık opaque receipt, exact raw SHA ve binding
saklar; kaynak içerik tutulmaz. Explicit confirm ve aynı byte dizisi
olmadan apply başlamaz. Write transaction mevcut owner settings row
lock ile hedefi tekrar kontrol eder, sadece boş/default veya exact
settings hedefe sıralı parametreli typed insert yapar. Job order korunur,
yeni DB-only generation üretilir, imported history çalıştırma/iş yetkisi
oluşturmaz. Transaction içinde dokuz tablonun doğrulanmış snapshot
eşitliği ve final native observation zorunludur. İki bağımsız SQLite
yedek fixture'ı aynı ID ve farklı içerikle restore/export test edilir;
başka owner, role, changed bytes, expiry/replay, no confirm, hedef
yarışı, geç hata ve revoke rollback testleri kapsamda.
Gerçek kullanıcı kaydı/DB lifecycle, production restore rolü ve
controller/native UI entegrasyonu yapılmadı; ürün SQLite varsayılanı
değişmedi.

### Mevcut HTTP controller bağlantı adayı (QA)

İzole geri yükleme Windows/Linux CI 53000413949 ile 6/6 doğrulandı.
İlk HTTP dilimi mevcut WebWorkspaceController ve loopback transportu
kullanır. Yalnız GET/PATCH settings, GET/POST projects, PATCH project ID
ve POST projects/delete olmak üzere altı sabit method-route admission
kapsanır. Sonuç ve giriş doğrulaması mevcut WorkspaceData/controller
kodundan gelir; ayrı API/UI sözleşmesi yoktur. Default SQLite dispatch
aynı session lock ve davranışla kalır. QA-only controller ayrı bir
trusted test host'ta run_data_request ile tek session lock alır, data
portu yalnız callback içindedir; route dışı erişim ve DB hataları
fail-closed. /api/auth/me full workspace capability ilan etmez;
product config, model/backup, gerçek native enrollment ve user DB
cutover bu değişiklikte yoktur.

İki owner aynı project ID ve farklı Türkçe içerikle gerçek PostgreSQL
ve SQLite HTTP status/JSON karşılaştırması; invalid owner field,
preferred model seçimi, missing ID, confirmation, Origin/CSRF, eski
oturum, değişen native owner ve final observation loss rollback
testleri. Diğer workspace routes mevcut QA allowlist dışında; sonraki
dilimler mevcut controller üzerinden ayrı doğrulanacaktır.

### HTTP data contract — 30 scoped method-route pairs

The initial six current-controller routes passed native Windows/Linux
[CI 53004599696](https://github.com/TurkuazSoft/Nova10/actions/runs/53004599696);
exact source 563783cc8ab18d4339c93e6289fd4b7a2b1a609f. The next QA
candidate extends that SAME scoped dispatch, not the product config or
public API: conversation CRUD/read/export, literal history search (read-only
POST), notes/files/prompts CRUD, Work history/detail/report export, and
conversation fork/continue. 30 fixed method-route pairs, 14 read and 16
write; unsupported method/path and native/model/backup routes stay denied.
The normal SQLite controller continues unchanged. No worker admission.

Actual loopback HTTP against real PostgreSQL and independent SQLite
references, two owners with identical IDs and distinct Turkish data:
same status and JSON, immutable file bytes, note digest and stale edit,
template CRUD, project delete guards, conversation tags/summary, owner
scope, absent resources, read/export of restored nonempty typed history,
literal owner-specific search, completed/failed Work exports, atomic
fork and revoke rollback. A copied branch is deleted through the same
HTTP contract; both original restored backup bytes remain exact.

First local history fixture comparison failed at GET /api/tasks because
the original A SQLite seed contained a subsequently failed busy-inspection
job absent from the snapshot actually restored. Recreate two SQLite
references from the exact verified A/B backup bytes with a pre-comparison
digest/equality gate, not from mutated fixture objects. The corrected
native Linux PostgreSQL 17.12 run passed all eight groups and all new
resource/history markers; Windows CI required. Product default and actual
user data remain unchanged. Next: actual asynchronous chat/backup lifecycle,
native portable provisioning/enrollment/canonical schema, admin/knowledge
and memory, without delaying independent OCR/WebSearch implementation.

### Workspace backup HTTP contract — three additional paths (QA)

The 30 synchronous HTTP routes passed native Windows/Linux [CI 53015810908](https://github.com/TurkuazSoft/Nova10/actions/runs/53015810908) on 695c135.
The next isolated QA-only host qualifies the existing GET backup/export,
POST backup/inspect and POST backup/restore using the separate native
read and dedicated restore ports; no additional product configuration,
role grant, public API or workspace capability is advertised. Existing
early body/Host/Origin/CSRF admission is reused without weakening the
default SQLite behavior. Inspect produces the same ready/nonempty result
and single-use exact byte/binding receipt; restore still checks target
under the writer lock. An explicit POST with the inspected receipt is
the existing UI's confirmation, not a background restore.

Two independently restored synthetic owners, actual HTTP against the
same SQLite controller/reference, exact byte export before and after,
content hash, changed bytes, bad proof/origin, replay, empty-target
and other owner checks, final native observation loss rollback, logout.
First local failure was a response-contract discrepancy: candidate
WorkspaceConflict BACKUP_INSPECTION_REQUIRED flowed to generic 409,
where SQLite returned the specific error; preserve the exact specific
response only for that code. Focused regression verifies the mapping.
Corrected actual Linux PG17.12 all eight groups and all three new backup
HTTP marker keys PASS. No product exposure or real user migration;
Windows CI is required. The [consolidated queue](next-development-queue.md)
tracks earlier gaps. Next: asynchronous chat HTTP/worker integration
(with fencing and bounded inference outside the session lock); native PG
runtime and real system/data adapters; OCR/Web Search independent progress.

### Async chat through existing HTTP controller (QA-only)

The exact previous backup candidate 2e068a62d6a661331517ab6f4a259b985d279bd0
passed six CI jobs ([53027614684](https://github.com/TurkuazSoft/Nova10/actions/runs/53027614684)).
Native Windows PostgreSQL receipt, packaged app and OCR artifacts were
independently checked. Next candidate adds only three existing chat paths
(POST submit, GET receipt, POST Work cancel) to the isolated test host.
No startup config or workspace capability is advertised.

Use the established controller validation and WorkspaceLocalChat lifecycle,
the fixed synthetic loopback Ollama provider, and the PostgreSQL reservation
port with DB-issued generation plus native owner/session identity. The
HTTP admission path and worker finalization both take session then chat lock;
already-bound DB methods do not reenter the non-reentrant session lock.
Provider inference runs outside both locks and DB transactions. Cancel and
stop can only fail a matching current reservation; late results do not
revive terminal jobs. A re-pair invalidates the original binding, even for
the same owner; trusted exclusive fixture recovery is owner-scoped, not a
public HTTP action or a constructor-wide restart of jobs.

Actual two-owner restored schema14 PostgreSQL and independent SQLite HTTP
references prove exact Ask and Work responses, replay without duplicate
provider calls, running/busy/conflicting requests, bad proof/origin, provider
model mismatch, Work cancellation, revoked-owner late results and explicit
stop/restart. Original backup bytes are checked again after deleting only
test conversations. The new explicit QA candidate requires a fixed provider;
local time, knowledge-selection and production model activation are not
qualified by this test. No live user DB changes. Linux actual PostgreSQL
17.12: all eight real fixture groups and all seven chat receipt keys
PASS (three method-route pairs, parity/scope/replay/cancel/revoke/stop-restart).
Native Windows CI for the new candidate remains required.

### Independent document/knowledge adapter (no cutover)

The existing SQLite knowledge store is a separate database from chat
and workspace data. A separate PostgreSQL adapter now reuses the same
document validation, immutable source and revision chains, byte limits,
OEM exact search and logical document export/restore operations. The
shared statements use fixed dialect tokens and bound values, including
UTF-8 byte length and deterministic binary collation. Existing SQLite
schema and paths are unchanged.

Five PostgreSQL data tables (owner guard, collections, documents, pages,
page revisions) use forced RLS and composite owner keys/FKs. The dedicated
knowledge connection cannot access the system account table or modify
source bytes/saved revisions; the test role gets SELECT/INSERT on the
four immutable data tables and locks only its pre-enrolled owner guard.
Owner scope derives from the existing trusted native enrollment/session
binding, not a request field. Transactions verify connection role,
RLS/table ownership, empty context, owner admission at final commit and
per-owner serialization; reads are repeatable read. A role credential is
not a multi-tenant public API: it stays within the trusted host, with
no direct SQL access exposed. Schema installation and guard enrollment
are explicit administrative provisioning; no automatic install or
legacy-data migration is performed.

Native Linux PG17.12 and isolated Psycopg 3.3.11 test the exact same
document operations against independent SQLite data: collection/list,
source-byte dedup, metadata, selected page, exact OEM, revision and
immutable export, fresh-receipt restore, stale revision, no overwrite,
two owners with identical IDs but different edits, rollback on final
owner loss and exact reconnect, unscoped and cross-owner SQL denial,
different-owner writer independence and same-owner lock. First actual
run exposed PostgreSQL duplicate implicit aggregate column labels
(coalesce); explicit unique count/byte/page aliases correct the shared
query without changing SQLite output. The parser receipt is synthetic;
native end-to-end application PDF acceptance is separately tracked.
Windows CI, owner-authenticated KnowledgeOwner integration, real
portable DB provisioning, whole-account backup and migration remain
open. No product backend switch, live database access or release.

### Owner-bound knowledge service and real HTTP

The existing KnowledgeOwner now resolves its repository through its
opaque paired binding when a trusted composition supplies the
PostgreSQL store. SQLite remains the default. No request can select
the backend, owner, native admission, or database configuration. The
existing authenticated session lock serializes short native owner
checks, then the per-binding repository verifies owner and RLS
transactional scope. Parser extraction remains outside session and
database locks. The worker checks eligibility before launch and
through its cancellation callback, and the final write transaction
still verifies precise binding, owner, and revision. Storage/connection
failure maps to a fixed 503; a closed store no longer advertises
knowledge access. Ordinary cookie pairing cannot confer the scoped
knowledge capability, including the large-body admission gate.
Existing knowledge HTTP paths, explicit lookup grant and logical
document backup bytes are unchanged.

A real disposable PostgreSQL and actual loopback HTTP server exercise
two separately enrolled owners with the same collection IDs but
separate source/revision data. Unbound pairing, changed observation,
durable database enrollment revocation (same observation), stale
pairing after revision re-enrollment, old collection/lookup epoch,
and direct large upload declaration without current owner admission
are denied. Ingest and restore use the actual service/worker and a
fixed synthetic parser receipt; explicit cancellation, logout, native
observation loss and durable revoke discard late results. The source
backup bytes are restored exactly; both owners' original documents
remain unchanged. A poisoned PostgreSQL connection is closed and
sanitized without returning driver details. No alternate public routes
or shared workspace data endpoints are admitted in the test host.
Windows CI, actual native owner-authenticated product startup,
native parser/real OCR integration and live migration remain open.

### Portable motor hazırlığı (ürün yerleşimi, native kabul bekliyor)

`tools/portable_postgresql.py` trusted-host installer: sabit EDB Windows x64
17.12-4 arşivini (386261230 byte, SHA-256 a8cc32b7...0502806a08)
örtük ağ erişimi olmadan hazırlayabilir; açık host indirme seçeneği yalnız
sabit HTTPS kaynağı kullanır. `runtime/postgresql/runtime-v17.12-4/pgsql`
altında 1473 dosyanın sabit içerik özeti, CRC, yeniden kullanım ve
değiştirilmiş/izinsiz dosya reddi. SQLite veya kullanıcı DB'ye dokunmaz.
PGDATA ayrı kalır; initdb/owned process lifecycle, kimlik ve ürün yönetim
merkezi izni bu aşamada etkinleşmez. Windows native QA mevcut fixture'ı
bu aynı uygulama içi motor yolundan çalıştırır; CI kanıtı bekleniyor.

### Portable runtime Windows native ACL regression (1 Ocak 2027)

FF9720 native Windows Foundation 53079218964, PostgreSQL job 164364717769:
verified DLL hashes and normal initdb --version PASS, restricted token
read/execute Win32 5 for payload, cluster target Win32 2; actual initdb
restricted re-exec failed C0000135 in INITDB_SHOW, no receipt. New
runtime hierarchy invalidated the old relative parent calculation.
Python 3.14 Windows mkdir(0700) used by tempfile also installs a
special DACL instead of inheriting the direct runner user SID grant.
Use a unique child at the owned app root with normal inherited Windows
ACL (POSIX 0700); no broad grant, recursive ACL mutation, elevated
process or weakened restricted token. Resolve cluster as the exact
fixture sibling of app-root before impersonation. Unknown roots and
old offset rejected; failed restricted precondition prevents starting
an inaccessible DB. Full native init/driver/role/HTTP and artifact
gates unchanged. Focused local regression PASS; exact new Windows
native result still required.


### Ayrı PGDATA ve aynı cluster yeniden başlatma (host adayı)

`tools/postgresql_cluster_layout.py` yalnız native supervisor tarafından
önceden sahipliği ve izolasyonu sağlanmış boş data root altında `initdb`
çalıştırır; runtime motoru ayrı kalır. Geçici bootstrap parolası komut
satırına yazılmaz, stage temizlenir; SCRAM ve yalnız IPv4 loopback HBA,
config hash ve cluster kimliği kontrolü, mevcut/unknown cluster ve
postmaster.pid üzerine yazmayı reddetme. Native Linux PG17.12 QA aynı
cluster'ı durdurup başlattı, PostgreSQL system_identifier ve iki owner'ın
verisi/rolleri değişmedi. Önceki 8 grup/14 knowledge kontrolü de PASS.
Windows native Foundation 53082392061, 6/6, üç exact artifact PASS; native aynı cluster restart/SCRAM PASS. Native kullanıcı ACL/credential vault/process sahibi
ve uygulama başlangıcına bağlama hâlâ ayrı kapı; bu helper tek başına
yetki, canlı migration veya varsayılan PostgreSQL geçişi değildir.

Windows cluster init stage de doğrulanmış private root ACL mirasını korur;
POSIX 0700 değişmez. Native Windows sonucu PASS.


### Windows bootstrap credential custody (host candidate)

Windows managed-cluster preparation now supports an explicit protected bootstrap
credential committed together with a newly initialized cluster. The existing
private data root remains the prerequisite; the encrypted
`db/.nova10-bootstrap.dpapi` metadata is not a SQL record or user logical
backup member. Current-user DPAPI with no UI or machine-wide protection binds
the encrypted blob to the canonical cluster UUID and exact bootstrap role.
The marker binds the blob digest; unbound ciphertext, missing/changed marker,
wrong identity and modified configuration fail closed. The existing temporary
initdb password file is removed before atomic directory promotion. No plaintext
credential is added to arguments, persistent settings, logical backup or logs.
Reopening a stopped cluster uses the existing marker and protected credential,
never guesses a password or initializes over existing data. Losing the Windows
profile may make recovery unavailable; separate explicit recovery/migration
is required. This does not isolate mutually untrusted code under the same OS
account, replace native root ACL verification, persist non-bootstrap DB role
credentials, or authorize product startup. The ordinary SQLite default remains.

Windows native fixture requires actual DPAPI roundtrip, cross-cluster/role and
truncated/tampered ciphertext rejection, use of the reopened password for
actual SCRAM authentication, and same-cluster restart with preserved data.
Linux retains the independent fixture without pretending to run DPAPI.
Native Windows DPAPI roundtrip/negative and reopened SCRAM verification passed job in Foundation 53091379703 (artifact 18381992922); full Foundation acceptance still pending at the time of this entry. Product supervisor ownership,
credential roles, identity binding and real-user cutover remain separate.

References: Microsoft Win32
[CryptProtectData](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)
and [CryptUnprotectData](https://learn.microsoft.com/windows/win32/api/dpapi/nf-dpapi-cryptunprotectdata).

### Windows owned portable database lifecycle (host candidate)

The fixed host helper `WindowsPostgresJob` verifies the immutable portable
runtime, protected stopped-cluster marker and private-root prerequisites.
A dedicated unnamed kill-on-close Job is attached to the fixed `pg_ctl`
process at creation (Windows 10 / Server 2016 attribute list); the initial
thread remains suspended until explicit membership succeeds. Child postmaster
and descendants inherit the Job with no breakaway. No shell, ambient PG
environment, service installation or existing server takeover. PostgreSQL
17.12 pg_ctl uses CreateProcessAsUser with STARTF_USESTDHANDLES; the native
launcher passes only two explicit private file-backed stdio handles through
the handle-list attribute, never ambient handles or pipes. Runtime is
reverified before the fixed stop. Before use
and before a fixed fast stop, the retained original postmaster process handle
must be live and a member of the Job, image must match the pinned runtime,
bounded pidfile must match PGDATA/port/ready metadata, and the native IPv4
listener table must identify the same loopback PID. The host never signals a
PID from an untrusted file alone. These checks rely on the host's private
root/lease with no concurrent same-account writer between checks and pg_ctl.
Failed startup or failed stop only terminates this Job, drains its processes,
waits for the retained handle and preserves stale metadata for explicit
recovery (no stale pidfile deletion/reinitialization). Unexpected interruption
inside OS APIs is not claimed to have formal transactional semantics.

The native Windows synthetic fixture requires graceful owned stop, new Job
restart of the exact same cluster with role/data/system identifier preserved,
occupied loopback refusal with an independent listener still serving, and
abnormal cleanup of a different disposable cluster/port. A new internal port
is permitted on restart; no external listener is displaced. The Linux fixture
retains its prior independent native process path. Windows native results
are pending; this host boundary is not authorization for real owner data,
nor a replacement for native application admission/ACL/lease, Rust authority
integration, provisioned role credential custody, system/identity composition
or default PostgreSQL cutover.

References: Microsoft [Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects),
[UpdateProcThreadAttribute](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-updateprocthreadattribute),
[IsProcessInJob](https://learn.microsoft.com/en-us/windows/win32/api/jobapi/nf-jobapi-isprocessinjob),
[GetExtendedTcpTable](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getextendedtcptable),
[PostgreSQL 17.12 pg_ctl source](https://github.com/postgres/postgres/blob/REL_17_12/src/bin/pg_ctl/pg_ctl.c),
and PostgreSQL [pg_ctl](https://www.postgresql.org/docs/17/app-pg-ctl.html).

### Protected Windows roots and exclusive host leases (native candidate)

New local-drive application-owned PostgreSQL runtime and cluster roots are
created as direct children using a native security descriptor with the current
TokenUser explicitly recorded as owner and exactly two protected inheritable
full-access allow ACEs (current user and SYSTEM). No broad group, elevation,
recursive ACL change, or mutation of an existing unprotected root. Existing
roots are opened with native READ_CONTROL/attributes and reparse-point
awareness; the actual handle is checked for directory type, owner, protected
DACL and exact two allow ACEs, then held without delete sharing. Creation
fails closed if the filesystem cannot preserve this descriptor. Ancestors
must already belong to the trusted application host; same-account hostile
writers and privileged administrators/SYSTEM are not a separate security
boundary, and this root check is not a comprehensive per-file ACL audit for
arbitrarily modified existing descendants.

Protected Windows initialization takes the cluster's exclusive existing
runtime-instance byte lock before entering initdb staging. Its empty lock file
is management metadata, not a database or credential. The exact runtime
installation root uses the same lease and refuses replacement. The fixed
Windows PostgreSQL Job obtains both native root handles and OS locks in stable
runtime-then-cluster order before startup/credential lookup; retains both
through stop/drain or abnormal Job cleanup. No second engine/process starts
while the lease is held. Root handles prevent ordinary rename/delete while
held, not a claim that every ancestor path manipulation is impossible.
A failed native ownership check never repairs existing ACLs or resets DBs.

Actual Windows QA now requires native protected ACL creation, unchanged
unprotected-root refusal, held-directory rename and competing-lease denial,
the job's two leases retained during actual DB ownership, and all previous
restricted-token read, DPAPI, native Job lifecycle, SCRAM and DB/HTTP gates.
Linux remains independently tested. Windows results for this candidate are
pending. Native Windows application / Rust authority integration, real
operator identity, remaining database roles and safe actual user-data
migration are still separate gates. No production configuration or default
storage is switched by these helpers.

References: [CreateDirectoryW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createdirectoryw),
[CreateFileW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew),
[GetSecurityInfo](https://learn.microsoft.com/en-us/windows/win32/api/aclapi/nf-aclapi-getsecurityinfo),
[Security descriptor control](https://learn.microsoft.com/en-us/windows/win32/secauthz/security-descriptor-control).

### Durable owner enrollment repository (next candidate; not activated)

The existing tested enrollment SQL has been moved from the synthetic QA
harness into `repositories/postgresql_owner_enrollment.py`. New empty
schema DDL uses literal product roles (`nova10_owner`,
`nova10_workspace_auth`); the existing isolated QA role pair is selected
only by the trusted QA caller. Neither path creates roles nor enrolls a
user, changes an existing schema, or grants browser authentication. The
dedicated private auth connection checks the exact login role and rejects
elevated credentials and stale transactions. Same-thread final admission
checks retain the PostgreSQL row lock; concurrent access fails closed
rather than inverting the session/admission lock order.

Real Linux PostgreSQL 17.12 exercised the identical repository in the
existing full native QA, including wrong role, stale transaction,
same-thread reentry and concurrent refusal. Native Windows acceptance,
actual product role/credential provisioning, native owner authority and
user migration remain open. SQLite startup remains unchanged.

The fixed `postgresql_product_identity.py` initializer now creates the
empty `nova10` system/data schema with one non-login owner and five
separate non-inheriting login roles (system, workspace auth, data,
knowledge, restore). It requires an already admitted dedicated bootstrap;
no web or startup path invokes it. It refuses existing roles, unexpected
schemas or ordinary public objects and repeat initialization. PostgreSQL
role and schema changes are transactional. Local libpq creates SCRAM
verifiers; neither plaintext passwords nor verifier values enter receipts.
Only auth and system have the initial minimal schema/table grants.
The data/knowledge/restore roles intentionally have no schema privileges
until their fixed repository DDL is installed. Login role membership is
checked before the reader opens. The native fixture creates a separate
empty database and exercises actual credentials, no implicit enrollment,
cross-role denial and duplicate/contaminated initialization refusal.
Production role password vault, final owner enrollment and full data
schema/product wiring are still required; no live database changes.

### Shared product workspace and knowledge schema candidate

The existing validated workspace tables, constraints, RLS and fork function
are now defined in `repositories/postgresql_workspace_schema.py` rather
than the QA harness. The same DDL executes for fixed product and QA roles;
the QA rows remain in the harness. The knowledge schema similarly shares
one fixed provisioning function. Both are installed as part of the single
empty product identity transaction, with separate workspace and knowledge
login grants. The restore login still cannot access either schema.
Historical fixture receipt rows are never seeded in the product path.
Trusted bootstrap-only new-owner enrollment creates the account, SID
enrollment, default workspace settings and knowledge guard atomically;
duplicate SID or last guard failure rolls back, never replaces existing
accounts. Local Windows account observation is not approval by itself,
and no startup or HTTP entry point invokes enrollment.

The disposable actual PostgreSQL 17.12 fixture exercises two synthetic
owners with identical project and collection IDs through the actual
product-named workspace/knowledge roles and adapters, cross-role denial,
RLS context reset and durable admission. Native Windows verification,
role-password custody and actual product native authorization remain
required. No existing user database was changed.

### Protected role credential catalog (native Windows candidate)

Product provisioning now accepts only a validated host cluster UUID on
Windows, generates distinct random role passwords after the fresh-schema
checks, and seals all five with current-user DPAPI. Its separate entropy
domain binds the cluster UUID, actual server system identifier and fixed
role. The encrypted catalog is inserted inside the same database
transaction as role creation and schema DDL. There is no dual-write
file/DB window for role credentials or plaintext fallback. The ordinary
system, auth, data, knowledge and restore logins have no access to it.
Only a trusted bootstrap connection to the fixed local database can
reopen credentials; membership, role attributes, exact roster, ciphertext
digests and domain are checked before unsealing. A missing or altered
catalog is refused, not repaired by regenerating credentials.

The native Windows fixture tests real DPAPI/SCRAM for all five logins,
an injected second-seal failure with transaction rollback, wrong cluster,
wrong role, swapped/tampered ciphertext and system identifier refusal,
normal role access denial, and reconnect with the same catalog after the
owned native cluster restart. The Linux fixture retains explicit synthetic
credentials and reports DPAPI NOT_RUN. The Windows role vault is not yet
accepted until exact native CI, and no product entry point invokes it.
Trusted native owner authorization, secure application composition and
migration remain separate. DPAPI is not protection against an arbitrary
hostile process running as the same OS user.

#### Windows abnormal cleanup: listener vs exclusive port reuse

The native Windows candidate reached the abnormal Job cleanup but failed
the final immediate exclusive bind probe (`PG_QA_JOB_ABORT_PORT`, after
the owned Job was terminated and drained). The failed run did not capture
the TCP connection states, so the cause is not presented as proven.
Microsoft documents that an exclusive Winsock address may remain
unavailable after the listener closes while accepted connections complete
their TCP lifecycle ([SO_EXCLUSIVEADDRUSE](https://learn.microsoft.com/en-us/windows/win32/winsock/so-exclusiveaddruse)).
The QA now separately checks the real IPv4 owner-PID ALL table using
[GetExtendedTcpTable](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getextendedtcptable),
bounded exclusive bind probes, and actual loopback connection refusal.
An explained loopback-only TIME_WAIT state is recorded explicitly as
`TIME_WAIT_NOT_REUSABLE`, not as a free port; any live connection/listener,
non-loopback row, unexplained bind error or accepted connection fails.
Native Job termination/drain and retained process handle checks are
unchanged. Startup always requires a genuinely free port; no SO_REUSEADDR,
port seizure, PID kill, or stale PID cleanup is added.

### Native-scope workspace host and shared HTTP dispatcher

The scoped settings/projects/history/files/notes/prompt/tasks and chat
dispatch used by the native PostgreSQL QA has moved to
`controllers/postgresql_workspace_controller.py`. It reuses the canonical
controller's validation/projection, the existing session lock and the
durable enrollment check. Unsupported routes are denied, never redirected
to an unrelated SQLite store. The host-composed controller also supports
owner-only backup export; restore is still unavailable in the product.

`tools/postgresql_workspace_host.py` composes the existing enrollment,
workspace, chat-job, knowledge and export repositories with separate
auth/data/knowledge connections. The Windows host must retain the native
job for the exact prepared cluster. The three fixed role credentials are
unsealed with a short-lived bootstrap login that is closed before the
normal logins. Loopback address and port, server identity, SCRAM, idle
transaction state, restricted role attributes, membership and empty owner
context are checked; inherited PG environment configuration is refused.
Partial connection failure closes acquired connections. The approved
foreground local terminal can issue a pairing only for an existing active
enrollment; the current native account is rechecked before binding and
before repository operations. This is not a browser or system-admin grant.
Shutdown stops the session and controller workers before closing the
private connections; the owning supervisor then stops the job.

The same real HTTP dispatcher is exercised by the existing native parity
suite (30 data, three backup and three chat routes, with the separate QA
restore role). The product-named role fixture now also opens the actual
workspace host and checks two synthetic owners, owner-specific reads and
writes, export, denied unbound/stale-owner/unsupported requests, and
connection cleanup. Windows checks opening from the protected vault through
the retained native job and reopening after the same cluster restarts.
The Linux native fixture uses ephemeral synthetic credentials only.

The host graph is not yet selected by normal `nova10` startup. The fixed
portable Python driver acquisition/loading, native foreground initialization
and admission, product chat/model selection/knowledge controller wiring,
restore grant and real data migration remain separate gates. SQLite
remains unchanged and no real user data is opened or migrated.


### Windows abort evidence follow-up

Foundation 53110553544 at 77fc1b7 failed native Windows PostgreSQL after
loader and restricted-read PASS, with `PG_QA_JOB_ABORT_LISTENER` at
PG_CTL_START. The old test used that same code for two distinct assertions
(actual TCP refusal and subsequent table snapshot); the log does not prove
which failed or an actual orphan. Keep the original native job drain and no
port reuse requirement. The new bounded verifier explicitly binds the
outbound probe to a distinct source port, rejects any accepted connection,
requires a genuine Winsock 10061 refusal, and remeasures both exclusive
bind and exact TCP rows after the probe closes. Unexplained bind failure,
non-loopback/live rows and timeout are not accepted. Fixed diagnostic
classes distinguish connect timeout/error/acceptance, source exhaustion and
post-refusal state. This is an evidence-quality and race correction, not
a claim that the failed runner had TIME_WAIT or a self-connect. Native
Windows revalidation is required.

### Explicit Windows TCP completion preflight

Foundation 53111140498 (1c8d711) failed specifically with
`PG_QA_JOB_ABORT_CONNECT_ERROR` (not an observed accepted connection).
CPython 3.14.11 socketmodule.c defines SOCK_TIMEOUT_ERR as WSAEWOULDBLOCK
on Windows, so the previous timed connect_ex could misclassify a local
timeout as an unknown error. The log did not retain the actual status;
this is a verified harness defect, not a proven explanation of that run.
It also repeatedly cancelled probes after one second, which can preempt
real TCP refusal. Use explicit nonblocking connect plus Winsock select
write/exception readiness and SO_ERROR, allowing up to eight uninterrupted
seconds per attempt within a bounded sixteen-second interval. Only a real
10061 refusal plus a fresh exact exclusive bind and TCP table may pass.
Before any database action, a private synthetic bound/non-listening socket
must refuse and an actual listening socket must accept. Distinct phases
and a closed vocabulary of Winsock statuses distinguish probe failure from
database lifecycle. All actual Job custody and existing gates remain.
References:
https://github.com/python/cpython/blob/v3.14.11/Modules/socketmodule.c
https://learn.microsoft.com/en-us/windows/win32/api/winsock2/nf-winsock2-select
### Optional portable Python driver in the PostgreSQL runtime

The managed Windows database uses the unmodified pure-Python
[Psycopg 3.3.11 wheel](https://pypi.org/project/psycopg/3.3.11/)
(229,589 bytes, SHA-256
`df7bcaeacddfe33dd05bf8d83b1ea575af3a1f79346f6a675f5f78d32eccc94e`).
It is acquired only on explicit host request, into
`runtime/postgresql/driver-v3.3.11/` beside the existing pinned engine.
Its LGPL-3.0-only notice, metadata and source links remain in the original
wheel; no wheel modification or bundled native psycopg alternative. The
embedded Python already supplies pinned tzdata; typing_extensions is not
required by this wheel on Python 3.14. Release/license review remains
separate. See [Psycopg installation](https://github.com/psycopg/psycopg)
for upstream source and license.

A verified existing engine is mandatory; preparation holds the same
protected runtime lease and publishes only a hash-checked, bounded wheel.
Explicit checked local input or exact official HTTPS download is supported.
Existing unknown/tampered files are refused, never repaired or overwritten.
No pip, global Python, service or system PATH change occurs.

The loader requires the exact isolated embedded CPython 3.14.11 and
runs before workers or any Psycopg import. It binds the actual pure-Python
module origins to the verified wheel, the actual native libpq handle to the
pinned engine's binary path, and verifies loaded private DLL origins. A
temporary process-only PATH for the upstream ctypes finder is restored
before workers start, including on failure. A foreign module, failed import,
or different runtime cannot silently fall back or reload in the process.
The runtime lease and owned job keep this scope fixed. Loading the driver
does not authorize database access or change the product default.

Native Windows QA now uses this actual optional installer and embedded
loader instead of extracting Psycopg straight into the disposable Python
site-packages directory. It checks acquisition/reuse, tamper refusal,
environment restoration and same-runtime reuse; existing native PostgreSQL
connection/role/HTTP/restore/knowledge/restart gates remain mandatory.
Normal Nova10 startup still has no PostgreSQL cutover; actual first-run
native provisioning and product UI acceptance are not claimed.


### Native fresh cluster and database provisioning candidate

The host-only `tools/postgresql_windows_provision.py` composes the existing
pinned portable engine, immutable runtime lease and protected separate data
root. The fixed native initdb path admits only the one new stage generated by
the cluster preparer, the selected fixed bootstrap name, SCRAM, UTF8 and the
exact pinned share directory. The Windows Job owns both the show preflight
and actual initdb, with bounded process wait, fixed private stdio, no
breakaway, drain and kill-on-close failure handling. Existing cluster files
and credentials are not replaced. The same native path is now exercised by
the disposable Windows QA, including duplicate initialization refusal.

A separate owned-server operation admits only the original default databases
and bootstrap, verifies the loopback SCRAM-maintenance connection and native
job, creates the new nova10 database from template0 and calls the existing
atomic system/data/role-vault initializer. All five actual logins are checked;
no accounts are inserted. The database creation transaction boundary is
explicit: an interrupted initialization may leave an incomplete isolated
candidate, which is never automatically repaired, destroyed or accepted.
Repeat initialization refuses without changing ciphertext or account counts.
Normal reopen and distinct foreground owner approval/enrollment are subsequent
work; no paired operator privileges, real user migration or product default
are changed. Native Windows proof pending for this candidate.

### Windows portable ayrı ilk kurulum (kanonik aday)

`nova10.exe --postgresql-setup` yalnız yerel Windows konsolunda ve açık
kullanıcı seçimiyle çalışan isteğe bağlı kurulum yoludur. Normal Nova10
başlangıcı, SQLite, mevcut WA/QA ve çalışma alanları değişmez. Yeni deneme
deposu OS kullanıcı verisi altında `Nova10-PostgreSQL-QA` korumalı ve
ayrı köktür; paket bağımlılıkları `runtime/postgresql/` altındadır. İlk
kurulumda yalnız sabit hash-pinli yaklaşık 387 MB motor ve sürücü
indirilebilir. Var olan hatalı runtime ya da eksik/belirsiz cluster
yeniden kurulmaz, silinmez veya onarılmaz.

Mevcut durmuş cluster'ın exact marker ve DPAPI vault bilgisi root lease
altında okunur, native Job aynı receipt'i kendi runtime/data lease'leri
altında yeniden doğrular. Beş sabit rol login'i gerçek SCRAM ile
kontrol edilir. Yeni hesap yalnız ayrı konsol onayı ve değişmemiş native
account observation ile atomik oluşturulur; transaction sonundaki custody
kaybı rollback yapar. Aktif mevcut hesap aynı ID ile korunur, tekrar
enrollment yok; pasif kayıt reddedilir. Kurulum iptal edilirse kullanıcı
kaydı oluşturulmaz. Native job durdurulur, açık kullanıcı workspace'i
veya tarayıcı/admin yetkisi verilmez. Eksik ilk database aşaması otomatik
tekrar edilmez. Bu komut migration, normal PG startup veya webUI değildir.

Sabit native QA aynı host reopen ve yeni sentetik hesap iptal/kayıt/tekrar
yolu ile; paket QA gerçek EXE'de redirected stdin ile hiçbir runtime
veya kullanıcı verisi yazmadan ret ile kabul eder. Kullanıcının fiziksel
Windows hesabı, çevrimiçi ilk indirme ve normal PG workspace startup
henüz doğrulanmış değildir. Native kanıt beklemede.

### Ayrı PostgreSQL çalışma alanı (ilk data-only ürün adayı)

`nova10.exe --postgresql-workspace` yalnız önceden kurulmuş ayrı korumalı
cluster ve mevcut aktif Windows hesap kaydıyla çalışır. Yeni veritabanı
yaratmaz, indirme, otomatik kayıt veya SQLite geçişi yapmaz. Exact
runtime/driver, durmuş cluster, vault, beş rol ve kayıt guard kontrolü
sonrasında mevcut owner-bound PostgreSQL controller ve mevcut loopback
HTTP transport açılır. Native control plane yoktur. Konsol onayından
sonra tek kullanımlık mevcut browser fragment handoff normal WebUI'ye
geçer; kod loga yazılmaz. Enter/Ctrl+C ile oturum durur, DB bağlantıları
kapanır ve native Job sonlanır.

Ayrı deneme alanında projeler, not/dosya, sohbet geçmişi, kişisel ayarlar
ve dışa aktarma mevcut gerçek PostgreSQL repository yollarını kullanır.
Sohbet modeli/inference, bilgi tabanı/OCR, geri yükleme ve yönetim
henüz bağlı değildir; UI bunları etkinmiş gibi göstermez, data-only
etiketi ve yalnız yedek indirme sunar. Varsayılan SQLite korunur.
Durum bildirimi de geçerli CSRF ve aynı durable native account binding
gerektirir. Kullanıcı değişince önceki oturum API ve readiness reddedilir.
Native QA mevcut fixture üzerinde gerçek HTTP/PG scope, veri, yedek ve
yetki kaybı kanıtı; paket QA gerçek EXE noninteractive refusal kontrolü.
Fiziksel kullanıcı konsolu ve gerçek browser kabulü halen NOT_RUN.

### PostgreSQL çalışma alanında yerel model (aday)

Ayrı çalışma alanı açılırken ayrıca yerel model kullanımı seçilebilir.
Varsayılan data-only çalışma alanı korunur. İzin verilen oturumda mevcut
portable Ollama motoru, yalnız açık motor hazırlama işlemiyle açılır;
kurulu modeller doğrulanmış native listener üzerinden listelenir.
Model otomatik seçilmez veya indirilmez. Seçim yalnız mevcut oturumun
envanteri ve doğrulanmış digest ile yapılır; eski owner-bounded sohbet
rezervasyonları sadece bu oturumun sahibinde interrupt edilir.
Sohbet mevcut PostgreSQL fenced job repository'sinde saklanır;
model çalışırken veri transaction açık tutulmaz. Owner/oturum kaybı
veya değiştirilmiş model/digest geç yanıtın yazılmasını engeller.
Genel admin, model indirme kataloğu, OCR, restore ve doğrulanmış zaman
bağlamı bu PostgreSQL modunda henüz açılmaz.

Windows paket QA daha önce aynı çalışmada indirilen ve gerçek model
testini geçen SmolLM2 motorunu tekrar kullanır; ayrı disposable korumalı
PG cluster oluşturur. Explicit owner-bound model seçiminden sonra gerçek
yanıt, idempotent tekrar, aynı iki mesaj, export, revoke ve native cluster
restart sonrası aynı konuşma kontrol edilir. Bu native kabul henüz
çalıştırılmadı; fiziksel kullanıcı hesabı ve production geçişi ayrı kalır.

### Ayrı PostgreSQL PDF bilgi tabanı (aday)

Kanonik ayrı çalışma alanı açılırken doğrulanmış mevcut native PDF
runtime varsa ayrı yerel hesap onayıyla bilgi tabanı yönetimi açılabilir.
Ollama seçimi gerekmez; model çalıştırma ve belge yönetimi bağımsızdır.
Aynı mevcut Yönetim Merkezi modalı kullanılır. Yalnız
`knowledge.manage` izni; genel admin, model kaynak seçimi/lookup grant,
OCR ve çalışma alanı yedeğini geri yükleme bu aşamada kapalıdır.
Mevcut SQLite yönetim davranışı değişmez.

PostgreSQLKnowledgeStore, KnowledgeOwner ve gerçek native PDF bridge
aynı owner admission + WorkspaceSession üzerinden çalışır. Ayrı
knowledge rolü ve FORCE RLS ile koleksiyon, orijinal kaynak bytes, sayfa
ve düzeltme zinciri korunur. Yükleme öncesinde ve native worker final
commit öncesinde bağlı hesap ve oturum yeniden doğrulanır. PDF belge
yedek indirme/yeniden yükleme kendi koleksiyonuyla sınırlandırılır,
native parser orijinal sayfaları yeniden doğrular ve mevcut belge üzerine
yazmaz. OEM arama birebir ve sayfa kaynaklı; model context/citation
henüz açılmaz. Ayrı çalışma alanı yedekleme/restore bundan farklıdır.

Linux gerçek PG + açıkça sentetik PDF receipt ile gerçek ürün HTTP
dispatcherı; Windows paket QA mevcut exact native PDF runtime ve aynı
disposable PG cluster'da gerçek PDF parse, literal OEM, correction,
belge export/restore, duplicate refusal, revoke ve native restart
sonrası byte equality. Windows native kabul bu adayda henüz beklemede;
fiziksel kullanıcı, OCR ve production migration ayrı kapılardır.

### PostgreSQL çalışma alanı yedek geri yükleme (aday)

Ayrı native PostgreSQL çalışma alanında kullanıcı açıkça kendi çalışma
alanı restore yetkisini seçebilir; varsayılan davranış salt export.
Mevcut korumalı cluster'ın sabit `nova10_restore` rolü yalnız bu
açık izinli native açılışta kullanılır. Bootstrap'in tek atomik ACL
adımı: exact FORCE RLS tabloları ve owner policy, no membership, mevcut
sabit restore rolünün beklendiği gibi boş veya exact column ACL olması,
terminal-only job insert kısıtı. Eksik/kirli ACL onarılmaz. Beklediğimiz
yeni izin yalnız gerekli SELECT/INSERT sütunları ve ayar satırı sütun
UPDATE ile sınırlı; system/knowledge/ordinary data rollerine grant yok.
Native custody kaybında işlem rollback; grant tekrarlandığında aynı
exact ACL ile no-op. Normal kullanıcı verisi/tabloları bu adımda taşınmaz.

Aynı önceden test edilen restore portu ve mevcut WebUI yedek paneli.
Yükleme öncesinde durable owner, CSRF, same-origin; doğrulanmış
schema14 mantıksal yedek, tek kullanımlık 300 saniyelik exact SHA preview,
boş/uygun hedef, owner writer lock ve commit öncesi yeniden kontrol.
Değişmiş bytes, tekrar, başka owner, dolu hedef ve aktif iş reddedilir;
başarısız restore rollback. Restore edilen geçmiş kayıtları model çalıştırma
yetkisi değildir. Kullanıcı hesabı/rolü/DB parolaları ve bilgi tabanı
dahil değildir: PDF belge yedeği ayrı kalır. Mevcut SQLite varsayılanı ve
verileri otomatik değişmez. Native Windows birleşik paket QA aynı gerçek
model+PDF fixture'da ikinci sentetik owner ile exact geri yükleme/replay,
ilk owner kaydı korunması ve restart sonrası export doğrular. Fiziksel
kullanıcı ve production migration ayrı kapılardır.

### PostgreSQL seçili PDF/OEM model bağlamı (aday)

Yalnız ayrı yerel PostgreSQL oturumunda hem portable model hem doğrulanmış
native PDF yetkileri açılmışsa mevcut bilgi tabanı lookup sekmesi görünür.
PDF-only oturum önceki yönetim kapsamını korur; genel yönetici veya harici
model yetkisi verilmez. Kullanıcı tek koleksiyon için geçici izin açar,
birebir OEM sonucunun sayfa/revizyon/SHA/offset metadata'sını seçer.
Metin tarayıcıdan kabul edilmez; server kaynağı tekrar çözer. Model sadece
tek mesaj için bounded alıntıyı görür, Work veya seçili dosya/not ile
birleşmez. Model öncesi ve terminal PG job commit'inden hemen önce aynı
oturum, grant epoch, kaynak sayfa ve revizyon doğrulanır. Kısa final
işlemi mevcut session kilidi altında, native exclusive cluster custody
ve PG durable owner kontrolü ile; fenced reservation yeniden doğrulanır.
Model çalışırken kilit tutulmaz. İzin kaldırma veya düzeltme sırası
değişirse cevap kaydedilmez. Tarihsel citation, gerçek kayıtla aynı
transaction; grant, epoch veya alıntı kalıcı kayda dahil edilmez.
Bu özellik otomatik RAG, OCR, internet veya başka kullanıcı kaynağı değildir.

Gerçek Linux PG ve sentetik model/PDF HTTP fixture'ı; gerçek Windows
birleşik paket fixture'ında native PDF -> local model codeword -> citation
-> history/backup/restart kabul kapısı ayrı. Fiziksel kullanıcı testi,
production migration ve release yetkisi yoktur.

### PostgreSQL yerel model kataloğu ve indirme (aday)

Ayrı native yerel model izninde mevcut katalog ve kurulu modeller açılır;
her indirme için ayrı açık onay, pinli resmi katalog kimliği, disk limiti
ve gerçek owned portable Ollama listener gerekir. Var olan tek worker,
stream/progress/cancel ve digest doğrulaması kullanılır; aktivasyon ayrı.
Oturum kimliği ve durable owner yalnız server içinde bağlanır; worker
periyodik owner/oturum/custody kontrolü yapar, iptal/revoke halinde mevcut
transport kapatılır, başka oturuma eski iş ilerlemesi verilmez. Yarım
dosyalar silinmez; otomatik etkinleştirme yok. Aktif indirme sırasında
yeni indirme, engine değiştirme ve sohbet reddedilir. Serbest yerel
klasör import ve provider API henüz açılmaz, katalog UI bunu gizler.
SQLite ve mevcut kullanıcı verileri değişmez. Gerçek native Windows QA
önceki test deposunu ayrı korur, boş izole test deposuna pinli küçük
modeli gerçek katalog HTTP rotasından indirir ve doğrulanmış model
ile mevcut PG+PDF context akışını çalıştırır; iki test deposu korunur.
Gerçek kullanıcı PC kabulü ayrı.

### Yerel PostgreSQL sistem tepsisi adayı

Mevcut `nova10.exe --postgresql-workspace` girişinde tüm gerçek yerel
onaylar ve ilk güvenli tarayıcı eşlemesi korunur. İsteğe bağlı tepsi
modu aynı süreç, Job ve dinleyiciyi sürdürür; ikon başarısızsa konsol
görünür kalır. Yalnız uygulamaya ait konsol gizlenir. Aç komutu yeni
yerel varsayılan-İptal native pencere onayı gerektirir. Eşleme kodu
gösterilmez; aynı Windows hesap gözlemi ve orijinal kayıt revizyonu
yeniden doğrulanır, eski web bağlamı iptal edilir. Onay, kapanış veya
süre dolumu ile iptal edilebilir. Yetki okunamazsa yeni eşleme yok;
uzayan belirsizlik ve sahiplik iptali yerel işlemi kapatır. Gözcünün
önceden izinli tek foreground döngüsü korunur, otomatik servis/başlatma
yoktur. Çıkış dinleyiciyi ve Job kaynaklarını kapatır. SQLite varsayılanı
ve gerçek kullanıcı verileri değişmez. Native aday, gerçek sahibiyle
fiziksel masaüstü kabulünden önce production değildir.
