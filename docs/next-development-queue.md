<!--
Dosya Yolu: REPO_ROOT/docs/next-development-queue.md
Amac: Onaylanmis tum eksik urun paketlerini tek kuyrukta izlemek
Modul - Markdown | BURAK DEV STANDARD
-->
# Nova10 — Birleşik geliştirme kuyruğu

31 Aralık 2026 eski hedefler ve gerçek kaynak kontrolü. 12 çalışma grubu,
mevcut `feat/nova9-revision` taslak PR #4. Bu liste dağıtım veya release
onayı değildir. İlgili kabul kapsamı gerçekten tamamlanmadan "bitti" denmez;
mevcut işlevler ve veriler korunur.

| Öncelik | İş grubu | Gerçek durum / bitirme kapısı |
|---|---|---|
| 1 | PostgreSQL ve veri sahipliği | Native PostgreSQL 17.12, 27 repo metodu, 30 mevcut HTTP method/route ve 3 yedek HTTP rotası ile izole roundtrip doğrulandı (CI 53027614684). Ek 3 async chat rotası, iki owner, replay/cancel/revoke/stop/restart gerçek Linux PG 17.12 + sentetik Ollama fixture PASS; Windows exact CI 53038076150 ve indirilen üç artifact doğrulandı: async 3 rota + 30 synchronous + 3 backup; gerçek model/ürün entegrasyonu açık. Ayrı PostgreSQL knowledge adapter gerçek Linux PG17.12 ile SQLite belge/metadata/OEM/revizyon/yedek paritesi ve 2 owner doğrulamasına eklendi; Windows native kabulü 14 knowledge kontrolü ile exact CI 53076490158 PASS. Portable PostgreSQL Windows x64 motorunun gerçek vendor arşivinden uygulama içi hazırlığı/reuse/tamper reddi Linux host üzerinde 1473 dosya ile doğrulandı; Windows native exact CI 53079857395 PASS, 1473 dosya. Ayrı boş PGDATA initdb, sabit loopback SCRAM config ve gerçek aynı PostgreSQL cluster restart/kimlik/veri korunumu Linux ve Windows exact CI 53082392061 PASS; üç artifact doğrulandı. Windows DPAPI bootstrap credential, cluster/role bağlama, mevcut marker ile atomik commit ve reopen aday; native DPAPI exact Windows 53091379703 6/6 ve üç artifact PASS. Native Windows sabit pg_ctl Job/process/listener sahipliği, gerçek graceful/restart/occupied-port/abnormal cleanup adayı; Windows native Job custody/restart/busy-port/abnormal exact 53094609432 6/6 ve üç artifact PASS. Windows native owner/SYSTEM protected root, handle tabanlı iki ACE kontrolü ve runtime+PGDATA exclusive lease adayı; native Windows kabulü bekliyor. Sabit ürün kimlik DDL ve ayrı 5 login rolü, boş schema ve gerçek PostgreSQL 17.12 Linux fixture PASS; Windows exact 53101517362 6/6 ve üç artifact PASS. Paylaşılan workspace/knowledge sabit DDL, ayrı rol grant, yeni owner ve guard atomik enrollment, iki sentetik owner gerçek ayrı adapter ve aynı ID izolasyonu Linux native PASS. Beş ayrı login rolü için cluster UUID ve gerçek system identifier bağlı DPAPI katalog, role/schema ile atomik commit ve restart adayı; Windows kabulü açık. Ürün başlangıcı/native app authority ve rol credential custody, son şema/rol, system/identity/memory adaptörleri, knowledge service ürün başlangıcı ve native kullanıcı kimliği (gerçek Linux PG HTTP + sentetik PDF worker iki owner ve durable revoke/cancel/restore PASS), gerçek hesap izolasyonu, güvenli migration ve rollback henüz açık. SQLite bağımsız test ve geri dönüş adaptörü kalır. Kişisel veri dışa/içe aktarımı yalnız o kullanıcının sohbet, proje, dosya, not, prompt, hafıza ve belge/revizyonlarını kapsamalı; sistem ayarları ve credentials ayrı. |
| 2 | Belge okuma ve bilgi tabanı | Gerçek PDF text ve exact OEM/source/page doğrulandı; OCR TR/EN fixed Windows candidate, native PNG AppContainer/Job ve ayrı native PDFium raster → OCR zinciri exact CI 53048548783 (6/6), üç artifact ve manifest doğrulandı. Active incomplete-input native PNG cancel adayı hazır; gerçek Windows kabulü, mid-recognition/raster cancel, session/owner revoke, provenance ve ürün UI açık. Mevcut Yönetim Merkezi Belgeler, read/scan seçimi, OCR kaynak/revizyonu ve hata/limit/cancel; DOCX/XLSX/table extraction ayrı qualification; opt-in indeks/RAG ve kaynaklı cevap. |
| 3 | Web Search | Mevcut Ollama web search explicit ephemeral key ve kaynak metadatası; live provider NOT_RUN. Paired HTTP/UI sentetik loopback SearXNG gerçek Linux Chromium smoke ve exact CI 53052482403 (6/6), üç artifact PASS. Gerçek upstream offline SQLite daemon/paired HTTP Linux QA PASS; başlangıç ClearURL egress denemesi kernel filtresiyle engellendi. Native owner ve Windows ürün yetkisi ayrı. Provider seçenekleri, owned local SearXNG veya açık yetkili API, bounded safe page reader ve gerekirse headless Chromium. SSRF/private network, redirects, source provenance, revoke/timeout; Xvfb yalnız uygun Linux ihtiyacı. |
| 4 | Hafıza ve bağlam | Kalıcı yerel CRUD/search/edit/forget ve proje izolasyonu mevcut. Gerçek Nemotron karar akışında açık seçilen hatırlanan kayıt + kaynak, diğer proje/revoke/forget reddi, dürüst cutoff/timeout; storage rewrite yok. Sabit kimlik ve kullanıcı/proje prompt ayrımı, ayrı kullanıcı/makine UTC bağlamı korunur. |
| 5 | Multimodal | Yerel görsel girdi, STT/TTS, yetenekli model ve portable bağımlılık kabulü açık. Kamera/mikrofon yetkisi explicit; desteklenmeyen model yanlış gösterilmez. |
| 6 | AURA ve çalışma alanı | Mevcut Work draft, read-only skill ve sabit Python WASI testleri var. Gerçek native worker admission, dar read-only pilot, cancellation/reconciliation; izinli workspace kod/test akışı, no ambient shell/OS grant. |
| 7 | Yönetim/UI | Mevcut user/admin ayrımı korunarak Studio geniş ekranda varsayılan; Odak düğmesi ile kapatılabilen model/proje ve yalnız açık sohbetin son 12 tarihsel kaynak etiketi (seçim/erişim izni değil), dar ekran explicit native Studio modal, mevcut Work tabları ve revizyon taslağı korunur. Gerçek Chromium model, Work, bilgi tabanı ve iki handoff fixture doğrulandı; mevcut Yönetim Merkezi native geniş modal/fullscreen mobil, aynı sohbet taslağı/DOM ve kişisel ekran dönüşü, klavye focus, Escape ve iki Chromium handoff fixture PASS; Windows kabul açık. Açık macOS, koyu Windows 11 ve Turkuaz palet, gerçek permission, klavye/kontrast/screen tests. |
| 8 | Veri Seti Merkezi | Yerel doğrulanmış JSONL/Parquet, kaynak/lisans/versiyon, düzeltme, train/test ayrımı; isteğe bağlı private HF sync ayrı onay. Kişisel iş verisi otomatik upload/training yapılmaz. |
| 9 | Scheduler ve telemetri | Mevcut scheduler ile kişisel görevler ve admin-only health checks ayrı owner/kind; UTC/timezone/restart/dedup/cancel. Yerel bounded sanitised CPU/RAM/disk/error/latency ölçümleri; isteğe bağlı açık onaylı merkezi endpoint. |
| 10 | Gözcü | Admin-only read-only sağlık ve model önerisi; sonra izole yeni sürüm build/test/benchmark; eski sürüm korunur, veri snapshot/geri dönüş, yalnız sahip onaylı cutover. |
| 11 | WhatsApp Business ve model sağlayıcıları | Önce seçili yerel belgeler, OCR, düzenlenebilir araç/parça listesi ve owner-approved müşteri yanıt taslakları; official API eligibility ayrı. Bilge gated weights ve diğer provider'lar gerçek local/remote capability doğrulaması; anahtar/maliyet/ileti ayrı onay. |
| 12 | Son Windows portable kabul | Tek EXE/tray/logo, yerel runtime ve bağımsız workspace, gerçek local model/DB/OCR ve tüm görünür menüler, veri migration/restart/rollback, exact SHA ve paket. Kullanıcı fiziksel PC kabulü ve release/main ayrı. |

## Uygulama sırası ve tamamlanma kuralı

- Her yarım saatlik tur ilk açık ve bağımlılığı karşılanan anlamlı iş
  paketinden devam eder. Bir branch/tek yazıcı; CI sürerken bağımsız
  araştırma veya test hazırlığı, aynı branch üzerinde çakışan paralel
  yazma yok. Gün sonunda kaldığı yerden devam; açık iş dururken tüm
  proje tamamlandı sayılmaz.
- Önce mevcut kullanıcıya ulaşan PostgreSQL, OCR/Web Search ve temel
  runtime işlevlerini tamamla. PostgreSQL'in tamamını beklerken bağımsız
  OCR/Web Search ilerlemesi bloke edilmez; bağımlılıkları gerçek kaynakla
  kontrol et. Ardından diğer eski hedefler ve bütün ürün kabulü.
- Her paket için mevcut controller/repo/servis, kanonik giriş, native
  Win/Linux ve sözleşme testleri; exact commit+CI+artifact kanıtı.
  İşlevsel kabul ve fiziksel kullanıcı testi farklıdır. Mevcut test
  kayıtları, user/admin ayrımı, runtime/workspace, data preservation,
  default deny ve açık izinler korunur. Nova9 salt okunur, no live data
  migration/main merge/release without approval.

Ayrıntılar: [PostgreSQL](postgresql-migration.md),
[Admin/OCR](admin-knowledge-roadmap.md), [Open WebUI farkları](openwebui-feature-gap.md),
[Önceki işlevler](remaining-features-roadmap.md),
[Sonraki sahip özellikleri](future-owner-features.md).

## 2 Ocak 2027 — doğrulanmış durum ve kalan işler

Son kabul edilen kaynak: `8671700bbf1f6d20712308d86c67e5ec2505b15a`,
[Foundation 53310914082](https://github.com/TurkuazSoft/Nova10/actions/runs/53310914082).
Altı CI işi, üç tam artifact, Windows genel 546 test (542 başarılı, dört
atlanan), native PostgreSQL 17.12 + PDF/OCR + portable model + Gözcü
sistem yaşam döngüsü ve yerel Veri Seti Merkezi taslak/React fixture kabul edildi. Bu sonuç sentetik hesap ve
disposable veriyle doğrulanmış Windows QA'dır; gerçek kullanıcı bilgisayarı,
production varsayılanı, gerçek kişisel veri migration'ı veya release değildir.

| İş grubu | Son durumda kalan |
|---|---|
| PostgreSQL / sahiplik | Ayrı yerel native çalışma alanı, model kataloğu, gerçek native belge/OCR ve scoped backup/restore QA mevcut; isteğe bağlı aynı süreç sistem tepsisi ve açık yeniden onay adayı eklendi. Normal ürün açılışı ve production varsayılanına geçiş, mevcut kullanıcı verisinin açık onaylı doğrulanmış migration/rollback'i ve tam sistem adaptör kapsaması ayrı. SQLite test ve geri dönüş adaptörü kalır. |
| Belge / bilgi tabanı | Native PDF text + seçili raster/OCR + source/OEM/correction/owner scope doğrulandı. DOCX/XLSX ve karmaşık tablo/yerleşim, opt-in indeksleme/RAG ve fiziksel kabul açık. |
| Web Search | Yerel owned peer ve seçili HTTPS kaynak okuma fixture/React kabulü mevcut. Gerçek dış arama sağlayıcısı, Windows paket içinde kendi SearXNG hizmeti ve canlı dış web kabulü ayrı; varsayılan kapalı. |
| Hafıza / bağlam | Yerel owned kayıt ve seçili kaynak sınırları korunur. Tam PostgreSQL semantic/index ve gerçek Nemotron kullanım senaryosu ayrı. |
| Multimodal | Görüntü/STT/TTS ve gerçek portable model kabulü açık. |
| AURA / iş alanı | WASI kod ve dosya çalışma alanı var. Gerçek dar native AURA worker grant ve fiziksel pilot ayrı. |
| Yönetim/UI | Yetkili native çalışma alanında mevcut modal ve Gözcü geçmişi gerçek React/Windows fixture kabulü. Her yeni görünür menü gerçek izin ve paket kabulüne bağlı. |
| Veri Seti Merkezi | Yerel JSONL önizleme/split, düzeltme, hash zincirli replay ve indirme var. Yerel elle kayıt/Excel TSV taslak Windows QA kabul edildi, tek dosyalık orijinal/replay yedek adayı sırada; kalıcı version store, Parquet ve ayrı onaylı private sync açık. |
| Scheduler + telemetri | İmzalı UTC plan, ayrı rol ve foreground/bağımsız native yaşam döngüsü Windows QA kabul edildi. Dış telemetri varsayılan kapalı; merkez ve açık onay ayrı. |
| Gözcü | Yerel sağlık, seçili model önerisi, sistem ölçüm geçmişi ve açık onaylı uygulama ömrü ölçümleri Windows QA kabul edildi; izole sürüm hazırlama, performans kıyaslama, hata bildirimi siyaseti ve kullanıcı onaylı güvenli geçiş açık. |
| WhatsApp / modeller | Yerel modeli, PDF/OCR ve exact OEM sorgusu birleştiren QA mevcut. İş emri/ruhsat/tedarik listesi için yerel seçili metin/OCR çıktısı intake ve insan onaylı yanıt taslağı adayı; native seçili PNG/PDF OCR geçici aktarım adayı (kaynak ve revizyon bağlı, açık hedef/üzerine yazma onayı); gerçek WhatsApp Business API ve gated Bilge fiziksel kabulü ayrı. |
| Son Windows kabul | Tek EXE, tray, logo, portable dependencies QA; ayrı kullanıcı/makine ve nihai gerçek Windows test/migration/paket seçimi açık. |
