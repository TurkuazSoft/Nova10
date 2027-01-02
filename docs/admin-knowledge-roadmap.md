<!--
Dosya Yolu: REPO_ROOT/docs/admin-knowledge-roadmap.md
Amac: Kullanici ile yonetim ayrimi, belge ve bilgi tabani kabul plani
Modul - Markdown | Version: 0.1.0
Bagimli Oldugu Katman: WebUI | Workspace | Authorization | Document
-->
# Nova10 — Yönetim Merkezi ve Bilgi Tabanı

30 Aralık 2026, kullanıcı talebi. Referans: [BURAK-ADMIN-001 aday
standardı, PR #47](https://github.com/TurkuazSoft/DevStandards/pull/47),
pin `26e7ffb4a3cd1286cb49416ed83232fe3724a6f4`; merkezi aktif
v3.6.0 değişmedi. Open WebUI [admin/user settings](https://docs.openwebui.com/getting-started/quick-start/settings/),
[document settings](https://docs.openwebui.com/features/knowledge/document-settings/),
[knowledge bases](https://docs.openwebui.com/features/knowledge/knowledge-bases/)
bilgi mimarisi referans; kod, marka ve üçüncü taraf ürün tasarımı
kopyalanmaz.

## Gerçek mevcut kaynak ve yetki matrisi

- `AdminPanel.tsx`: gerçek web-admin Genel/Kullanıcılar/Model Merkezi,
  parola onaylı hesap açma/onay/bekletme; native OWNER değildir.
- `SettingsCenter.tsx`: kişisel tercih, local model seçimi, model
  kataloğu/sağlayıcı, SMTP, zaman/konum, hafıza ve workspace yedeklemesi.
- `WebWorkspaceController` masaüstü paired grant: models.select,
  models.portable, models.acquire, models.providers ayrı ayrı.
  Web-admin `admin.panel.view` DEVREDİLMEZ; gerçek Windows kabul
  testinde paired oturum bu izne sahip değildir.
- `ProjectFiles.tsx`, WorkspaceData ve SQLite mevcut kapsamlı
  metin dosyası depolaması (TXT/MD/CSV/JSON/LOG); P0.41'de per-turn
  sınırlı metin eklentisi. PDF/Office parse, OCR ve vektör indeks
  hazır değil.

## P0.78a — ilk gerçek ayrım (mevcut bileşenler)

Kullanıcı Ayarları: Genel (kişisel model etkinleştirme), Arayüz, Hesap,
Veriler (kendi workspace yedeği), Kişiselleştirme, Hakkında.
Yönetim Merkezi: capability bazlı Motor, Model Kataloğu ve Model
Sağlayıcıları; gerçek web-admin için mevcut Kullanıcılar, Model
Merkezi ve SMTP. Tek AdminPanel, ortak kod, değişmeyen endpoint ve
depolama; listeleme artık gizlice motor kurulumu başlatmaz, açık
motor hazırlama düğmesi yönetim yüzeyindedir. Katalogdan model
etkinleştirme kişisel ayara döner. User/admin/native OWNER
birbirine dönüştürülmez. Menü görünürlüğü izin yerine geçmez.

P0.78a kabul: gerçek Chromium + mevcut paired loopback fixture ile
kullanıcı/masaüstü yönetim yüzeyi ayrımı, Users/SMTP yokluğu, motor
hazırlama explicit, sağlayıcı anahtarları bağımsız, tema ve model
katalog işlemi korunur. Eski gerçek web-admin hesabının server
guard'ları aynen korunur; native Windows paket ve son kullanıcı
makinesi ayrı. Zaman bağlamı mevcut atomik kullanıcı+makine profil
API'sini kullanır: bu fazda yeni yetki veya state migration yok;
bir sonraki ayrımda mevcut kayıtları koruyan kapsamlı machine/user
state ve API migration tasarlanır. Kişisel workspace yedeği genel
sistem yedeği olarak gösterilmez.

## Sonraki aşamalar

1. Sistem Genel ve kullanıcı/makine zaman-bağlam ayrımı: mevcut
   capability ve auth modeli ile ayrı veri kapsamı, geri dönüş;
   gerçek işlev yoksa menü gösterme.
2. Belgeler: kullanıcı seçimiyle PDF metin çıkarımı; sayfa numarası,
   dosya hash, boyut/sayfa/timeout sınırı, güvenli ayrı portable
   parser; PDF aktif içerik veya gömülü kod çalıştırılmaz.
   Scanned PDF ayrı OCR seçeneği ve gerçek test; görüntüden metin
   yoksa başarılı denmez. DOCX/XLSX ayrı doğrulama.
3. Bilgi Tabanı: yalnız izinli yerel içerik, tekrar önleme (hash),
   belge/sayfa-parça kimlikleri, indeksleme ve yeniden indeksleme,
   SQLite exact OEM araması + seçilebilir embedding/RAG, kaynak
   gösterimi ve düzeltme sürümleri. RAG yeniden model eğitimi değildir.
4. Kişisel görev ekranı: bağlı bilgi tabanı/dosyadan kaynaklı soru,
   ayrı Bilge tamamlama/çeviri kullanım modu; hiçbir belge veya prompt
   tool, OS, web-admin ya da native OWNER izni vermez.
5. Araç ve sistem yönetimi: yalnız gerçek çalışan backend özellikleri,
   yerel model varsayımı, cloud erişim ayrı yetki/veri/ücret onayı,
   owner-native işlemler mevcut güvenli kapılarda, geri alma ve
   sürüm/CI kanıtı. Workspace ve portable bağımlılıklar ayrıdır.

Üretim yayını, ana dal birleştirme, kullanıcı makinesinde gerçek
kurulum veya PDF okuma/indeksleme bu plan ile tamamlandı sayılmaz.

### P0.78a yerel kabul kanıtı

P0.77b exact CI 52720183594 4/4 ve artifact 18228607291
SHA256 579479e6fa9be08d93754130f62b515cf040774d33535139e927f70e20938a3f
doğrulandı. Gerçek Windows Qwen3/Gemma3 ürün conversion runner,
candidate reuse, duplicate denial, local Ollama inference, owned
parent/child cancellation, mevcut modellerin korunması PASS. Resmî
gated ağırlık NOT_RUN.

İlk yönetim ayrımı: 52 WebUI unit, TypeScript/Vite ve static contract
PASS. Resmî Chrome for Testing 151.0.7922.34 ile gerçek rebuilt React
+ paired loopback synthetic model/HTTP smoke iki modda (normal
eşleştirme ve desktop otomatik handoff) PASS. Ayrı admin/user
navigasyonu, paired kullanıcıda kullanıcı/SMTP admin seçeneklerinin
yokluğu, bağımsız sağlayıcılar, explicit motor hazırlama, Kıvılcım/
Nemotron katalog ve mevcut indirme/yerel kopya/kişisel aktivasyon
kontrolleri, mobil taşma ve temalar geçti. 82 odaklı Python testi,
eklenen doğrudan admin API negatif testiyle son 19 kontrol PASS.
Test Windows native ve gerçek kullanıcı hesabı kabulü yerine geçmez.
DevStandards #47 yerelde 114 dosya + 9 unit PASS; dört merkezi hosted
Windows job adımı/logu başlamadan FAIL (kök neden doğrulanamadı);
merkezi main ve release değişmedi.

## P0.79a — PDF ayrıştırıcısının bağımsız aday kabulü

- pypdf 7.4.2, BSD-3-Clause, [resmî PyPI](https://pypi.org/project/pypdf/7.4.2/);
  wheel 441183 bayt, SHA256
  `50c057d2928b337757944aff50d9da4f72666381f9f94f3684f490f1380bd3f7`.
  Lisans SHA256 `a97ac230e5f33ef10a5367a850eb01f91f1a0b064e34742c7794d2294557f524`.
  Bu yalnız QA girdi pinidir; ürün SBOM ve güvenlik denetimi ayrıca zorunlu.
- `python -B -m tools.verify_pdf_text_qa`: sadece sentetik PDF; 10 gerçek
  ayrıştırma kontrolü. Flate sıkıştırılmış ve sıkıştırılmamış sayfalar,
  iki ayrı OEM numarasının kaynak SHA256 ve gerçek sayfası, boş/grafik
  sayfa, bozuk ve şifreli PDF, 16 MiB, 100 sayfa ve metin limitleri.
  Linux CPython 3.12.16 yerel PASS, fixture SHA256
  `f2c5aadf2b53ee2a80758bc79982eaf4bc3b7b43340dfefded425103d205172b`.
  Ayrı Python `-I -B` süreci; Linux bellek/CPU/FD limitleri; Windows
  sentetik kabul mevcut CI'da ayrı. Henüz gerçek OS izolasyonu ve ürün
  izinleri yok; QA çalıştırıcısına kullanıcı PDF dosyası verilmez.
- Mevcut coding-WASI 3.14.11/Wasmtime 52.0.1 gerçek sabit deneme:
  `ModuleNotFoundError: zlib` ve `ZipImportError`; bu runtime'ın
  sıkıştırılmış PDF desteği yok. Coding runtime/4 KiB çıktı/kullanıcı
  kodu izinleri değiştirilmedi. WASI testi FAIL (uyumluluk); native
  PDF ayrıştırıcısının doğrudan sentetik testi PASS, birbirine
  karıştırılmaz. Mevcut bulut Linux Landlock sorgusu ENOSYS; native
  filesystem/network sınırı NOT_RUN. Sıradaki aday: ayrı, sabit
  PDF native host, Windows yetkisiz AppContainer/suspended Job
  ve Linux Landlock+seccomp; salt okunur pinli parser/runtime; PDF
  girdi borusu/çıktı sınırı, sonucun şema/hash/sayfa doğrulaması.
  Kullanıcı dosyası yalnız bu kapılar geçtikten sonra kabul edilir.
- OCR, bilgi tabanı, admin menüsü, gerçek kullanıcı PDF'si NOT_RUN.
  Ana ürün veya yetki akışları değiştirilmedi.

### P0.79b — sabit PDF native custody adayı

Yeni kullanıcı PDF veya admin endpoint'i açılmadan önce gerçek sabit
sentetik PDF ile ayrı Windows/Linux native kapısı:

- Windows: mevcut `win-custody` Rust adapter (değişmedi), pinli resmi
  CPython 3.14.11 embeddable, pinli pypdf wheel, ayrı salt okunur
  runtime; yaratım anında yetkisiz AppContainer ve tek süreç/256 MiB
  Job, sabit stdin, en fazla 4 MiB sonuç ve 25 saniye deadline. Exact
  runtime ve girdi öncesi/sonrası hash, sentetik dış dosya ve yazma
  reddi, yerel listener negatif/pozitif karşılaştırma, ikinci süreç
  reddi. Windows gerçek OS proof yalnız CI geçtiğinde PASS.
- Linux: ayrı sabit CPython QA child, Landlock ABI >=4, read-only
  stdlib/worker/wheel, seccomp default-deny, 256 MiB/5 s CPU/FD/core
  limitleri. Önce güvenilir modüller, sonra OS cage, sonra yalnız
  sabit sentetik PDF. Dış dosya, yazma, socket, fork/exec reddi;
  sonuç kaynak hash/sayfa ve girdi/runtime değişmezliği. Cloud
  kernel ABI yok (ENOSYS), sabit child exit 21 ve sıfır çıktı ile
  reddetti; yerel native PASS değildir. GitHub Linux native QA ayrı.
  Linux QA launcher güvenilir/hardcoded test kodudur; ürün Rust
  yetki/owner sınırı yerine geçmez.
- QA araçları `tools/pdf_qa/` ürün portable payload'ından hariç.
  PDF henüz ürün paketinde kullanılabilir olarak gösterilmez.
  Kapsamlı gerçek dosya/OS ve kaynak doğrulaması, kullanıcı onaylı
  belge kabulü, kaynaklı arama/indeks ve rol ayrımı sıradadır.

P0.79b ilk native kabul denemesi (CI 52747959468, kaynak
`95ce19cecbeeb5c3a4c0d1a281e108734280ce83`):
- Windows synthetic 10/10 PASS; native gate ilk hata
  `QA_DEST_INVALID`, doğrulanmış CPython ZIP çıkarımından önce.
  Yeni owned temp dizinini kanonik resolve ederek mevcut tam yol
  doğrulamasını koru; arşiv/dest güvenlik kapısını gevşetme.
- Linux synthetic 10/10 PASS; native child exit 0 fakat çıktı kapısı
  `PDF_NATIVE_QA_FRAME` FAIL (stderr boş değil, ilk çalışmada
  arındırılmış kategori alınmadı). Aynı fixed sentetik dosyanın
  ayrı seccomp-only yerel tanı testi CPython 3.12.16 altında ilk
  `ModuleNotFoundError: subprocess` (pypdf.filters lazy import);
  güvenilir filtre/encoding importlarını cage öncesine aldık,
  fork kelimesini Python wrapper değil sabit kernel çağrısıyla
  doğruladık. Son yerel seccomp-only test exit 0, 312 bayt stdout,
  stderr 0; Landlock ENOSYS nedeniyle tam Linux native PASS değildir.
  Yeni exact CI sonucu olmadan root-cause kapanmış veya ürün
  kullanıma hazır sayılmaz. Stderr kapısı aynıdır; ayrı arındırılmış
  hata kategorileri ve Windows child exit/test satırları eklenmiştir.


### P79b.2 native QA follow-up (candidate)

Exact CI 52751924998: fixed synthetic parser tests passed on both OSes.
Native Linux returned valid stdout and exit zero but Python 3.14 emitted
the ctypes implicit packed-layout deprecation. Use explicit MS-compatible
packed layout for the kernel UAPI struct; verify 12-byte size and fd offset.
See https://docs.python.org/3.14/library/ctypes.html.

Windows child exited zero; custody/immutability assertions reached the
stderr gate. CPython v3.14.11 getpath.py lines 417–424 can warn when
realpath is denied by the host-only parent ACL; prior fixed Windows
AppContainer interpreter QA in this same run logged that warning. The
synthetic PDF test now classifies only an exact single pinned-executable
warning and checks the isolated interpreter import roots; unknown
stderr, extra lines, wrong paths or failed custody remain fatal.
See https://github.com/python/cpython/blob/v3.14.11/Modules/getpath.py#L417-L424.
No change to AppContainer/Job, Landlock/seccomp policies, or product access.
The actual warning class must be confirmed by the next exact native run.

The Windows package independently failed at QA_DESKTOP_REASON_MODEL_PULL
with an unclassified TimeoutError; portable engine install/reuse passed.
Split the one-shot local admission and read-only status timeout evidence,
with bounded QA HTTP budgets covering owned-process and inventory checks;
never replay the POST or report a model completion without its real receipt.
Provider failure is not established. Product timeouts and model integrity
gates are unchanged. No new package or PDF product admission yet.

### P0.79c — yerel bilgi tabanı veri kontratı (native kabulden bağımsız aday)

- Native güvenilir sonucu gerçek kaynak bytes ile eşleyen bounded strict
  JSON receipt: source SHA, 1..N sayfa sırası, parser pin, sayfa/metin
  sayısı ve durumları, 32 KiB/sayfa, 512 KiB/toplam, Unicode/duplicate/
  nonfinite/extra field kontrolleri, hiç OCR iddiası yok.
- OEM numarası literal arama; harf büyüklüğü dışında farklı değeri
  birleştirmez; daha uzun numaranın parçasını, satırlar arası hayalî
  eşleşmeyi veya bulanık sonucu OEM kanıtı saymaz. Sonuçta kaynak SHA,
  gerçek sayfa, tam eşleşme ve alıntı. 50 sonuç üst sınır.
- Ayrı SQLite bilgi tabanı adayı: koleksiyon kapsamı ve SHA dedup,
  orijinal PDF BLOB ve parser çıktısı değişmez, açık insan düzeltmesi
  sayfa revision zincirine eklenir; eski hash ile yazma reddi, kaynak
  ve sayfa SHA kontrolü. 32 koleksiyon, 128 belge, 64 MiB kaynak/index,
  4096 sayfa, ayrı 16 MiB düzeltme sınırı. Var olan kişisel workspace
  şeması/yedeği değiştirilmez; yönetim sistem yedeği ayrı tasarlanır.
- 20 yerel unit PASS; gerçek sentetik PDF extraction receipt'inde OEM
  9807289880 sayfa 1, 1610428480 sayfa 2, yanlış kısa parça yok.
  Veri kontratı native kabul, güvenilir çağıran, gerçek yönetim/kişisel
  kapsamı veya API/UI yerine geçmez. Kullanıcı verisi henüz alınmadı.


### P0.79d — separate licensed portable PDF runtime candidate

- Previous exact P79b.2 CI [52755159843](https://github.com/TurkuazSoft/Nova10/actions/runs/52755159843)
  4/4; Windows and Linux actual fixed synthetic native PDF custody PASS, Linux
  Landlock ABI 8, Windows only pinned executable realpath warning, independent
  model and conversion package PASS. Product authority remains false.
- Official CPython 3.14.11 Windows x64 embed ZIP, pypdf 7.4.2 wheel and
  exact Git worker verified; both vendor licenses retained as separate
  files. Candidate for runtime/pdf/ (not app/ or workspace/), deterministic
  41 payload files plus two manifest/inventory files. No existing path
  replaced. No general runtime or arbitrary executable selection.
- Exact locally reproduced Windows payload manifest
  `6dd3734cd81b4af6731fc3f6f97e0c6540c56faa3667468bbe30b93d92eee1d6`
  and inventory
  `76afe2153ab34ff203d0ef8d730baa27578a07a0c080f3df5d03533ae3bb9b5f`.
  8 synthetic manifest/negative tests PASS; actual vendor archive
  candidate QA PASS on Linux builder, Windows execution NOT_RUN for this
  candidate. New exact source CI verifies reproducibility on both OSes.
- Build helper excluded from product payload; no candidate installation
  or generic document execution yet. Next: dedicated Rust native host
  validates embedded expected manifest/inventory and exact worker, stages
  readonly fresh copy, uses fixed command/handles, per-job cancellation,
  byte/time/resource limits and strict source-bound receipt. Then real
  packaged Windows and Linux acceptance and authenticated existing Admin UI.


P79c CI 52758553497 Windows unit gate: five SQLite corruption/foreign-db
test teardowns failed WinError 32. All identified cases used direct
sqlite3.Connection transaction context without explicit close; the
repository itself already closes in finally. Minimal local reproduction
confirmed the connection remains usable after leaving that context.
Fixture transactions now close explicitly after commit/rollback; test
asserts a closed connection and immediate file deletion. No cleanup
error suppression or repository integrity bypass. Windows acceptance
must run again on the exact corrected source.


P79c package QA 52758553497 also failed independently from SQLite:
the Reason model pull POST was admitted, then an unclassified HTTP
TimeoutError arrived after 15s. The specifically classified pull status
requests did not emit their timeout code. The remaining sequence used
the old 4s deadline, while activate validates the pinned model with
multiple serial 3s provider inventory/show checks and owned process
proofs. A bounded QA-only deadline now covers each follow-up operation
and logs only fixed step labels, including confirmed pull integrity,
list, activation, chat admission/status and persisted history. Exact
HTTP status, model digest, actual response and persistence still required.
Do not replay mutation requests, change product timeouts or assume network
failure. Next exact CI must establish actual failure/success point.


### P0.79e — dedicated Rust native PDF host candidate

- P79d exact source 217b0a4: Linux and Windows verify jobs both passed,
  including SQLite file closing, exact 41-file licensed candidate reproducible
  manifest/inventory, and prior native fixed PDF custody. Separate Windows
  portable package result still pending when preparing this candidate.
- New default-off pdf-native-qa feature, no CLI, HTTP or model entrypoint.
  Fixed compile-time manifest/inventory SHA, strict flat names, bounded exact
  file count/bytes, no links/reparse, stage from owned bytes rather than
  reopening install paths. Real vendor candidate Rust pin verification and
  2 targeted unit tests passed locally; pinned Rust 1.85.1 Windows x64
  cross-check compiled including test, not native execution. Exact pinned
  Rustfmt and Clippy (Linux + Windows x64 cross-target) passed. Actual vendor
  runtime Rust pin test verified all 41 payloads locally.
- Windows host stages selected bytes in fresh host/SYSTEM ACL directory and
  exposes only fixed readonly pinned runtime; creation-time one-process
  256 MiB Job, random zero-cap AppContainer, verifies suspended image,
  network capability denial and Job readback; explicit inherited standard
  handles; 25s processing deadline, 4 MiB result/4 KiB stderr, cancel before
  launch and during wait, kill/join and cleanup, source/runtime byte checks.
  No document data in logs; only exact previously verified CPython path warning.
- Actual native fixed Windows QA invokes the same candidate host and verifies
  strict catalog receipt, exact OEM page 1/2, blank/no OCR, invalid/malformed,
  pre-cancel, no mutation of source/runtime. Native run pending; mid-parse
  cancellation and real packaged entrypoint remain NOT_RUN. No user PDF,
  product authority, generic Python dispatch or Linux native host claim.
- Next: actual candidate Windows QA, feature-gated native composition for
  authenticated operator, portable package and user-selected source; separate
  Linux native host/runtime, admin data scope, real WebUI.

Management data-only addition: list collection counts, list documents within
an exact collection (name/source SHA/page/text/revision counts, no PDF bytes),
preview immutable extracted page and current human revision (exact source
and lineage verified). Unknown parser metadata, source changes, cross-
collection lookup and correction of a corrupted source are rejected.
24 focused PDF/SQLite tests pass locally. These methods are trusted repository
interfaces only, not a route or a grant; existing AdminPanel will be used
after native permission integration. No user data or live collection changes.


### P0.79f — paired PDF management and packaged native bridge QA candidate

- P79e exact source edbbb46 Foundation CI 52764970215 4/4 PASS, actual
  native Windows host fixed synthetic catalog/blank/malformed/invalid
  and pre-cancel proof; actual user PDFs and mid-parse cancel still NOT_RUN.
- Keep SQLite as local durable source of record. The repository layer is
  separate from UI and model logic; an eventual MariaDB adapter/migration
  for high-concurrency centralized usage is a separate decision/test.
  Qdrant Edge is optional semantic retrieval later, not a required
  dependency; exact OEM stays literal and source-grounded. No new
  external service, server or model installation in this phase.
- Explicit marker [pdf-app-qa] enables new default-off Windows CLI feature
  and separately licensed runtime/pdf in exact QA package, alongside
  established coding-wasi notice/locked dependency gate (dependency graph
  unchanged). Fixed binary packet/source SHA checked before native stage,
  READY/G handshake and C/EOF cancellation; only own executable's pinned
  runtime; no path/command/model authority. Actual package QA includes
  real fixed native source/blank/malformed/deny, exact Python transport,
  paired HTTP ingest, page/source and correction, reopen, CSRF/logout.
- Scoped candidate `knowledge.manage` only when genuine local desktop
  portable native runtime verifies, not inherited from web admin or native
  OWNER. Existing management panel tab contains collection, explicit local
  PDF selection + SHA and confirmation, asynchronous job, cancel, literal
  OEM lookup, page provenance and explicit correction with original
  immutable. Administrator knowledge DB is separate from personal workspace
  backup; no automatic RAG, training, sharing or cloud. Unknown/absent
  runtime leaves feature unavailable; no overwrite/reset of existing DB.
- Before reading a large PDF body: exact route/size/content type/Host/Origin/
  CSRF/current paired session, reject unauthenticated headers without body.
  Bind to exact selected bytes, one job; final write rechecks internal
  session identity under session lock, then job lock and DB transaction.
  Cancellation/logout/expiry prevents late commit; raw input and result
  frames not stored in poll/chat. Data remains fully local.
- Local Linux transport/parser unit tests and real HTTP fixture, pinned
  Windows Rust bridge typecheck in isolated module harness (full local
  Windows CLI check blocked on absent rc.exe, actual CI resource build
  remains mandatory), actual native packaged bridge/HTTP proof pending.
  React typecheck/contract/53 unit checks; Chromium fixture browser test
  exercises genuine collection/upload/OEM/page correction+mobile layout
  with fixed synthetic bridge, not live native product acceptance.
- Mid-parse cancellation of real native worker, production/physical Windows
  and Linux product reading and knowledge-specific backup/restore still
  pending. No main merge or release.

### P0.79g — separate logical document recovery candidate

- Keep knowledge storage separate from personal chat/project backups. One
  explicitly selected document's original source bytes, exact parser pages,
  immutable original digests and complete human correction chains are in a
  bounded canonical SHA-256 JSON envelope. No database file, SQL, host path,
  credential, permissions, chat records or model state.
- Digest validation proves integrity, not authenticity. Never accept backup
  page text as native extraction evidence: recovery requires a fresh
  authorized native extraction of the same exact source bytes, matching all
  original page texts/states. Imported revisions are human corrections,
  not verified manufacturer data; explicit selection and confirmation are
  required in the future management flow. Restore only to an existing chosen
  collection, never overwrite duplicates. All data and revision quota gates
  hold in one transaction; failure rolls back the entire document.
- Six synthetic recovery regression cases plus existing parser and SQLite
  suites pass locally (30 tests): full round trip/reopen and exact literal
  provenance, corrupted/forged/resealed envelope, unauthorized collection,
  duplicate refusal, revision capacity and midtransaction rollback.
- Trusted repository/data contract only: not exposed to HTTP or model tools.
  No backup upload/restore routes, whole-collection export or native
  restoration acceptance yet. Next add explicit paired management admission,
  bounded transfer and fresh isolated native extraction; verify actual
  portable Windows end-to-end. Existing user files and data are unchanged.

P79f exact f374742189171731d1242f244b26e47835cedb9d:
Foundation run 52767896107 passed 4/4. Exact Windows portable artifact
18247529339 outer SHA256
45be44668f39aee05d0dff8bdd325a040884d0dbc543fe6d947c9bd40ec41ebc,
inner SHA256
2e32e25acab0905ab85ccf8e652e5a9b2073789f330951e311459bd1b04c079a,
2104 payload files, exact source/tree, CRC and integrity PASS. Real
packaged native bridge, paired HTTP ingest, source/page, correction,
scope, CSRF/unconfirmed/logout denial and reopen PASS. Existing real
public Bilge analogue completion/translation and both language 30/30
token template tests passed. Real user PDF, physical user Windows,
native midparse cancellation and official gated model remain NOT_RUN.
QA-only; no release or distribution authority.

### P0.79h — paired document recovery management candidate

P79g exact ad8c5ccb13a81215a39623866d9544ee34e7da6d, Foundation CI
52770576812 4/4 passed. Outer artifact 18249228693 SHA256
805aa1c038d5e2892bcf4f2bbd2f3bcac1d3c7d4057219cce762ec16b851980c,
inner SHA256 704949ebfed11108cb9c7ea4a2edaf4bd5a517cbd3df02bf02ca1af59ee3974f,
2105 payload files; CRC, source/tree and exact QA receipt verified. Prior
native PDF paired HTTP and public Bilge analogue completion/translation
checks passed. No release, official gated model or real user PDF.

- Existing paired management panel now exposes document-only export and
  restore for explicitly selected existing collection. Export is a bounded
  direct octet-stream, no-store, fixed browser download name, displays
  SHA-256. Restore accepts a bounded 64 MiB raw envelope (no outer base64
  expansion), requires fixed headers, explicit confirmation, target ID,
  exact file SHA, and same session/origin/CSRF admission before body read.
  One knowledge transfer at a time; brief bounded handoff allows sequential
  response close. No automatic restore, alternate endpoint, credential,
  model or whole-collection export.
- Existing KnowledgeOwner worker re-extracts same source with native host,
  verifies original receipt before final session lock/commit; restore never
  overwrites a matching source SHA. Logout/cancel denies a late commit
  even when worker returns bytes after revocation. Human revisions are
  labeled as user corrections, not manufacturer-verified facts. Backup
  contains original PDF and corrections, so keep private.
- 103 focused Python tests passed including HTTP and owner revoke; UI
  typecheck/build/contract and 53 unit checks passed. Real Chromium fixture
  browser download, selected-file SHA, target selection, no write before
  confirmation, restoration and source/revision equivalence passed twice,
  including mobile layout. Native packaged Windows QA now requires a
  separate fresh actual extraction for the restored document and exact
  export/restore, duplicate and confirmation denial; native run pending.
  No physical-user Windows or actual user data test. No release.


### P0.79i — explicit local read-only chat lookup

P79h exact efe2c4722045c0ca976885c1a52917c2f3a9bfd0 Foundation 52775883562
4/4 PASS; verified Windows portable artifact 18251697502 outer SHA256
036bba585d04b894d8e91ca8c60748669b369637a7f80f6ac3d626923ac35cb1,
inner SHA256 3b872bb90c5df95ea4a076fec8f5442e6e19b4e1004f41d638e163131aa26575,
2105 payload files, CRC, exact source/tree and integrity PASS. Actual
native paired HTTP backup restore proof PASS, original/native source,
corrections, scope, duplicate refusal; prior native PDF/Bilge analogue
checks preserved. QA-only, not user hardware acceptance or release.

- Existing local paired management grants exactly one chosen collection
  for a separate read-only chat lookup, session-bound and default denied.
  A new epoch invalidates old selection on change; revoke, logout or new
  pairing clears the grant. No persistent ACL or remote user sharing.
  The advertised lookup capability means the panel is available, not that
  a collection is authorized. Search independently checks current
  authenticated session, CSRF, exact grant/collection/epoch. Scope remains
  separate from general chat and the management controls.
- Chat panel searches exact literal OEM only, bounded 20 hits, source PDF
  SHA, original/current page digests, page and revision, distinguishes
  human corrections from manufacturer data. No exact match is reported
  honestly; no fuzzy substitution. Search does not send or persist chats,
  mutate drafts, call a model or send data to a provider. This is a
  deliberately separate local read-only retrieval path. Explicit bounded
  per-message context attachment and semantic retrieval remain future.
- Focused Python tests for permission/CSRF/default-deny, grant change,
  revoke, new pairing and exact source/correction pass; WebUI build and
  contract plus 53 existing unit checks passed. Actual packaged native
  PDF HTTP QA now requires scoped chat lookup proof in the receipt.
- Real Chromium fixture also exercised the management grant, transition
  via existing "Sohbete dön" action, literal OEM result with source page
  and human revision, unchanged draft and no conversation creation, then
  management revoke and denied chat lookup. Earlier fixture locator errors
  addressed by using the actual visible settings back button (not hidden
  sidebar). Actual Windows native lookup receipt still pending.
- Final local pass: 105 focused Python tests, 53 WebUI unit checks,
  contract/build and the full Chromium fixture twice. Mandatory package
  receipt now explicitly requires both native backup restore and scoped
  chat lookup fields in addition to previous native PDF proof.

### P0.79j — explicit one-message local model source context

P79i exact 1abd1286ca3f01c05180ef3608c7a44053ea9343 Foundation
52782900711 4/4 PASS; verified Windows portable artifact 18256015920,
outer SHA256 d3fe15065561a500ee1cd0af130d703f9647a4cb6e6ac0d8a3a340422a90b2aa,
inner SHA256 229b3b23c931ea18b9690bcb8582ce49279e4b21181d085f447a42a312371599,
2105 payload files, exact source/tree, CRC and PASS integrity. Actual native
backup restore and scoped chat lookup proof PASS. Actual public Bilge analog
completion/translation PASS. No product release, user PC, or official gated
Bilge acceptance.

- Existing chat composer lets the user explicitly select **one** exact
  granted OEM match for the next local-model message, with visible source
  name/page and privacy notice, remove action, no automatic retrieval.
  The browser sends metadata only: current collection/epoch, literal query,
  source/page/offset/original+current hash/revision and confirmation. It
  never sends excerpt text. At the authenticated send admission the owner
  re-runs the exact scoped query and validates unchanged matching reference.
  No cloud/provider fallback, Work, fixture, clock sentinel, arbitrary URL,
  or concurrent project file/note attachments for this turn.
- Existing local Ollama path accepts small server-selected JSON quoted
  excerpt (<=224 characters, <=896 UTF-8 bytes), labels untrusted data and
  human corrections, no tools or authority. Only current turn gets the
  source snapshot; no new DB table/migration or raw source attachment
  stored. User question is preserved exactly. Answer and deterministic
  server citation (PDF SHA, page, revision, original/current SHA) are
  persisted through the existing transaction with explicit consent.
  Answer may naturally contain information from the cited document and
  is part of ordinary chat/history/backup; source snapshot itself is not
  automatically reattached on later messages. Citation does not certify
  compatibility or manufacturer correctness.
- Session/collection/epoch checked before local inference and inside
  the final serialized commit; logout or revoke during inference prevents
  late answer persistence, no model replay. User-side explicit status
  on revocation. Result remains bounded; reject if citation plus answer
  exceeds existing maximum rather than silently truncate.
- Local focused tests: 59 Python local chat/knowledge/clock, 10
  contract/inventory, real loopback synthetic Ollama requests prove
  exact selected bytes only, stale/forged metadata denial, no next-turn
  excerpt injection, correct provenance and revoked in-flight result
  not saved. WebUI build/contract and 53 unit checks PASS; actual
  Chromium fixture exercised model selection, source selection without
  request, explicit chat send, captured loopback request, returned answer,
  previous restore/revoke/mobile flow PASS (synthetic model and PDF).
- Actual Windows package adds mandatory existing native desktop/model
  acceptance scenario: native PDF ingestion with fixed synthetic OEM
  codeword, explicit grant and source selection, real Qwen3 local answer
  containing codeword unseen in question, server citation, original
  question/persistence, stale hash and revoked grant denial. This real
  combined model/runtime test is pending; no unverified claim. No new
  dependencies, DB migration, automatic RAG or release.

### P0.79j.1 — exact native fixture preflight correction

- P79j exact ed06a27ea3be98705c15c20bb44ff7254dfa6cd8, Foundation CI
  52787648240 3/4. Linux/Windows verify and dependency review PASS; native
  package job failed during native-windows-model-acquisition immediately
  after previous actual model file attachment PASS. Failure-only artifact
  18256297304 verified outer SHA256
  4f41b469736c4b67c6659225ee649d4c4a2b75fe24077efc61cb7526c789cc73
  and exact source/tree, integrity PASS, failure receipt only (no package).
  Prior actual native PDF, restore, scoped lookup and local model checks
  passed. Combined model proof NOT_RUN, no claim of successful candidate.
- Exact reproduction: new desktop fixture called the existing strict
  pdf_fixture with lowercase text and a period; it rejects that input
  as PDF_QA_FIXTURE_TEXT before ingestion. The generic package wrapper
  classified this RuntimeError as QA_LOCAL_MODEL_RUNTIME_ERROR. This is
  a QA input error, not evidence of a PDF/model implementation failure.
- Fix only the QA fixture: use fixed allowed uppercase text without
  punctuation, uncompressed deterministic 615-byte PDF, SHA256
  33643e390a3bb99243fb8b8bb2e6ba5d5f82d36a500b53bade800849bf9347f0.
  Preflight exact bytes and digest before expensive package work and
  desktop launch, without loosening grammar or actual test requirements.
  Official pinned pypdf 7.4.2 wheel (hash/license verified) parsed the
  corrected exact fixture locally, one page and complete text including
  the codeword, exact source digest. Actual Windows native and real model
  combined acceptance still required.
- Fixed phase-specific sanitized diagnostics and bounded request deadlines
  distinguish fixture, composition, create, ingest, PDF status, grant,
  lookup, stale rejection, chat admission/status, history, revoke and
  revoked rejection. No mutation retries or changed product rules.
  Regression reproduces old failure, asserts corrected source byte hash,
  checks all fixed phase labels and one request per call. 32 focused
  harness/knowledge/PDF tests pass. Add package harness suite to the
  early OS matrix. Existing genuine native response and exact server
  citation, freshness and scope mandatory; no production or release.

### P0.79j.2 — source correction and native QA continuity

- P79j.1 exact 49e56091329bd9da4809de2b4d5d6b787037a3e9,
  Foundation run 52792000646 3/4. Windows job 163407391381
  passed fixed fixture preflight and composition, then failed before
  CREATE/INGEST with unclassified TypeError. Failure-only artifact
  18259030614 outer SHA256
  3d285a73eed710a97b3f2de5a9fd057ef055e1a29d142a5bde2a8a9b37413164
  verified exact source/tree/CRC/status FAIL/integrity PASS. Prior real
  native PDF/restore/scoped lookup PASS. The same local variable
  represented exact PDF bytes, then Skills/model catalog JSON. Separate
  fixed PDF bytes and validate exact fixture hash before ingest payload;
  regression rejects the dict and changed bytes, verifies actual base64.
  Do not change the actual native model/codeword/citation requirements.
- Real paired HTTP with held synthetic local inference reproduced a
  stale answer committed after same-page human correction. Check only
  the selected document/page revision, original and current hashes
  under existing session/owner ordering before inference and serialized
  commit; no collection rescan, no lock held throughout inference.
  Changed source yields KNOWLEDGE_CONTEXT_CHANGED with reselect message,
  no late question/answer saved, no silent context swap or retry. A new
  confirmed selection uses revision 1 and correct citation; editing
  another page does not invalidate it. Original source and completed
  historical conversations preserved. Existing revoke behavior unchanged.
  Actual Windows combined acceptance remains mandatory.

## P0.80 — Yönetim Merkezi: belge okuma ve OCR

31 Aralık 2026 kullanıcı isteği; Open WebUI'nin güncel
[belge motorları](https://docs.openwebui.com/features/knowledge/document-extraction/)
ve [yönetim belge ayarları](https://docs.openwebui.com/features/knowledge/document-settings/)
referans. Tek kanonik yönetim ekranı, mevcut gerçek kapsam/yetki korunur.
Open WebUI'nin tüm motorlarını birden kurma; mimariyi sağlayıcıdan bağımsız
tut, yalnız doğrulanmış motorları seçilebilir göster.

| Ayar / motor | Nova10 durum / karar |
| --- | --- |
| Yerel PDF metin katmanı (pypdf) | Mevcut gerçek ayrı portable motor; varsayılan; yeniden yazma yok |
| Görüntü / taranmış PDF OCR | P0.80 aday: önce yerel Tesseract TR+EN, opsiyonel portable runtime/ocr; gerçek Windows izolasyon/paket testi bekliyor |
| RapidOCR (ONNX) | Alternatif; Türkçe destekli model, bağımlılık ve Windows ABI/lisans ölçülmeden kurulmaz |
| Docling | Karmaşık tablo, sayfa düzeni ve Office; ayrı opsiyonel motor, önce yerel QA ve lisans |
| Tika | Çok çeşitli dosya türleri için alternatif; Java/servis ek yükü nedeniyle varsayılan değil |
| Mistral OCR, Document Intelligence, harici servis | Varsayılan kapalı; kullanıcı açık veri aktarımını onaylamadan belge gönderilmez |
| Embedding/RAG, parça boyutu, arama, yeniden indeksleme | OCR'dan ayrı sonraki aşama; SQLite kaynak kayıtları ve exact OEM korunur, Qdrant/MariaDB zorunlu değil |

Kullanıcıya görünen ayar hedefi Yönetim Merkezi > Belgeler: okuma motoru
(Otomatik / Metin katmanı / OCR yalnız gerektiğinde; OCR tam sayfa
isteğe bağlı), OCR dili Türkçe/İngilizce, gerçek runtime sürüm/durum,
sayfa ve boyut sınırları, işlem/iptal, önizleme, kaynak sayfa ve okuma
yöntemi. Yalnız desteklenen seçenekler etkin. OCR sonucu kaynak bilgisi
değildir: orijinal PDF ve metin katmanı değiştirilmez, OCR çıktısı ayrı
yöntem/model/sürüm/dil/sayfa/digest etiketiyle doğrulanabilir aday olarak
saklanır. İki farklı OCR çıktısı aynı insan düzeltmesi değildir. Belirsiz
OCR ve özellikle 0/O, 1/I, 5/S OEM kodları insan doğrulaması olmadan
kesin üretici uyumu olarak gösterilmez. Mevcut metin ve düzeltmeler
otomatik ezilmez, yeni extraction revision ve açık yeniden okuma/geri dönüş
tasarlanır. Katalog araması ve sonraki embedding farklı işlemler.

### P0.80a — ilk gerçek yerel motor fizibilitesi

- [Tesseract kaynak/lisans ve dil verisi](https://tesseract-ocr.github.io/tessdoc/Data-Files.html),
  [RapidOCR model envanteri](https://rapidai.github.io/RapidOCRDocs/main/en/model_list/),
  [Docling kurulumu](https://docling-project.github.io/docling/getting_started/installation/).
  Tesseract 5.5.0 Linux developer ortamında, resmi tessdata_fast 4.1.0
  commit 65727574dfcd264acbb0c3e07860e4e9e9b22185 kaynaklı English/Turkish
  dil dosyalarının SHA-256 değerleri sırasıyla
  7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2 ve
  7393381111e1152420fc4092cb44eef4237580d21b92bf30d7d221aad192c6b7.
  Gerçek OCR, sabit sentetik PNG ve yalnız raster içeren PDF'den
  aynı OEM 9807289880, Türkçe "Ön kapı sağ çıtası" ve İngilizce
  "FRONT RIGHT DOOR TRIM" ifadelerini doğru okudu. PDF text layer
  boş olduğu bağımsız kontrol edildi. tools/verify_ocr_candidate.py
  yalnız sentetik developer testi, ağ erişimi yok; product/native
  Windows/izolasyon veya dağıtım kanıtı değil; test registry ayrı.
- Sonraki: Windows x64 pinned kaynak/derleme ve lisans envanteri
  (yeni sürümler için resmi Windows installer olmadığından rastgele
  executable yok); güvenli PDF sayfa rasterizer ve OCR motoru manifesti,
  bağımsız native host mevcut oturum/byte proof ile tek iş, ağ/host
  filesystem/child-process denial, piksel/sayfa/süre/bellek sınırları ve
  iptal. QA yalnız sabit sentetik fixture. Mevcut PDF runtime'a genel
  komut, PATH'de executable arama ya da model-controlled OCR eklenmez.
  Ürün yönetim ekranı, depolama/backup/restore ve provenance migration
  yalnız bu kapılar geçtikten sonra; gerçek Windows PNG ve mixed PDF
  kabulü, kaynak/revizyon/correction lineage, cancel/revoke ve scope.
  OCR düğmesi henüz etkin değil. Ana dal/release yok.

### P0.80a.1 — exact native candidate prerequisite correction

P0.80a exact 0d45df0a21371722970fed6ba20d9af825fd5cbf,
tree 7dfe18f65d968e092d3d2d037f273a7cb0dd6b60, Foundation CI
52845395355 3/4: Windows package build
QA_PDF_HOST_NOTICE_PREREQUISITE before native PDF/model test.
Failure-only artifact 18279697206 outer SHA256
7ff4391d84403169a86d57f6663a3ecfb98d2128d191ba8a280d8844db8037f3
verified exact source/tree/CRC/status FAIL; no package/integrity PASS.
The candidate commit selected [pdf-app-qa] without the existing
[coding-portable-package-qa] prerequisite which retrieves the approved
guest/notice archive; the prior exact accepted package also included
[hf-gguf-qa] and [hf-portable-converter-qa]. This is a candidate
configuration failure, not evidence about the new product behavior.
Preserve all four markers for the full candidate and validate marker
dependencies/required supplied inputs at preflight before native launch;
keep the original build and hash/license checks. Cheap regression tests
the exact failure and valid full combination. No bypass or unchanged
rerun. Real Windows combined model proof still NOT_RUN.

## P0.81 — PostgreSQL geçişi (31 Aralık kullanıcı kararı)

Burak PostgreSQL'i seçti; MySQL planı iptal. İlgili gerçek kaynak
envanteri, şema/yetki ve güvenli geçiş kapıları:
[PostgreSQL migration](postgresql-migration.md).
Mevcut SQLite depoları migration/rollback için korunur.

### P0.80a.2 — native QA fixture isolation

P0.80a.1 exact a59b70c11a6c7b40b6b8f8aa57ba288def92bc45,
tree 92dda39b2b81b0d87135db63ab1a060b52a0d224, CI 52848900993
3/4; failed Windows artifact 18281442678 outer SHA256
b3aa7e1676fa6b9f741df9d7a60970c26561ef09e144436e9ddf736d2fbcf39d
verified exact source/tree/CRC/status FAIL/integrity PASS. Actual native
PDF/restore/scoped lookup PASS. Real Windows selected PDF -> local
Qwen3 codeword/citation verification passed before HISTORY and REVOKE /
REVOKED_DENY markers; prior file/profile/note tests also passed. Overall
native package FAILED afterward in reopened file assertion
QA_DESKTOP_FILE_PERSISTENCE. Earlier workspace text fixture was held
by local `payload`, inadvertently overwritten by the new PDF ingestion
dict. This is an exact harness identity collision, not evidence of
lost persisted data. Keep all original reopened-file and knowledge
acceptance checks. Factored selected PDF scenario into a separate
function with explicit arguments and return receipt; original
workspace file bytes have distinct name and one assignment. Regression
checks isolation and exact mocked API calls/bytes/stale and revoked
denial, not actual Windows/model proof. Full native QA still required.

### P0.80a.2 verified Windows acceptance

Exact 24a55b6df5ebd7de9ea62dd402ecd5480a497a1d tree
947b597c389e410dfe42ad6ec2efc8353c81e2f3, Foundation 52850967054
4/4 PASS; actual artifact 18282581897 outer SHA256
50bd9d0489a4a8dc30e375923acaa990f030265fd1259966b84a52a9f659d6bf,
inner fb47ad15daa1a812d373e61d7035ad7911abdc3afdd5ee507a15ee6e7b4bda3d,
2106 files; verified exact source/tree/CRC/status/integrity.
Actual native PDF selected local Qwen3 context six fields PASS, exact
persisted question/citation, stale/revoke denied, previous native
restore/scoped lookup and public Bilge analogue completion/translation
PASS. No OCR product, official gated Bilge or physical PC acceptance.

### P0.80b — fixed Windows OCR engine candidate

- [Pinned QA inputs](../tools/ocr-qa/README.md) and native candidate job
  in the existing Foundation CI. Static Tesseract no curl/archive,
  checked upstream vcpkg exact commit and source port SHA512, version
  5.5.6; separate pinned licensed PDFium 5.16.1 / Pillow 13.0.0 Windows
  QA renderer. Fixed synthetic PNG and raster-only PDF, exact fixture
  and eng/tur model SHA, rendered page has no text layer; bounded image,
  output, time. Verify fixed Turkish/English and exact OEM token.
- Local real Tesseract 5.5.0/PDFium 5.13.0/Pillow 13.0.0 recognized
  both exact sources; Windows 5.5.6 pinned build and renderer NOT_RUN
  until its actual CI result. Candidate job retains receipt and notice
  inventory, no binary distribution. Existing full Windows product test
  gates preserved. No native OCR sandbox, file routes, UI enablement,
  or user-material processing claim. After build proof, verify complete
  license closure and native single-purpose host isolation/admission
  before product portable integration.

### P0.80c — fixed PNG native OCR custody candidate

The 1 January exact Windows reference run
[53038076150](https://github.com/TurkuazSoft/Nova10/actions/runs/53038076150)
passed all six jobs on `4e47f02375e6805291358f9562cc50122f70fe25`.
The OCR receipt is still native isolation NOT_RUN: actual PNG and
raster-only PDF were processed by the fixed Tesseract 5.5.6 engine, but
not in a native custody boundary.

The next candidate retains the existing Windows job, engine, language,
fixture and renderer pins. It adds an explicit, ignored Rust test only:
the verified static engine and two pinned language files are copied to a
fresh host-owned stage, the source is supplied through inherited stdin,
the stage is read/execute only for a unique AppContainer, and the
suspended executable identity is checked before execution. The enforced
Job has one active process, 256 MiB process memory and kill-on-close.
The second process must fail while the first is suspended. No network
capabilities are granted. The fixed arguments, 25-second deadline,
bounded accepted output and stderr, exact Turkish/English/OEM text,
unchanged engine/language/input hashes and cleanup are mandatory. This
is not a product command or a generic arbitrary document launcher.

Windows native PNG receipt is pending exact CI; the Python harness
cannot infer PASS from a zero exit without the exact test/result marker.
Fixed Linux native stdin OCR verifies the same pinned image and languages.
Separate bounded PDFium raster custody, explicit cancel/revoke, actual
outside-file/network denial probes, extraction revision/provenance,
backup/restore and UI admission remain open. The regular PDF parser and
existing text-only backup contract are unchanged. No product authority
or distribution/release granted.

### P0.80d — fixed PDF raster to independent native OCR

Reference [53041765299](https://github.com/TurkuazSoft/Nova10/actions/runs/53041765299)
on `2fde640d6070fea5286fe5509ce6cd692f89244f` passed all six jobs.
The actual OCR receipt reports `native_png_custody=PASS`,
`native_isolation=FIXED_PNG_PASS`, `native_pdf_raster_custody=NOT_RUN`.
The isolated PNG stage is now the verified baseline.

The follow-up candidate retains that test and adds the fixed one-page
PDFium byte renderer, exact portable CPython and Windows wheel pins,
recursive runtime integrity, a separate renderer AppContainer/Job
and a second independent OCR AppContainer/Job. Source hash, selected
page, maximum preallocation dimensions/pixels, exact RGB PNG bounds,
derived image hash and fixed Turkish/English/OEM output are recorded.
No arbitrary source paths or product route. Existing PostgreSQL,
text-only PDF, knowledge and portable application paths unchanged.

Developer verification: actual PDFium 5.16.1 Linux fixture and Tesseract
5.5.0 pinned language text, strict negative transport cases, pinned
Windows CPython and PDFium archive extraction and DLL hash, and
Windows-MSVC cross-target Rust typecheck. Windows native chain
execution is still NOT_RUN until the exact CI receipt is downloaded
and verified. Cancellation, revocation, source provenance, portable
product integration and UI remain open.

### Web research — natural session expiry

The existing paired workspace prevented expired-session disclosure but
could still continue an already admitted provider request until its
independent eight-second deadline. A slow TLS connection could complete
after the session expired, sending the key and query before the final
session check. The existing authenticated lock now supplies a conservative
server-only monotonic deadline to asynchronous research admission; no
request parameter can extend it. The shorter provider/session deadline
wins, an outstanding request is cancelled and a late connection cannot
send. Clock failure during admission cancels the admitted job. Final
session/epoch checks remain mandatory; an already transmitted query
cannot be recalled. No permission or admin role is added.

Regression: actual paired HTTP with shortened real session expiry,
synthetic blocked TLS connect (no key/query sent) and actual delayed
loopback HTTP (socket abort, no late result), reissue resets
configuration, clock rollback cancels, and existing provider paths
remain unchanged. Live Ollama provider authentication, native owner
SearXNG admission and external daemon search remain NOT_RUN.

### Yönetim Merkezi modal devamlılığı (1 Ocak 2027)

Ayrı yeni panel veya API yok: mevcut AdminPanel, native HTML modal
içinde açılır. Ana sohbet bileşeni, taslak ve yerel durum unmount olmaz;
Escape veya kapat ile geldiği ekrana döner. Kullanıcı Ayarları'ndaki
model bağlantısı yönetim modalına açılıp geri dönebilir; model etkinleştirme
yine kişisel ayarlarda. Masaüstü geniş modal, mobil tam ekran; mevcut tema
tokenları, ayrı scroll ve native klavye focus sınırı. Sunucu/rol
kapıları aynen kalır. Paired masaüstü web-admin değildir. Gerçek Chromium
fixture testi manuel ve masaüstü otomatik handoff ile PASS; gerçek
Windows kullanıcı makinesi ve son Studio/kaynak paneli kabulü bekliyor.

### Portable OCR motoru — ayri dogrulanabilir aday

Sabit Windows Tesseract motoru ve TR/EN modelleri onceki native
kontrollerden sonra ayri QA ZIP olarak paketlenir; on sabit statik
bagimlilik copyright dosyasi, resmi tessdata Apache lisansi, paket
durumu, kaynak commit/tree ve her dosyanin hash'i dahildir. Arsiv
tekrar acilarak butunluk ve gercek native sabit PNG kabulü yeniden
kontrol edilir. Bu paket otomatik kurulum, kullanici OCR izni veya
dagitim onayi degildir. Renderer runtime, native genel byte host,
gercek owner ve admin belge ayarlari sonraki asamalardir.

### Separate portable PDF raster runtime candidate

The fixed native renderer's tested CPython 3.14.11 embeddable archive
and pypdfium2 5.16.1 Windows x64 wheel are acquired using the existing
exact published size/SHA gates (no global installation). Their expanded
runtime, isolated `python314._pth` and unchanged fixed raster guest
contain 128 files, including 38 upstream license paths and one empty
Python module. The canonical full name/size/SHA inventory is pinned to
`844bc5d7b2eb7839dc646fd609544368a5655309bfa494233772adc189c35d1a`.
The official PDFium DLL hash remains unchanged.

The developer-only `ocr-raster-runtime-qa.zip` is independent of the
static Tesseract archive. It contains the full runtime and source/tree
manifest, rejects unknown or modified bytes even with a recomputed
outer SHA, enforces safe archive paths and extracts only into a new
directory. The exact native fixed PDF -> isolated raster -> isolated
OCR and result-gate cancellation now use the reopened runtime, rather
than treating the original download staging tree as a distributable
runtime. The OCR evidence artifact includes this additional inner ZIP;
the existing test and security gates are unchanged. Native Windows
acceptance requires the exact candidate receipt, not the inventory
test alone. This remains QA-only, without installed-runtime authority,
arbitrary document access, owner authorization, production licensing
closure or release. A product host and user-selected document
admission must follow; do not expose an enabled OCR control yet.

Developer proof: downloaded both published archives, verified their
exact size and SHA, packed and independently reopened all 128
files without byte differences in an isolated Linux workspace.
Windows execution of the reopened archive is not yet verified.

### Verified native PNG byte host candidate

The next OCR slice replaces the fixed-fixture-only admission limitation at
the native boundary, without adding a second product entry point. A
feature-gated Rust host owns the independently pinned engine and exact
TR/EN language bytes; it never reopens installation paths during a job.
The source digest must match the trusted admission record. Only bounded
normalized noninterlaced 8-bit grayscale/RGB PNG with valid chunk CRCs,
1–4096 pixel sides, 4 million pixels, 8 MiB and restricted chunks is
admitted. No compressed metadata, new path, network, user-selected
command, JPEG, or arbitrary PDF renderer admission is included.

The existing AppContainer/Job custody pattern stages a private immutable
copy with a single active process, 256 MiB memory, fixed stdin/stdout,
25-second execution deadline and bounded UTF-8 result. Cancellation is
checked before staging, around process launch, while waiting and before
return; a result is unverified OCR text, not a verified OEM correction.
Native custody failure never grants a fallback to another executable.
The existing fixed active-process and raster result-gate tests remain.

New CI acceptance executes the reusable host on the independently reopened
engine archive, both the original synthetic PNG and a second valid PNG
with identical pixels but a different exact IDAT layout/digest. Both
must recognize the fixed TR/EN/OEM text, and mismatched source or
pre-cancel must be refused. The new receipt is separate from fixed QA.
No product installation, native owner authorization, document route,
UI toggle, real user material or release admission is enabled. Next:
trusted owner-bound selected-document admission and result provenance;
a PDF renderer must be admitted separately. Physical Windows user
acceptance is not inferred from CI.

Developer checks before native Windows CI: Rust 1.85.1 exact official
component hashes, 67 runtime library tests PASS, Windows MSVC target
typecheck and Linux/Windows-target Clippy PASS; 51 focused Python
harness/archive/registry/package tests PASS. Both distinct PNGs processed
by real Linux Tesseract 5.5.0 with the same pinned eng/tur models,
20060/20072 bytes, both exact recognition, equal result SHA256
`94f5fc5b21f72e74482bef3b879dce7953022635552f2b736292e410adbd470f`.
This is not native Windows host execution. The prior fixed evidence
stays mandatory; the actual host receipt is pending.

### Owner-bound selected PNG OCR preview (local candidate)

The existing KnowledgeOwner and PostgreSQL workspace controller now
accept a bounded selected PNG preview only when a trusted composition
supplies an independently pinned OCR bridge and the durable native
owner's current enrolled session is valid. Normal pairing, SQLite,
ordinary PostgreSQL setup, and the current product startup still do not
grant OCR. Before reading a large body the current owner, origin and
CSRF are checked; the same owner check gates the start, ongoing
admission and publication. The route accepts only explicit confirmation,
canonical base64, SHA-256 matching the selected bytes, and the narrow
normalized PNG contract (dimensions, pixels, chunk structure and CRC).
It offers no path, URL, executable, model, database write or new admin
authority. The existing shared knowledge worker slot/cancel/status
routes are reused; explicit cancel also discards a completed preview.
An observed native scope failure removes the preview even if the same
observation is later restored. Logout, expiry, re-pair and late worker
results cannot reveal old text.

The receipt must match independently configured engine hash, source
digest and dimensions, exact schema and bounded safe UTF-8; it labels
the result as unverified, not persisted, confidence unknown, local TR/EN
Tesseract preview. It carries the source, engine and text hashes and
page 1, never overwrites original PDF text, inserts catalog corrections,
or silently indexes a user's document. No visible control or package
installation is enabled until the approved Windows native bridge is
composed and verified through this route. PDF raster and JPEG
normalization plus explicit result persistence and revision provenance
remain subsequent gates.

Tests: 84 focused Python tests PASS including real loopback HTTP on
the existing PG controller, prebody rejection, valid exact provenance,
wrong receipt, native observation loss and recovery, cancel, expiry and
logout. Actual rootless signed Debian PG 17.12 (Psycopg 3.3.11, exact
wheel and libpq hashes) exercised both enrolled owners, the new route
with fixed synthetic worker, no changed A/B backups, all previous
14 knowledge checks and 30+3+3 routes. Additional developer-only
isolated real Linux Tesseract 5.5.0 and exact public fixed PNG/model
pins exercised the same real PostgreSQL HTTP route three times;
both successful previews returned the exact TR/EN/OEM text and an
intentionally altered receipt was denied. The common text hash is
`94f5fc5b21f72e74482bef3b879dce7953022635552f2b736292e410adbd470f`.
No native Windows OCR product proof, physical user PC test, real
customer data, DB migration or release approval. Hosted PG candidate
requires the additional `knowledge_ocr_preview_http_synthetic=PASS`
receipt field; previous gates remain unchanged.

### Canonical Windows selected PNG OCR owner transport (candidate)

The existing `nova10.exe` can now compile the default-off
`ocr-native-app-qa` feature, with fixed local status and one-source STDIO
transport. Runtime bytes are restricted to `runtime/ocr/`, using the
independently verified Foundation 53159244501 / artifact 18409772107
engine and manifest pins. Neither HTTP input, an environment variable, nor
a runtime's self-declared metadata may choose the trusted executable
digest. The verified bytes go through the existing private AppContainer
and one-process Job. Exact source READY/G and cancellation reuse the
existing bounded PDF transport loop, preserving that bridge's default
behavior. The receipt binds SHA, engine, dimensions and raw UTF-8 text;
it remains an ephemeral unverified preview, not verified OEM information.

An explicit trusted PostgreSQL host composition may supply an exact
`InstalledOcrCandidate` only with its admitted local workspace and
verified PDF candidate. Ordinary pairing, normal startup, UI and
automatic engine installation remain disabled. The PG Windows candidate
CI reads the previously accepted exact artifact (read-only token only in
acquisition step), verifies the outer SHA, inner archive and full
inventory, stages a fresh disposable package, verifies status and
rejects a tampered manifest. The actual CLI must also refuse a changed PNG
and a C control byte before G without publishing text. The actual existing enrolled PG HTTP
route must invoke the native OCR engine three times on synthetic
selected PNG bytes; two accepted results, one altered-receipt rejection,
plus separate deliberately synthetic revoke/cancel races. Existing
A/B backup and owner tests stay mandatory. No alternate application
launcher, native permissions broadening or real user data.

The pinned artifact is a time-limited QA input (not a production package);
before expiry a replacement requires independent accepted native evidence
and a reviewed pin update. No download or replacement on normal app
startup. Physical user PC, full product UI, JPEG/PDF raster admission,
result persistence and production distribution remain NOT_RUN.

### Selected PNG owner preview in the existing management screen (candidate)

**GOAL:** one explicitly selected PNG in Yönetim Merkezi → Bilgi Tabanı,
not a separate admin panel or alternative application entry. The existing
canonical PostgreSQL local workspace may offer a separate OCR opt-in
only if the owner already accepted the PDF capability and the installed
native OCR candidate reports the exact pinned runtime status. It
rechecks the same native account and the host independently verifies
the runtime again. No automatic download, installation or enablement,
no ordinary user/admin privilege elevation, and no automatic model
context or PDF revision. Normal packages without the native OCR feature
and runtime cannot advertise the capability.

The UI uses the same existing job endpoint for PDF ingest/restore and
OCR preview, preserves PDF handling, and only renders the PNG section
when the server advertises `knowledge.ocr.preview`. It checks header,
size, pixels, source SHA at selection/admission, validates the completed
receipt and text digest, marks the text unverified, confidence unknown
and not saved, and polls under the same owner scope while the preview
is displayed. Explicit cancel/discard and observed scope loss remove
the text. PNG must be normalized 8-bit RGB/gray, noninterlaced; JPEG,
PDF raster page selection, confidence evaluation, result confirmation
and persistence are not yet enabled.

**Evidence:** locked WebUI build and 61 Node contract tests (three new
job/receipt/header cases); 65 focused Python tests including explicit
owner opt-in and existing PDF/knowledge regressions. The actual
developer-only PostgreSQL/Chromium/real fixed Linux Tesseract fixture
is registered and opt-in via `NOVA10_OCR_BROWSER_QA` and
`NOVA10_OCR_BROWSER_TESSDATA` on the existing owner-bound PostgreSQL
QA. It requires the signed local chromium binary, two hash-pinned
traineddata files and the exact local Tesseract binary hash. Browser
start in the current cloud sandbox was blocked before the first page
(AF_UNIX socket returns EPERM even in the separate permitted capability probe;
isolated PostgreSQL AF_INET works).
The independent rootless PostgreSQL 17.12 regression passed (eight
groups, 15 knowledge controls, 30+3+3 HTTP routes); the fixed Linux OCR
engine separately produced the exact Turkish/English/OEM text. Neither
is a browser acceptance. Do not report browser PASS or bypass sandbox constraints. Native
Windows owner bridge and browser execution remain separate gates; no
product distribution or physical PC acceptance claimed. Test only;
system/user data separation and existing package/CI gates preserved.


### Native Windows owner browser gate (next candidate)

The existing Windows PostgreSQL fixture now obtains the exact locked React
build and uses the runner's Authenticode-validated Google Chrome executable
with observed version and SHA-256 bound before and after the run. The
Playwright 1.62.0, greenlet 3.3.0, pyee 13.0.0 and typing_extensions 4.16.0
Windows/CPython 3.14 wheel bytes and digests are fixed in
`tools/postgresql_ocr_browser_inputs.py`. They are extracted into the
disposable existing PG QA stage only; they are never part of the application
package. No global setup, user profile, external page or real document is
used. The browser uses a fresh profile, normal Chromium sandbox and denies non-fixture page requests.

The actual signed-runner browser is required to execute the existing React
owner flow (native Windows enrolled fixture, exact accepted canonical OCR
bridge), with two real OCR runs and a separate cancellation race, source and
engine proof, Turkish/English/OEM text, discard and owner revoke, mobile view,
B isolation and original A/B backup preservation. The native PG receipt must
include `knowledge_ocr_browser_windows_native=PASS` and exact browser
version/hash, distinct from the earlier native HTTP proof. If browser launch,
scope, UI, OCR or receipt fails, the gate fails rather than being skipped.
Known browser assertion phases are sanitized; no raw response content or
user data in CI logs. Hosted Windows browser execution remains NOT_RUN until
that exact candidate's six CI jobs and three artifacts are accepted. Real
physical user-PC and production installation/enablement remain separate.

### Selected scanned PDF page and provenance (independent native candidate)

The existing PNG path, fixed Windows raster chain and document text reader
remain unchanged. A separate, bounded transport contract accepts exactly one
explicitly selected page of an already admitted PDF (source digest, 1-based
page, byte length, PDF bytes). No filename, URL, password, arbitrary renderer,
or secondary panel. The isolated raster candidate rejects encrypted PDFs,
including empty-password encryption, text-bearing pages, pages outside the
range, documents over 100 pages, and unsupported dimensions. It selects the
highest integral 100–200 DPI fitting the existing 2M-pixel / 4096-side RGB
limit, does not initialize forms and does not draw annotations. Ordinary A4
pages reduce DPI to stay within that bound; image bytes remain limited to 8
MiB. Before releasing them, the guest emits one fixed-size frame binding the
PDF hash, page, count, DPI, dimensions, PNG length and PNG hash. Only the
native host may release the exact image after rechecking the owner; no image
bytes before G. Cancel/deny cannot release the image.

The host-side contract independently validates the bounded frame and PNG
shape/CRC/digest. It binds the subsequent OCR receipt to the derived PNG,
original PDF hash, selected page, render DPI and independently admitted
renderer/engine hashes. Result stays unverified, confidence unknown and not
persisted. Neither original text nor an existing human correction is
overwritten. This is an input/provenance candidate, **not** a new HTTP route,
user-file admission, package installation, automatic OCR or persistence.

**Actual Linux qualification:** official pinned PDFium 5.16.1 manylinux
x86-64 wheel SHA-256
`d0267f03985910f8e43e7b59047a8e89a26c64d842c7f30e3328f560edcb2f98`;
pypdf 7.4.2 fixture builder exact SHA
`50c057d2928b337757944aff50d9da4f72666381f9f94f3684f490f1380bd3f7`.
The independently pinned three-page synthetic PDF was rendered at page 2,
200 DPI, 2000×850 RGB under the existing Linux kernel network/exec-denial
probes and 256 MiB address-space/15s CPU/25s host deadline. Actual positive
release, no image before G, cancellation without image, a separate local
Tesseract 5.5.0 tur+eng recognition of the exact fixture, and original SHA
unchanged passed. The initial OCR assertion incorrectly expected English as
the label rather than the fixture's literal `İngilizce`; the actual
recognized text hash matched the previous accepted fixed text and the
revised assertion requires that exact hash and lines. No inference about
user data. This Linux fixed proof is not full user-file filesystem custody.

Next: independent exact approved Windows portable PDFium stage + selected
page guest, native AppContainer/Job custody, active cancellation/revocation
and exact result receipt. Only then compose the existing enrolled PG owner
route and Yönetim Merkezi selected-PDF preview; verify that the prior text
reader and owner/session/backup isolation remain unchanged. No normal
startup or product authority is granted by the Linux proof. Original-source
and human-revision provenance plus explicit persistence remain separate.

### Selected-page native Windows custody gate (candidate)

The existing accepted 128-file Windows raster archive is reopened into a
fresh private stage, leaving the fixed guest/archive unmodified. Only the
exact selected-page guest is added (129 files, sorted TSV SHA-256
`d585e9883c47935a106fd1c7e8e8a64d2a9cd94a959fb27f377329778552fedd`).
The fixed three-page synthetic PDF fixture is 18,579 bytes, exact SHA
`e2520f9420388b8edd30ea550c334d76a05a029467cfd21621e244e6689b6fc8`.
The source/guest bytes and all underlying runtime bytes are independently
verified before any process starts. The original archive SHA must remain
unchanged. No global Python, external paths from a request or network
capability. Fresh read-only AppContainer and one-process 256 MiB
kill-on-close Job for each fixed render. Exact executable identity,
bounded stdin writer, fixed 91-byte READY frame, deadline and output caps;
the host waits for a live complete header with no image, then terminates
the first process with exit 79 before release. The second fresh process
must emit the same header and release exactly the digest-matched RGB
image after G. Text page and out-of-range page both fail without image bytes.
The successful PNG alone enters the existing independently verified native
OCR byte host and fresh stage, using accepted engine/language bytes, and
must return the three exact synthetic TR/EN/OEM lines. The receipt records
the original source/page, derived PNG SHA, renderer, engine and raw text
SHA; remains unverified, not persisted and not granted product authority.
The existing OCR Windows job and five artifact-member gate remain; its
receipt now adds a separate selected-page native field. A strict metadata
validator rejects missing/crossed provenance, false pass labels and
unexpected text hashes. No actual owner revocation or product route yet.

Developer evidence: accepted Windows archive input reopened and staged
with exact 129-file pin on Linux, fixed fixture reproduced via the exact
pypdf 7.4.2 wheel; Windows-target Rust check and Clippy (after fixing the
format-collect lint with bounded direct hex encoding) passed. Actual
native Windows execution remains NOT_RUN until the exact candidate CI.

### Stored scan page, owner-bound preview service

The existing SQLite/PostgreSQL knowledge operation now selects one stored
PDF scan page and the caller's explicit expected text hash and revision,
inside its existing read-only transaction. No full-document backup export,
new table, file path or user-supplied renderer. Source bytes are verified
against their SHA, the original text layer must be empty, and the source
page count and immutable correction lineage are verified. A previously
corrected scan may be previewed, never overwritten. PostgreSQL uses the
same owner-bound FORCE RLS store, not the ordinary paired workspace.

The existing KnowledgeOwner shared job now has a distinct
`ocr_pdf_preview` operation for a trusted renderer plus trusted OCR
bridge, with explicit confirmation, same session capability, bounded
source/request, independently verified header and PNG, selected page and
page count, pinned renderer and engine, original-page digest and revision.
Rendering and recognition run outside the repository and session locks.
Recheck the selected immutable snapshot before native processing and
publication; correction, cancellation, stale owner or logout suppresses
the result, including stale completed results on next poll. The result
is an unverified ephemeral preview, not an automatic OEM correction,
new index entry or upload. No new HTTP route, capability advertisement,
runtime acquisition or browser button in this service slice; these require
the exact selected-page native gate and actual product owner/browser tests.

The fixed owner-service fixture intentionally returns even after
cancellation to exercise the publication guard. Initial synthetic test
used the previous grayscale PNG; the independent RGB gate correctly
rejected it. The corrected fixture uses a normalized one-pixel RGB PNG
with an exact digest, without changing either renderer or OCR gate.
The existing real PostgreSQL fixture also checks selected-page parity,
text/changed revision denial, other-owner and stale binding refusal.

Developer acceptance: 72 focused Python/registry/package tests pass.
Real rootless PostgreSQL 17.12 (Debian signed package metadata and pinned
libpq/Psycopg 3.3.11) exercised the new read and the actual existing
owner service with fixed synthetic transport in the same enrolled session,
including the exact unchanged document backup and completed-preview discard.
Eight original PG groups pass, including the additional
`selected_pdf_owner_repository_scope=PASS` receipt field. Linux receipt
SHA-256 `75ddb3b10bbf268104ea636c94923fad130d00434268c80b5b0bf7ba4234b53b`.
This is real PostgreSQL but synthetic raster/OCR, not native product or
physical Windows acceptance. Native selected raster and actual owner
transport/HTTP/browser remain separate required gates.

### Reusable selected-page native host

The selected renderer now has a reusable Rust byte contract, separate
from the fixed native fixture driver. The exact nested 129-file inventory
is computed from retained bounded bytes (64 MiB total, 32 MiB per file).
Reject redirect/reparse paths, reserved or ambiguous names, case-folded
duplicates, empty/excess directories and unexpected payloads. Exact
PDFium DLL, guest and full inventory SHA remain compiled pins. The host
never launches from an installed pathname, accepts no request path or
command, and uses a fresh host/SYSTEM-only stage. Guest access is only
read/execute over its staged runtime; the document is transferred through
a bounded inherited pipe, not exposed as a file. Native custody is zero
network-capability AppContainer and one-process 256 MiB kill-on-close
Job, with 25-second deadline and bounded stderr/READY/image output.
The exact selected PDF digest and page bind the 91-byte header, page
count, geometry, DPI, projected length and derived normalized RGB PNG
digest; no image publication without the explicit release byte and final
cancellation check. The fixed native CI retains its independent old
post-render cancellation gate and now requires the reusable host's
actual exact-render match, pre-cancel, text-page and range-refusal
checks and explicit receipt field. No HTTP or user authority is granted.

Developer acceptance: the new reusable verifier opened the already
accepted exact 128-file Windows raster package plus the pinned selected
guest on Linux (129 exact files). Rust contract, Windows-target Clippy
and strict receipt checks pass locally. Native Windows execution remains
NOT_RUN until its exact CI, and owner/browser admission still needs the
fixed native CLI transport and installed candidate selection.

The internal canonical executable now also supports the fixed
selected-raster status/stdio candidate under the existing OCR native
feature, with a separated READY/G/cancel handshake and independently
verified binary frame in the Python transport. No request path or
executable is accepted. The existing explicit OCR QA package preparation
stages the exact previously accepted raster input independently in
`runtime/ocr-raster/`, adds the exact selected guest, checks all 129
payload bytes before writing and refuses a previous target. The original
archive and existing Tesseract runtime are unchanged. The PG CI additionally
requires `selected_pdf_native_cli_transport=PASS` from actual Windows:
native status/tamper restore, pre-gate cancellation, selected native
renderer followed by separate native OCR with exact fixture text,
text-page/out-of-range refusal. The existing PG owner-scope gate remains.
There is no default download, route, or actual owner/browser enablement.
The next step is the same local owner management/KnowledgeAdmin
composition with explicit renderer admission, not a second admin panel.

### Selected PDF OCR in the existing owner management center

The existing local PostgreSQL workspace can explicitly select the exact
installed raster runtime after the PDF/PNG OCR consent, with a separate
foreground owner confirmation and matching Windows observation. Host
composition verifies exact installed types/status and a common package
root; ordinary paired users, SQLite and a PNG-only owner do not gain
`knowledge.ocr.pdf_preview`. No download or default startup is enabled.

`POST /api/knowledge/ocr/pdf-preview` uses the existing bounded JSON and
same-origin/CSRF dispatcher; only collection, source SHA, selected page,
current text digest/revision and explicit confirmation are accepted. No
path, uploaded bytes, query, process, generic capability or write to the
document is introduced. The existing job, cancellation and revocation
scope is reused. The same KnowledgeAdmin shows a selected-page control
only when the original page has no extractable text. Result metadata is
validated and displayed only for the collection, document, page and
revision currently shown; source, raster, renderer, OCR engine and text
digests remain visible. No automatic copy into a correction, model,
search index or backup.

Focused Python contract and real PostgreSQL enrolled-owner dispatcher
tests cover no grant to PNG-only/invalid CSRF/body/revision/text-page,
actual scoped job and unchanged backup, cancel in either pipeline
stage, prior tests for revocation/correction. The Windows browser gate
also ingests the *exact fixed public PDF* through the real UI using the
pinned pypdf 7.4.2 fixture receipt, then runs actual native raster and
native OCR and checks text, provenance, discard, unchanged backup and
different owner. This is not a new native PDF extraction claim.
The strict PostgreSQL receipt requires `selected_pdf_owner_dispatch`
and on Windows `selected_pdf_owner_browser_native`. Local WebUI build
and contract tests pass; actual Windows browser gate and the user's
physical PC are NOT_RUN until verified. The separate runtime preparation
and product portable packaging/admission remain explicitly gated.

### P0.80 — Belge tamamlanma durumunun arayuz regresyonu

Aday 2753910, Linux/Windows genel contract testlerinde yeni raster
parametresini icermeyen eski mock beklentisinden FAIL oldu. Ayrica
Windows PG tarayici testi siniflandirilamamis hata verdi. Gercek
`KnowledgeOwner` tamamlanan ingest/restore sonucunun arayuzde
reddedildigi Node ile yeniden uretildi: belge kaydedilse de polling
durur ve belge listesi yenilenmez. Gercek tamamlanma semasi, kaynak,
sayfa sayisi, state ve dedup/revizyon alanlari dogrulanir; OCR veya
ek alanlar reddedilir, gorunume yalniz gorev durumu yansitilir.
Ayri raster onayli/uyumsuz kok negatif testleri eklendi. PG tarayici
hata kodlari kapali izin listesine eklendi; ham hata metni yazilmaz.
Bu duzeltme Windows tarayici kabulunu atlamaz; gercek hata fazinin
kesin kaniti/yeni CI sonucu bekleniyor.


### P0.80 — Tek portable adayda PDF + OCR

GOAL: mevcut tek `nova10.exe` ve mevcut owner Belgeler akisi icin dogrulanmis
Windows PDF, PNG OCR ve secili PDF sayfasi OCR runtime'larini ayni test
paketinde birlestirmek. `[ocr-packaged-app-qa]` ancak `[pdf-app-qa]` ve
`[ocr-candidate-qa]` ile, onceki kabul edilmis SHA-pinli artifact'in acik
build girdisi olmasiyla etkin. Ayni paket 15 OCR + manifest ve 129 raster
dosyasini dogrular, normal Python/PDF/WASI korunur; paket kokunde yeni
launcher veya global kurulum yok. Paket dagitim manifesti iki engine
envanterini kapsar. Kopya paket uzerinde ayni EXE ile gercek native PNG
ve secili raster preflight (tamper, iptal, TR/EN/OEM, text/range ret);
ayri owner onaylari ve varsayilan kapali davranis aynen korunur.
Windows derleme/paket smoke CI sonucu bekleniyor. Kullaniciya ait
mevcut kurulumlara otomatik indirme, overwrite veya production gecisi yok.
Owner etkileşimli fiziksel PC kabulü ayrica gerekli.

### P0.80 — Birlesik pakette PostgreSQL belge akisi kabul kapisi

Mevcut Windows portable paket testinde, sabit uc sayfali sentetik PDF
(`e2520f94…`) paket disindaki izole QA dizininden acikca verilir.
Ayni paket EXE'sinin gercek PDF, PNG OCR ve raster status kapilari ile
mevcut session-only owner onaylari kullanilir (test kimligi sentetik).
Gercek PostgreSQL ve mevcut HTTP route ile PDF ingest, metin katmani
ve sayfa 2 secimi, native raster/OCR, TR/EN/OEM metni, kaynak ve motor
provenance, hatali alan ve CSRF ret, gecici sonucu kaldirma, degismemis
belge yedegi ve orijinal, restart ve diger owner erisim reddi dogrulanir.
OCR metni dogrulanmis urun verisine, aramaya veya DB'ye yazilmaz.
Bu kabul kapisi birlesik portable aday icindir; fiziksel kullanici
kimligi, production release veya gercek veri migration kabul edilmez.
Windows exact aday CI sonucu bekleniyor.

Linux gelistirici denemesi (ayri kanit): imza-kontrol edilmis PostgreSQL
17.12, hash-pinli pypdf 7.4.2, PDFium 5.16.1 ve Tesseract 5.5.0
ile ayni mevcut HTTP ve RLS akisi sabit kaynakta basarili. Native
Windows status yerine yalniz bu izole Linux fixture'da test adapterleri
kullanildi; bu nedenle sonuc Windows paket kabulunun yerine gecmez.


### Web Search — mevcut servis icin oturum izni

GOAL: mevcut PostgreSQL owner workspace ve WebResearch akisinda sahibinin
zaten calistirdigi ayri yerel SearXNG hizmetini secilebilir yapmak. Yalniz
model akisinin acik oldugu kanonik foreground oturumunda iki onay; port
sabit IPv4 loopback, ayni Windows oturumunun birincil process token'i ve
elde tutulan query-limited/SYNCHRONIZE handle ile sinirli. Hizmetin kendi
dis arama motorlarina sorgu aktarabilecegi onayda belirtilir. Her sorgu
ayrica acikca secilir; gizli baglam, key, belge, hafiza veya otomatik probe
yok. Exact ters TCP tuple/PID kontrolu veri gondermeden once; yeni
baglanti veya redirect yok; oturum/lease kaybi sonucu iptal eder.
Yalniz mevcut process sorgulanir; memory read, process termination,
firewall/AppContainer exception, admin grant ve servis kurulumu yok.
Windows native fixture'da gerçek sockets/process handles ve replacement
negatifleri ayri; fiziksel owner ve gercek dis arama NOT_RUN. Mevcut
Windows native SearXNG isolation qualification ayri BLOCKED kalir;
bu aday mevcut sahibinin yonettigi hizmeti acikca kabul eder.

Windows socket iptal regresyonu: runner 53236528433 verify Windows
455 testte iki gercek loopback hata (erken per-read timeout yanlis
PROVIDER_UNAVAILABLE ve shutdown ile bekleyen recv 2 s icinde sonlanmadi).
Native iki TCP/process custody testi PASS. Local search ayni dogrulanmis
socket uzerinde stdlib HTTPResponse framing ve 100 ms revocable read
kullanir; her recv oncesi/sonrasi owner, cancel ve monotonic deadline.
Erken timeout yeniden kontrol; shutdown uyandirmasa bile bounded polling
sonlanir. Redirect/reconnect/authority kapsaminda degisiklik yok.

Yerel arama saglayicisi, artik sorgu olusturulmadan once status ve
configure/admit kapilarinda tekrar salt okunur denetlenir. Kaybolan
listener/owner lease'i kalici olarak bu oturumdan kaldirilir; ayni portun
geri gelmesi yetkiyi geri getirmez. TCP tablo ikinci okuma hatasi yalniz
opsiyonel Web Search'i kapatir, normal workspace'i engellemez.
Windows CI'daki mevcut gercek PostgreSQL enrolled HTTP fixture'i ayrica
gercek native socket/primary-token/process handle custodian'ini kullanir.
Bu test sadece raw Windows process token'ini baglar (service session 0
dahil); sentetik PostgreSQL owner enrollment ayri kalir. Bu nedenle
fiziksel owner onayi, gercek SearXNG/harici sorgu veya tam browser
kabulunun yerine gecmez. Native artifact ek kaniti
`research_native_peer_http_fixture`; Linux kontrat kontrolu bu alan
icin PASS uretmez.

Windows PG receipt gate (8c1c885, CI 53242248925) stopped at strict
`PG_QA_PREFERENCES_RECEIPT`: the newly performed native peer HTTP check
was returned by the child but not included in the outer exact allowlist.
Require `research_native_peer_http_fixture=PASS` explicitly; missing,
NOT_RUN or unknown fields still fail. No product logic, test step or
native permission is changed by this receipt correction.

### Web Search — kaynak secimi ve oturum yenileme

Yerel aramaya izinli sunucuda secim revizyonu yalniz ephemeral gorunum
metadatasidir; kimlik/erisim anahtari degildir, dis saglayiciya gitmez.
Ayni saglayici yeniden secilse dahi revizyon degisir. Eski sonuc
gosterilmez; kaynagi taslaga eklemeden once ayni oturumun status sonucu
tekrar okunur. Kaynak veya taslak degismisse otomatik ekleme yapilmaz.
Yeni sorgu, sayfa okuma, model cagrisi veya veri yazimi yoktur. Eski
yalniz Ollama HTTP cevabi aynen kalir.
Mevcut pinned Windows PostgreSQL browser fixture'i ile local-only
React/HTTP, gercek TCP/process custody (sentetik enrollment ve saglayici),
ayni provider revizyonu, kaynak secimi, geri cekme ve iki owner yedegi
birlikte dogrulanir. Linux developer browser fixture'i istege baglidir;
fiziksel hesap/harici arama veya sayfa crawler kabulunun yerine gecmez.

### Seçili kamuya açık HTTPS sayfa önizlemesi

Yerel sağlayıcıyı bilen oturumda son aramanın geçici rastgele sonuç makbuzu
ve sıra numarasıyla, yalnız kullanıcının ayrıca **Bu sayfayı webden oku**
tıklamasından sonra tek GET yapılır. URL girişi, otomatik sorgu, çerez,
anahtar, sohbet geçmişi, referer, proxy ve yeniden yönlendirme yok. İlk
kapsam sorgu/fragment içermeyen ASCII HTTPS bağlantıları, port 443 ve
public IPv4; DNS A cevaplarının tamamı public olmalı, seçilen sayısal
peer sabitlenir, TLS sertifikası özgün hostname ile doğrulanır. 128 KiB
body, 160 KiB wire, 2 KiB UTF-8 metin; yalnız HTML/plain, script/style
çalıştırılmaz, compressed/download/binary reddedilir. Ham yanıt SHA-256
ve kaynak URL gösterilir; bu bir doğruluk onayı değildir. Önizleme ve
makbuz sadece bellek, ortak revocable worker/owner scope; yeni arama,
reconfigure, revoke ve logout eski makbuzu iptal eder. Taslağa ekleme
ayrı ve kullanıcı gönderimi olmadan model çağrısı yok. Eski yalnız
Ollama sözleşmesi değişmez. Native dış web/TLS ve fiziksel PC kabulü
ayrı; test fixture'ı gerçek kullanıcı verisi veya dış provider kullanmaz.

Windows Foundation 53251045220: native verify'da mevcut session-expiry
testi arama reddinden hemen sonra status 200 gozledi (beklenen 403).
Isin erken reddi, gec credential gonderimi veya sonuc ifsasi demek
degildir; ancak Windows Event.wait timeout'u monotonic deadline ile
ayni olamayabilir. Varsayilan ortak monotonic saat icin kesin session
expiry korunur; injected saatlerde conservative projection kalir.
Erken False sonucu ayni mutlak deadline ile tekrar kontrol edilir,
deadline/revoke uzatilmaz. Erken False + success ve erken False +
exact expiry regresyonlari, native deadline esitligi ve mevcut HTTP
late-connect testi zorunludur. Onceki CI 5/6, uc artifact dogrulandi;
overall kabul yok. Duzeltilmis Windows CI yeniden gerekli.


### Yerel Office metin önizleme adayı

Mevcut native PostgreSQL owner Bilgi Tabanı görünümünde açık seçim ve
tıklamayla en fazla 4 MiB makrosuz DOCX/XLSX okunur. SHA-256 ile seçilmiş
baytlar doğrulanır; ZIP üye sayısı, açılmış boyut, XML ve çıktı bütçesi
sınırlıdır. Dosya diske açılmaz, saklanmaz, modele aktarılmaz; dış kaynak,
makro, formül çalıştırma ve ağ erişimi yoktur. DOCX ana metin paragrafları
(tablo hücreleri dahil) ve XLSX görünür sayfalardaki hücre adresleri,
ham değerler veya paylaşılan metinler sunulur. Formüller hesaplanmaz;
önizlemede sabit uyarı yer alır. Biçimlendirme, sayfa yerleşimi, gizli
sayfalar ve gömülü nesneler gösterilmez; bütçe aşılırsa işlem reddedilir.
Bu geçici önizleme, kalıcı Office indeksleme, üretici OEM doğrulaması veya
RAG kabulü değildir. Native owner kaybında yeni dosya yüklemesi pre-body
reddedilir; fiziksel kullanıcı ve exact Windows paket kabulü ayrıca gerekir.
