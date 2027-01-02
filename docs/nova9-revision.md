<!--
Dosya Yolu: REPO_ROOT/docs/nova9-revision.md
Amac: Nova9 uygulama kaynak tabanini ve Rust urun donusumunu izlemek
Modul - Markdown
Version: 0.1.35
Aciklama: Kullanici onayli kaynak aktarimi; test ve yayin onayi degildir
Bagimli Oldugu Katman: Documentation
-->
# Nova9 revision - Nova10

## Gorev kontrati

- GOAL: Nova9 islevlerini koruyan, gerektiginde Rust kullanan, kullanilabilir Nova10.
- CANONICAL_ENTRYPOINT: nova10.
- DELIVERABLE: Nova9 kaynak tabanindan baslayarak mevcut Rust Foundation ile birlesik uygulama.
- ACCEPTANCE: islevsel esdegerlik, ayri uygulama verisi, gercek GUI/runtime ve platform dogrulamasi; son aday icin toplu CI ve guvenlik kapilari.
- IN_SCOPE: aktarma, urun islevleri, Python-Rust modul donusumu, veri ve IPC uyumlulugu.
- NON_GOALS: Nova9'a yazmak, yeni alternatif CLI, gercek kullanici verisi tasimak, onaysiz merge/release.
- REPO_BRANCH: feat/nova9-revision, Foundation 6944a97 uzerine kurulmustur.
- BLOCKERS: kanonik urun giris noktasi, veri/config izolasyonu, Python-Rust adaptasyon ve davranis esdegerligi henuz dogrulanmadi.

## Kaynak tabani

Kullanicinin Nova9 kaynak kodunu public Nova10 deposuna aktarma onayi uzerine, Nova9 main kaynak snapshot'i 1483bf96fb68d9ff7966849096907c9da58ed4ee sabitlendi. Ozel depo gecmisi, eski CI, eski yayin/kurulum dosyalari ve eski proje notlari kopyalanmadi. Nova9 deposuna yazilmadi.

| Katman | Dosya |
|---|---:|
| Kok Python girisleri ve requirements | 5 |
| Controller | 11 |
| View | 17 |
| Language | 11 |
| Repository | 30 |
| Service | 93 |
| Tool ve test araclari | 145 |
| Varsayilan config | 27 |
| Toplam | 339 |

Tum 339 dosyanin Git blob SHA degeri kaynak snapshot ile eslestirildi. Kaynak isimleri ve icerikleri ilk aktarimda korundu. Mevcut Rust Foundation kaynaklari, Cargo dosyalari ve CI workflow korunmustur; repo dokumanlari ve gitignore yeni kapsama gore guncellenmistir.

Aktarim disi 92 takipli dosya: docs (72), release (15), eski .github (2), eski kok README/AGENTS/.gitignore (3). Gereken urun dokumanlari ve paketleme adimlari Nova10'a uygun sekilde daha sonra yeniden ele alinacak. Kaynak aktariminda sinirli anahtar ve ortam yolu kalibi kontrolu ile config anahtarlari kontrol edildi; bu kapsamli secret/guvenlik denetimi degildir. Gercek DB, kimlik dosyasi veya model agirligi aktarilmadi.

## Siradaki uygulama paketleri

1. Bootstrap/config ve uygulama kimligi: Nova10 adi, ayri veri kokleri, secret store namespace ve kanonik giris akisi. Mevcut Nova9 verisine dokunma.
2. Python-Rust arayuz siniri ve mevcut IPC sozlesmeleri: eski girisleri yeni kanonik akis ile birlestir, alternatif urun giris noktasi uretme.
3. Mevcut Python core, SQLite, gorev motoru, scheduler ve plugin davranisini koru; somut native/platform, authority veya olculmus performans ihtiyaci varsa ilgili modulu Rust'a tasi.
4. Model yonetimi ve grafik arayuz; BILGE yalniz opsiyonel model olarak ayri kapsamda.
5. Son adayda toplu Windows/Linux build, unit, integration, GUI/runtime smoke, guvenlik ve uyumluluk dogrulamasi. Ardindan paketleme, kullanici onayli merge/release.

Aktarim checkpoint'i 9777f55: kaynak aktarimi SHA eslesmesi PASS. Derleme, runtime, Nova9 esdegerligi, CI ve guvenlik testleri NOT RUN. Bu dal kurulum paketi veya production surum degildir.

## Varsayilan uygulama kimligi ve veri yollari (2026-12-12)

Kullanici karari: Rust yalniz gerektigi yerde kullanilir. Aktarilan Python
uygulamasinin calisan servisleri dil degistirme hedefiyle yeniden yazilmaz.
Mevcut Rust Foundation korunur; bu kesitte Rust kodu degistirilmedi.

- tools/application_paths.py: varsayilan config yolu kaynak/kurulum
  konumundan cozulur, CWD'ye bagli degildir. Windows LOCALAPPDATA/Nova10,
  Linux XDG_DATA_HOME/Nova10 veya ~/.local/share/Nova10 veri kokudur.
  Varsayilan data/ goreli yollar bu koke eslenir. Helper kendi basina
  klasor veya veri dosyasi olusturmaz.
- Runtime, goal worker ve operator composition root ayni cozumleyiciyi
  kullanir. Dort legacy Python girisinde varsayilan config yolu yenilendi.
  Acikca secilen harici config icin aktarilan goreli/mutlak yol kontrati
  korunur; harici config'in Nova9 verisine isaret etmedigi otomatik
  garanti edilmez. Gercek calistirma oncesi bu sinir ve veri hedefleri
  incelenmelidir. Bu bir sandbox veya race-free dosya erisimi degildir.
- Bes SQLite config'i ortak data/nova10_goal_registry.db adini kullanir.
  Control plane varsayilan loopback portu 8766; X11 display 100 ve
  Wayland socket wayland-nova10 secildi. Bunlar bos port/display
  garantisi degildir. Cakisma halinde sessiz fallback planlanmadi.
- Secret store namespace'i NOVA10_SECRET_, Nova10/, nova10-key,
  nova10 ve NOVA10_VAULT_TOKEN olarak ayrildi. Worker launcher ve
  ortak IPC environment alanlari NOVA10_ namespace'ine tasindi.
  Wire protokol surumu, islevsel plugin/driver ID'leri ve yetki
  kurallari degismedi. Legacy smoke/verify araclarindaki sabit Nova9
  env/port/path beklentileri henuz uyarlanip calistirilmadi.
- Nova9'da veri/credential migration veya yeni runtime calistirma yok.
  Varsayilan dizinler ayri olsa da eszamanli runtime davranisi,
  harici config ve explicit tool/provider erisimleri NOT RUN.
- Yerel Linux sentetik dizin deneyinde 4 odakli yol assert'i basarili:
  CWD'den bagimsiz config, DB yolu, control-plane yolu, explicit
  harici config'in onceki goreli yol semantigi. Ek olarak dosya
  yaratilmadigi assert ile kontrol edildi. Test edilen helper blob:
  b0e471bdb99abea4d40748ff1c6fe156b50cefe8. Tum composition graph,
  Windows, uygulama baslatma, full CI ve guvenlik testleri NOT RUN.

Bu checkpoint'te siradaki paket: mevcut Python runtime'in kanonik nova10 giris akisi ile
kontrollu birlestirilmesiydi. Eski launcher/env varsayimlari, fixture config
ve test araclari uyarlanacak; Rust authority kontrati gevsetilmeyecek.
Gerekmedikce yeni Rust kodu veya ikinci CLI yazilmayacak. Bu dal henuz
production veya Nova9 ile islevsel esdeger surum degildir.

## Kanonik baslangic baglantisi - config kontrolu

Kanonik nova10 CLI'ya `check-config --app-root PATH --python PATH`
eklendi. Yerel operator guvenilir mutlak kaynak/paket ve Python executable
yollarini secer. PATH'ten otomatik interpreter secimi, shell, serbest
Python argumani veya model girdisi yok. Rust sadece sabit Python girisine
`--check-config` ile baglanir; var olan Python servisleri korunur.

Python bootstrap'te config kontrolu normal runtime composition'dan once
ayrilir. tools/runtime_preflight.py mevcut typed config servislerini
kullanarak bootstrap, operator, worker, driver ve diger etkin startup
config'lerini okur. Ortak worker ve control-plane config eslesmesini
kontrol eder; bes runtime veri hedefini mevcut path cozumleyicisine verir.
Harici config bu ilk komutta desteklenmez. Cikti sadece sinirli durum
bilgisi, control-plane portu ve worker protokol surumudur. Basarili
config kontrolu runtime baslatma veya authority kabul kaniti degildir.
DB/credential olusturma, token okuma, recovery, socket bind ve worker
launch bu komutun kapsamina girmez. Python bagimliliklari operator
ortaminda kurulu olmalidir.

Rust Foundation'in worker execution/admission sinirlari degistirilmedi.
Kanonik CLI henuz normal runtime'i baslatmaz; bu is icin startup lifecycle,
guvenilir worker launcher ve mevcut authority akisi birlestirilmeli.
Import edilen legacy test araclarinin yeni config/entrypoint beklentileri
henuz uyarlanmadi. Tam build, Python config komutunun gercek uygulama
uzerinde calistirilmasi, Windows/Linux CI ve guvenlik testleri NOT RUN.
Yerel container'da Rust toolchain yok ve GitHub checkout DNS nedeniyle
erisilemiyor. Kapsamli dogrulama kullanici karariyla ertelendi; PASS
iddiasi yok.

## Kanonik uygulama baslangici ve sorgular

Kanonik nova10 CLI'da run, run --once ve mevcut on bir liste/durum
sorgusu ayni giris noktasindan Python uygulamasina baglandi. Yeni crate,
bagimlilik veya paralel uygulama motoru yok. Operator guvenilir mutlak
uygulama ve Python executable yollarini secer. Serbest script/komut
argumani aktarilmaz. Unix run mevcut prosesi exec ile Python'a devreder;
Windows foreground child beklenir. Windows sinyal/kapanis davranisi
ayrica dogrulanacak.

- RuntimeCompositionRoot.build varsayilan observation_only=True ile
  mevcut SQLite repository ve Control Plane composition'i kurar.
  nova9.py kanonik run icin check_configuration sonrasinda bu modu
  acikca secer; harici config bu baslangic akisinda desteklenmez.
- RuntimeHostService OBSERVING durumunda startup recovery, scheduler,
  goal dispatch ve worker reconciliation calistirmaz. Stop mevcut
  worker'lari terminate etmez. Recovery sayaclarinin sifir olmasi
  recovery basarisi degildir.
- ControlPlaneRequestService mutation servisi olmadan mevcut query
  servisine yonlendirir; query policy ve auth korunur. Mevcut query
  servisindeki non-GET reddi kullanilir. Eski internal service davranisi
  ve legacy fixture icin observation_only=False Python API'de kalir;
  kanonik CLI'dan execution secimi yoktur. Bu bir OS sandbox degildir.
- Nova10 SQLite ve local credential store olusturulabilir; API sorgulari
  salt okunurdur, tum uygulama filesystem erisimi salt okunur degildir.
  Host resources/health sorgulari mevcut CPU/RAM/GPU inventory'yi
  kullanir. Port bind basarisi dogrulanmadan readiness iddiasi yok.
- Control Plane HTTP thread start hatasinda socket kapatilir; baslamamis
  thread icin shutdown bekleme hatasi onlenir. Server kimligi Nova10.
- Local Linux Python 3.13.5: uc degisen Python dosyasinin Git blob SHA
  eslesmesi ve syntax compile 3/3. Mock bagimliliklarla uc unittest
  basarili: observation start/tick/stop, eski runtime lifecycle
  servis cagrilari ve query/command dispatch. Test edilen blob'lar:
  bbebfa57212b6459af5b7fa3148ebf26172e5b8e,
  72dac1e728cd18f229a2972f1e99b255b5ebf7f6,
  3e3e661e8ecc6c46f6f9918978e36a93c0675b97.
  Gercek composition, DB schema initialization, HTTP, CLI build,
  process/signal davranisi, legacy smoke, full CI ve guvenlik NOT RUN.
  Yerel Rust toolchain yok, GitHub checkout DNS bloklu. Test harness
  yerel sentetik kontroldur; repoya eklenen yeni test paketi degildir.

Siradaki urun paketi: gercek uygulama startup/composition hatalarinin
giderilmesi, mevcut worker launcher ve authority akisinin kontrollu
baglanmasi. Islevsel Nova9 esdegerligi ve production execution henuz
saglanmadi. Zorunlu toplu test ve yayin kapilari korunur.

## Uygulama baslangic duzeltmeleri

- Mevcut composition import envanterindeki 121 dogrudan yerel modulun
  dosyalari kaynak agacinda mevcut. Bu, import/constructor execution
  veya tam dependency graph dogrulamasi degildir.
- nova9.py, config kontrolunu ortak startup adimi olarak kullanir.
  ImportError, config component, SQLite initialization ve control-plane
  bind asamalari ayri raporlanir. Port cakismasi ayri hata kodudur.
  Bound endpoint, ancak server.start() dondukten sonra raporlanir;
  execution_enabled=false ve mevcut OBSERVING durumu korunur.
  Bu, client HTTP readiness testinin yerine gecmez.
- Lifecycle finally blogunda socket ve baslatilmis host temizlenir.
  Kapanis hatalari exit 1 uretir ve basari STOPPED kaydi bastirilmaz.
  Python runtime'in ham exception metinleri startup JSON'a tasinmaz.
- tools/runtime_preflight.py mevcut config servisleri ve bes data
  path kontrolu icin component ve sabit hata kodu saglar; yeni config
  parser veya alternatif runtime yoktur.
- GoalCompletionService.finalize, durable completion kaydi yokken
  tanimsiz ERROR_ASSIGNMENT_NOT_DURABLE sabitine basvuruyordu.
  Sabit tanimlandi; mevcut reject davranisi korunur.
- Local Python 3.13.5, nova9.py blob
  9d686ae01130799685e212d69a6a701b0285d3ac ile birebir eslesen
  kaynakta 5/5 mock-bagimlilikli odakli unittest PASS: once lifecycle,
  config component failure, SQLite failure, port collision ve cleanup
  failure. Gercek DB/socket veya task execution bu testte calismadi.
  Yeni preflight servisleri ve completion duzeltmesi icin tam runtime
  test NOT RUN. GitHub checkout DNS hatasi ile bloklu; yerel Rust
  toolchain yok. PyYAML 6.0.3 ve psutil 7.2.2 yerelde mevcut.
- Tam CI, guvenlik testi ve paketleme kullanici karariyla ertelendi.
  Rust dosyalari, authority siniri, Nova9, Foundation ve BILGE degismedi.

Sonraki hedef: gercek composition ve SQLite/HTTP baslangic dogrulamasi;
ardindan mevcut gorev/worker fonksiyonlarinin yetki akisina baglanmasi.
Bu checkpoint production-ready veya Nova9 esdegeri degildir.

## Operator sorgularinin tamamlanmasi

Nova9'dan aktarilan mevcut GET servisleri kanonik Nova10 CLI'a baglandi.
12 liste/durum ve 15 ID bazli detay komutu vardir. 16 komut yeni
kanonik baglantidir; bunlardan plugins, plugin ve plugin-capabilities
eski Python operator kontratinda eksikti, mevcut Control Plane rotalari
ile tamamlandi. Yeni API, DB semasi, plugin engine veya worker protokolu
yoktur. Python service ve repository davranislari korunur.

- ID bazli komut: nova10 goal ID --app-root PATH --python PATH.
  Sabit allowlist, Python arguman ayirici ve mevcut URL identifier
  dogrulamasi kullanilir; operator ID'si CLI secenegine donusturulmez.
  Mutation komutlari kanonik Rust CLI'dan expose edilmez.
- Rust/Python komut enum/route esleme kaynak incelemesi 27/27;
  sekiz mutation komutu iki dispatch allowlist'inde yoktur.
  Bu kaynak incelemesidir, Rust derleme veya HTTP islem testi degildir.
- Mevcut SQLite goal registry, goal plan, goal completion ve plugin
  repository dosyalarindan cikarilan, whitespace normalize edilmis
  CREATE TABLE/INDEX SQL bloklari gercek gecici SQLite 3.46.1 DB'sinde
  iki kez uygulandi. WAL, sekiz tablo, integrity_check=ok,
  foreign_key_check bos ve sekiz bos tablo kontrol edildi.
  Gecici DB silindi. Bu dort sema grubu icin DDL deneyidir; Python
  repository initialize metotlari ve kalan semalar calistirilmadi.
- GitHub checkout DNS engeli ve yerel Rust toolchain eksikligi
  devam ediyor. Bu nedenle gercek tum Python composition/HTTP
  runtime, yeni sorgu komutlarinin E2E calismasi, Rust build ve tam
  CI/security NOT RUN. Yeni test paketi veya dependency eklenmedi.

Siradaki hedef degismedi: gercek uygulama startup dogrulamasi ve
mevcut gorev/worker akisinin Rust authority sinirina entegrasyonu.
Sorgu komutlarinin eklenmesi execution qualification degildir.

## Worker config ve plugin adapter uyumlulugu

- Goal ve plugin worker executable'lari paketle gelen config kokunu
  kullanir. Harici config dizini worker startup'ta reddedilir.
  Kayit dosyasi Nova10 worker-ipc dizininde, worker ID'sinin mevcut
  SHA-256 tabanli dosya adi ile eslesmelidir. Plugin context dosyasi
  Nova10 worker-context dizininin dogrudan altinda ve mevcut suffix ile
  bulunmalidir. Dosya adi ve config/data kokleri merkezi helper ve store
  siniflarindan gelir. Bu path kontrolleri OS sandbox, TOCTOU korumasi
  veya worker admission kaniti degildir.
- Goal worker remote plugin factory daha once yalniz env: config ref
  cozerken ana runtime env: ve secret: destekliyordu. Mevcut
  CompositePluginConfigResolver ve SecretStoreRuntimeResolver yeniden
  kullanilarak bu fark giderildi. Secret provider yalniz gerektiginde
  cozulur ve worker composition omru boyunca cache edilir. Yeni provider,
  izin, Rust modulu, IPC protokolu veya secret format eklenmedi.
- Yerel Python 3.13.5: Git blob
  851bbd9afee9e022f4a2f386954d744ff9d3f938 ile birebir eslesen
  application_paths.py, gecici Unicode olmayan kurulum/veri kokunde
  paket config, worker registration path ve plugin context path
  kontrollerinden gecti (3/3). Helper veri dizini olusturmadi.
  Gercek worker executable, plugin/secret provider entegrasyonu,
  Windows yollar, dis config fixture uyumu, Rust build, full startup
  ve HTTP NOT RUN. GitHub checkout DNS engeli ve yerel Cargo eksikligi
  devam ediyor.
- Kanonik Nova10 run OBSERVING modunda kalir. Foundation production
  worker admission saglamadigi icin otomatik execution acilmadi.
  Yeni CI veya genis guvenlik testi calistirilmadi.

Sonraki hedef gercek runtime ve worker composition dogrulamasi, ardindan
mevcut Rust sinirina kontrollu execution baglantisidir. Nova9 deposu,
main, Foundation ve BILGE dallari degistirilmedi.

## Tek ana runtime instance

Kanonik run/--once akisi ayni Nova10 veri kokunde birden fazla ana
runtime surecinin DB initialization ve credential hazirligina ayni
anda girmesini engeller. tools/runtime_instance_lock.py, platformun
mevcut OS lock API'sini kullanir (Linux flock, Windows msvcrt byte lock).
Yeni crate, dependency, IPC, CLI veya worker lifecycle yoktur.
Config check ve operator sorgulari lock almaz. Lock dosyasi
runtime.lock kalicidir; dosya varligi aktif surec kaniti degildir.
OS lock edinilmeden composition baslatilmaz; finally ile descriptor
kapatilir. Ayni veri kokunu kullanan isbirlikci surecler icindir;
harici surecler, hardlink/TOCTOU ve network filesystem isolation
garantisi degildir. Worker process admission hala engellidir.

Yerel Linux'ta helper blob 7866a00930a46f6aef16a99fb62a1b0f4b0dc80a
ile dort odakli gercek surec kontrolu PASS: eszamanli ikinci surec
reddi, normal kapanis sonrasi yeniden lock alma, zorla sonlandirma
sonrasi yeniden lock alma, kalici lock dosyasi. Gecici veri koku
silindi. Windows, tam bootstrap integration, Rust build, CI ve
genis guvenlik testleri NOT RUN. GitHub checkout DNS hatasi ve
yerel Cargo eksikligi suruyor; worker execution acilmadi.

## Gozlem modu baslangic hazirlik kontrolu

- Kanonik run/--once port bind sonrasinda dogrudan readiness basarisi
  raporlamaz. Mevcut OperatorCliCompositionRoot.build_client ile ayni
  authenticated ControlPlaneClient kullanilir; baglanan endpoint ve
  config port/host uyumu kontrol edilir (localhost alias kabul edilir).
  Mevcut read-only credential discovery ve response timeout/limit
  korunur. Yeni endpoint, protokol, Rust modulu veya dependency yoktur.
- tools/runtime_readiness.py, mevcut runtime status GET cevabinin
  OBSERVING ve host start sonucuyla ayni olmasini; goals GET cevabinin
  liste olmasini bekler. Goal query mevcut SQLite repository akisindan
  gelir. Bu iki sorgu basarili olursa control_plane_ready ve
  OBSERVATION_READY raporlanir. Eski control_plane_bound stage artik
  basarili startup cikisi degildir. Readiness hatasi nonzero exit ve
  mevcut cleanup yolunu kullanir. Worker admission, scheduler ve
  mutation kapali kalir.
- Yerel Python 3.13.5, helper blob
  52645e7b9cdd9341d0af5c708bac1a01e5e2a5f5 birebir SHA eslesmesiyle
  compile ve dort mock-client kontrolu PASS: normal status/goals
  sirasi, status mismatch, goal response shape, transport failure
  propagation. Gercek client/socket, SQLite composition, launcher,
  Windows ve Rust build NOT RUN. GitHub clone DNS engeli ve Cargo
  eksikligi dogrulandi; tam CI ve genis guvenlik testleri ertelendi.
  Bu checkpoint worker execution qualification degildir.

## Paket worker entrypoint baglantisi

Mevcut LocalProcessAdapter korunur. Yeni tools/bundled_worker_commands.py
paket config'indeki goal_worker ve plugin_worker profillerini mevcut
Python executable ve mutlak paket script yollarina esler; -E -s -B
argumanlari ayri argv elemanlaridir. Shell veya environment komutu
aranmaz. Virtualenv interpreter yolu resolve edilip degistirilmez.
Kanonik bundled config icin iki profil ve referans degeri sabittir;
eksik script veya degismis profil config check'i durdurur. Harici config
ile kullanilan eski internal fixture API'leri icin mevcut environment
launcher kontrati korunur. Sandbox wrapping ve IPC davranisi degismez.

Kanonik runtime composition ayni argv cozumunu mevcut process adapter'a
verir. Yeni launcher, CLI, Rust modulu veya dependency olusturulmaz.
Bu cozumleme worker admission, auth veya sandbox kabul kaniti degildir.
OBSERVING modunda dispatch/worker launch acilmaz; gercek execution icin
Rust authority baglantisi hala gereklidir.

Yerel Python 3.13.5, helper blob eb006a0fcff0cc147b05421fac2de22416a98519
SHA eslesmesiyle 4/4 odakli kontrol PASS: bosluklu kurulum yolunda
goal argv, plugin argv, mapping order ve ortam komutuna bagimsizlik,
eksik script tanisi. Gecici fixture scriptleri calistirilmadi;
application_paths importu minimal fixture ile saglandi. Gercek
composition, process adapter launch, Windows, Rust build ve tum CI
NOT RUN. Git ls-remote DNS engeli ve Cargo/rustc eksikligi yerelde
tekrar goruldu. Guvenlik testleri ertelendi.

## Native goal authority kapsam degerlendirmesi

Mevcut Python GoalAuthorityService ve ActionLedgerService kaynaklarindaki
exact capability/resource membership, ACTIVE envelope, expiry ve risk
ceiling kurallari Rust runtime authority modulune aktarildi. Action
goal/envelope kimlikleri ayrica birebir eslesmelidir. Host tarafindan
saglanan issued_at/expires_at ve now degerleri ile gecersiz zaman araligi
ve future-issued grant reddedilir. Risk unsigned integer olarak modellenir;
hardcoded risk ust siniri eklenmez. Profile/admission glob patternleri
bu asamada tasinmadi; mevcut envelope kurali exact membership'tir.

ScopeAssessment::Eligible yalniz saf policy sonucudur, execution grant
degildir. EnvelopeSnapshot trusted durable store'dan yuklenmelidir;
su anda bunu saglayan native loader ve authenticated worker integration
yoktur. ActionLedger'in atomik durable claim, presence/identity,
revocation/TOCTOU, sandbox, compensation ve effect admission akislari
bu modul tarafindan uygulanmaz. Python legacy authority degismedi.
Kanonik runtime OBSERVING kalir. Yeni CLI, crate veya dependency yok.

Rust kaynak kodu eklendi; Rust derlemesi, parity, runtime ve tum testler
NOT RUN. Yerel git ls-remote DNS hatasi ve Cargo/rustc eksikligi bu
checkpoint'te tekrar goruldu. Kapsamli CI/security kullanici karariyla
ertelendi. Sonraki gerekli baglanti trusted durable action/envelope
okuma ve native host admission; policy sonucunu Python'da bir boolean
olarak kabul edip execution acma yasaktir.

## Action Ledger ve authority ortak kayit okuyucusu

Yeni SqliteActionAuthorityRepository mevcut action_ledger, goals ve
goal_authority_envelopes tablolarini tek SELECT ile okur. Goal/envelope
ve principal baglantisi ayni sorguda eslesir. Action/goal revision,
state, lease, scope, risk, envelope status/time ve active envelope sayisi
doner. Eski envelope'a bagli action veya eksik kayit None doner.
Birden fazla ACTIVE envelope sayi olarak raporlanir; revoke durumu
kaybolmaz. Bu okuyucu karar vermez. Payload, secret ve grant hash
sonuca eklenmez. Mevcut sema ve veri degismez. SQLite mode=ro,
parametreli sorgu, mevcut timeout ve config database yolu kullanilir.
SQLite WAL sidecar erisimi OS/SQLite davranisina tabidir. Native Rust
DB driver veya yeni harici dependency eklenmedi.

RuntimeCompositionRoot okuyucuyu mevcut resolved DB/timeout ile kurar;
internal composition alanidir, yeni CLI/HTTP API degildir. Henuz
Rust'a transport veya native trusted store yoktur. Python snapshot
tek basina authority kaniti degildir; atomic claim, revision recheck,
authenticated peer, revocation ve sandbox baglantisi gereklidir.
Kanonik runtime OBSERVING kalir; legacy authority/dispatch degismedi.

Yerel Python 3.13.5 / SQLite 3.46.1: yeni repository blob
308e48d0636071b821b07f74e0cefced44e8996e ile eslesen kaynakta
syntax compile ve 6/6 odakli gercek gecici SQLite kontrolu PASS:
uc tabloyu birlestirme ve DB byte hash degismemesi, eksik action,
stale envelope, duplicate ACTIVE sayisi, REVOKED status korunmasi,
olmayan DB'nin yaratilmamasi. Mevcut CREATE TABLE kolon kontratlarina
uygun sentetik kayitlar kullanildi; tum repository initialize/host
calistirilmadi. Composition, Windows, Rust build, native bridge ve
tam CI/security NOT RUN. Yerel GitHub DNS ve Rust toolchain engeli
devam ediyor. No merge/release.

## SQLite snapshot ile native scope sorgusu

Kanonik CLI'ya salt okunur yerel operator sorgusu eklendi:
`nova10 action-authority ID --app-root PATH --python PATH`.
Mevcut nova9ctl.py internal export mode, bundled BootstrapConfigService
ve SqliteActionAuthorityRepository ile mevcut DB'den bir action snapshot
okur. Mutlak DB yolu uygulama config'inden gelir; operator sorgusuna
harici DB yolu verilmez. Mevcut HTTP operator sorgulari degismez.
Bu sorgu yerel dosya erisim izinlerine dayanir; HTTP token veya native
worker authentication yerine gecmez.

Python, policy karari yerine scope icin gerekli alanlari N10AS1 etiketli,
en fazla 65536 byte, UTF-8 length-prefixed ve big-endian integer projection
olarak tek yonlu child stdout pipe ile aktarir. Timestamp UTC epoch
microseconds olarak kayipsiz tasinir; scope listesi basina en fazla
64 kayit ve deterministik siralama. Rust decoder requested action ID,
format, byte/count siniri ve trailing byte kontrolu sonrasinda mevcut
nova10-runtime::authority::assess_scope fonksiyonunu cagirir. Goal/envelope
eslesmesi onceki SQL join'in sonucuna dayanir; native DB authenticity
kaniti degildir. Birden fazla ACTIVE envelope Eligible sonucu engeller.
Cikti scope_assessment ve execution_enabled=false ile sinirlidir.
Snapshot bulunamazsa veya format hataliysa nonzero exit. Scope denial
basarili diagnostik sorgu sonucudur; execution basarisi degildir.

CLI mevcut runtime crate'ine path dependency ekler; Cargo.lock ayni
workspace dependency edge ile guncellendi, yeni harici paket yok.
Surekli IPC server, yeni SQLite driver, DB schema, native trusted
admission, atomic claim veya worker dispatch eklenmedi. Child read
boyutu sinirlidir, fakat genel process deadline/kill cleanup
qualification henuz yoktur. Kullanici secimli trusted Python ve paket
koku gereklidir. Projection action/goal state veya lease icermediginden
sadece scope diagnostigi yapar; stale snapshot veya user-controlled
Python process execution grant olamaz. OBSERVING kapisi korunur.

Yerel Python 3.13.5 / SQLite 3.46.1: exporter blob
eb6e95f8c25a370918cc94cd5a1d2657e84573ad ve snapshot reader blob
308e48d0636071b821b07f74e0cefced44e8996e birebir eslesen kaynaklarda
gecici gercek SQLite fixture ile 5 odakli kontrol PASS:
SQL snapshot -> byte projection (UTF-8, microsecond, stable order,
DB hash unchanged), scope count, frame size, naive timestamp ve
negative risk rejection. Tam bootstrap/export subprocess, Rust decoder,
Rust build/lockfile cargo validation, Windows, native execution ve
CI/security NOT RUN. GitHub checkout DNS ve Rust toolchain eksikligi
devam ediyor. No merge/release.

## Atomik Action Ledger revision ve primary claim gozlemi

Mevcut SQLite update_action compare-and-swap (action_id + revision)
korundu; revision alaninin tam olarak expected_revision+1 olmasi
zorunlu. Gecmis, ayni veya atlanan revision kabul edilmez. Bu yeni bir
ledger veya native DB writer degildir. Mevcut ActionLedgerService.claim
bos/gecersiz worker ID ve PLANNED/RETRY_WAIT durumunda kalan lease
metadata'sini reddeder. Bu tutarsiz kayitlarin legacy recovery ile
ayrica incelenmesi gerekir; otomatik reclaim veya veri onarimi yoktur.
Mevcut _require_lease ayni owner dogrulamasini korur ve bos worker ID
reddeder. Gecerli lease ve durable claim henuz effect authority degildir.

Mevcut action-authority komutu genisletildi. Internal one-shot wire
N10AS2: mevcut alanlarin sonuna u64 BE action_revision, goal_revision;
UTF-8 action state; u32 BE owner-present, owner-valid, lease-present
flag'leri ve varsa u64 BE UTC lease expiry microseconds eklenir.
Eski N10AS1 exporter ve decoder ile karisik surum desteklenmez.
Owner ID degeri aktarilmaz. Rust observe_primary_claim saf gozlem
fonksiyonu unclaimed/current/expired/inconsistent/other state ayrimi
yapar. Cikti action_revision, goal_revision, claim_observation,
scope_assessment ve execution_enabled=false alanlarini icerir.
Bu diagnostik worker kimligi dogrulamasi, due-time eligibility,
revision recheck, atomik Rust claim veya execution admission degildir.
Yeni komut, schema, crate veya dependency yoktur.

Yerel Python 3.13.5 / SQLite 3.46.1: degisen update_action ve claim
metotlarinin ayni kaynak kesitleriyle, sentetik tablo ve minimal
repository/service fixture kullanilarak 6 odakli kontrol PASS:
iki bagimsiz connection yarisi (tek CAS kazanan), ayni/atlanan/eski
revision reddi, sonraki revision, bos/gecersiz owner reddi, orphaned
lease reddi, normal claim. Test edilen update method SHA-256:
716e0cdb7be83769b58a78fd044ed2e7c51d207853aec3508d0e9d140e660ba3;
claim method SHA-256:
346f7be1f66df58bce5c0ed753779b911a91b1300f494aa4d648bf9c3abf9d54.
Bu tam repository/worker E2E testi degildir. N10AS2 exporter/decoder
cross-language execution, Rust build, Windows, tam CI/security ve
mevcut legacy fixture regresyonu NOT RUN. GitHub checkout DNS ve
yerel Cargo/rustc eksikligi yeniden dogrulandi. OBSERVING korunur.
No merge/release.

## Goal worker durable assignment recheck

Mevcut GoalWorkerRpcService, lease token'i internal GoalExecutionRequest
nesnesine tasir (repr disinda). GoalWorkerExecutionCompositionRoot
mevcut SQLite assignment, goal ve worker repository'leri ile
GoalWorkerAssignmentGuard'i kurar. Goal worker'in kendi PID/process
token bilgisi mevcut IPC server token uretim fonksiyonundan gelir;
token formati ve network IPC degismedi.

ActionLedgerGoalExecutionHandler start/status icin request'i korur,
advance basinda ve her plan adiminda, claim oncesinde ve claim sonrasi
execute_claimed oncesinde durable assignment recheck uygular.
Guard, ACKNOWLEDGED/RUNNING assignment, lease expiry, goal/envelope,
worker ve lease token eslesmesini, READY/RECOVERING/RUNNING goal,
RUNNING/desired RUNNING worker ve launcher/PID/process token uyumunu
ister. Mismatch GOAL_EXECUTION_ASSIGNMENT_NOT_CURRENT ile durur.
Plan envelope request ile eslesmelidir. Release request cache'ini
temizler. Onceki test fixture'larinin dogrudan handler construction
kontrati icin optional guard parametresi korunur; gercek bundled worker
composition her zaman guard saglar. Guard verilmemis internal handler
production authority olarak kullanilamaz.

Bu legacy Python admission recheck'tir. Uc ayri repository okumasinin
tek atomik DB transaction garantisi yoktur. Claim ile effect arasinda
revocation yarisi halen mumkundur; claim sonrasi ret durumunda mevcut
ledger recovery mekanizmasi gerekli olabilir. Global stale recovery
davranisi degistirilmedi. Native peer proof, native execution grant,
sandbox ve atomik effect admission henuz saglanmadi. Mevcut Rust
ProcessObservation deneysel proof'tur; production authority olarak
kullanilmadi. Kanonik runtime OBSERVING kalir.

Yerel Python 3.13.5: guard blob
48b49306726afc97f86a394bb96d938ffb88d50b birebir eslesen kopyada,
minimal enum/import fixture'lari ve mock repository/clock ile 12/12
odakli kontrol PASS: valid ACK/RUN, missing assignment, wrong owner,
wrong token, exact expiry, unacknowledged, cancelled goal, changed
envelope, replaced process token, stop request, released assignment
recheck, wrong launcher profile. Gercek SQLite repository/worker
integration, RPC lifecycle, full fixture regression, Windows,
Rust build ve full CI/security NOT RUN. git ls-remote DNS ve yerel
Cargo/rustc eksikligi bu oturumda tekrar kontrol edildi. Yeni Rust
dosyasi, dependency, schema degisikligi, merge veya release yok.

## Worker assignment ortak SQLite snapshot

Onceki uc ayri repository okumasinin yerini mevcut
SqliteGoalAssignmentRepository.get_execution_snapshot alir. Tek
parametreli SELECT assignment, goal ve worker kayitlarini birlestirir;
mode=ro ile DB yaratmaz. WorkerExecutionSnapshot typed contract ve
WorkerExecutionSnapshotReader protocol ayni repository modulundedir.
Yeni DB semasi, store veya ikinci worker akisi yoktur. Guard onceki
state, lease expiry, envelope, worker/PID/process token ve launcher
kontrollerini korur; scheduler request ve resource lease ID eslesmesini
de ister. Bunlar resource lease'in gercek TTL/isolation kaniti degildir.
Lease token ve process token snapshot repr'ine dahil edilmez. Composition
artik bu tek reader'i kullanir. Onceki uc-reader guard constructor'i
degismistir; eski dogrudan fixture cagirilari uyarlanmalidir.

Python 3.13.5 / SQLite 3.46.1: guard blob
14fdcdfb28a6f0b716abd8b512c7ebab39e75b8e birebir eslesmesi ve yeni
get_execution_snapshot method kesiti (yerel method blob
58a920d27a853a84419966f26ee62fcf74e484b1), sentetik uc tablo ve
minimal enum/import fixture ile 9/9 odakli kontrol PASS: normal
snapshot ve DB hash degismemesi, released assignment, exact expiry,
scheduler mismatch, resource mismatch, replaced process, cancelled
goal, missing worker, olmayan DB'nin yaratilmamasi. Gercek SQLite
kullanildi; tum repository initialize ve production composition
calistirilmadi. Windows, native worker proof/transport, Rust build,
genis CI/security NOT RUN. git ls-remote DNS hatasi ve Cargo/rustc
eksikligi bu oturumda dogrulandi.

Bu degisiklik tek okuma snapshot'i saglar, effect'e kadar atomik
yetki veya revocation garantisi vermez. Native peer admission ve
sandbox qualification eksik; Rust deneysel proof'a execution yetkisi
verilmedi. OBSERVING ve mevcut Python Action Ledger korunur.
No merge/release.

## Worker scheduler ve kaynak rezervasyonunun canlilik kontrolu

GOAL: Mevcut kanonik nova10 worker akisinda durable assignment
sahipligini tamamlamak. Yeni runtime, store veya schema yoktur.
Ayni read-only snapshot artik mevcut scheduler_requests ve
runtime_resource_leases tablolarini worker ID ile sinirli LEFT JOIN
uzerinden okur. Guard worker'in guncel lease ID'sini, bagli scheduler
kaydinin HANDED_OFF state'ini ve lease eslesmesini, varsa kaynagin
gercek expiry zamanini denetler. Silinmis, baska worker'a ait, sure
dolmus veya timezone eksik resource lease reddedilir. Opsiyonel
scheduler/lease olmadan CPU-only akis korunur.

Yerel Python 3.13.5 / SQLite 3.46.1: sentetik bes tablo uzerinde
ayri SQL/predicate deneyi 11/11 PASS (normal, worker lease mismatch,
scheduler owner/state/lease mismatch, missing scheduler, missing
resource, resource owner mismatch, exact expiry, naive expiry,
CPU-only). Bu deney commit dosyalarinin veya production composition'in
calistirilmasi degildir. Gercek repository/worker integration,
constructor fixture uyarlamasi, Rust build, Windows ve tam CI/security
NOT RUN. Yerel git DNS hatasi ve Cargo/rustc yoklugu devam ediyor.
Merkezi v3.6.0 kaynaklari okundu; proje pinindeki dosya okuma istegi
404 dondu. Atomik effect admission, native peer proof ve GPU device
isolation halen acik. OBSERVING korunur; Nova9'a yazilmaz; merge/release yok.

## Native SQLite snapshot subprocess lifecycle

GOAL: Kanonik nova10 action-authority sorgusunun mevcut Rust child
sahipligi ve pipe cleanup altyapisini kullanmasi. Onceki blocking
read_to_end ve child.wait yerine pipe_observer.collect_output ile
MAX_FRAME_BYTES + 1 sinirli okuma, 10 saniye monotonic okuma/exit
deadline'i ve typed hata raporu kullanilir. Basari icin hem direct
child exit success hem reader join gerekir. Timeout, oversize,
read/process hatasi ve nonzero exit sonucunda sahip olunan child
cleanup uygulanir. Mevcut cleanup budget ayridir; OS call veya
descendant-held pipe cancellation garantisi degildir. Yeni crate,
dependency, CLI, database veya dispatch yolu yoktur. Native peer
authentication veya atomik effect admission tamamlanmis sayilmaz.

Mevcut worker_pipe integration dosyasina fixed test subprocess
normal/oversize/nonzero/stall kontrolleri eklendi. Rust toolchain
yok; cargo build, fmt, clippy, Rust test, Windows ve tam CI/security
NOT RUN. git ls-remote DNS hatasi bu oturumda yeniden dogrulandi.

Onceki 7b1f184 kaydindaki 11/11 test sonucu icin bu oturumda gercek
yerel tekrar yapildi: Python 3.13.5 / SQLite 3.46.1, exact guard blob
c2e04a78439b39d9bd8dfec4885b5866686844a0, repository method excerpt
5853b6a1988520cad50b7cb44abf50c9439a9609, sentetik bes tablo ve
minimal enum/import fixture ile 11/11 PASS. Her case DB SHA256
degismedigi de kontrol edildi. Onceki oturum icin test calistirma
kaniti mevcut degildi; bu yeni kanit yalniz bu oturumdaki odakli
tekrara aittir. Full repository/worker composition ve eski fixture
uyarlamasi halen NOT RUN. OBSERVING korunur; Nova9 degismez; merge/release yok.

## Atomik assignment ve primary Action Ledger gecisi

GOAL: Mevcut bundled goal worker akisinda assignment/lease kontrolu
ile CLAIMED ve IN_FLIGHT CAS yazimi arasindaki SQLite writer race'i
kapatmak. Ayni SELECT projection artik var olan connection ile de
okunur. Action repository BEGIN IMMEDIATE sonrasinda snapshot'i
okur, mevcut guard politikasini tekrar uygular, action goal/envelope/
worker ve action lease expiry bagini kontrol eder ve revision CAS
yazimini ayni transaction'da yapar. Guard DB veya dis adapter cagirmadan
transaction icindeki kaydi kullanir. Eski internal fixtures icin
admission opsiyoneldir; admission verilen fakat desteklemeyen backend
unguarded yazima fallback yapmaz. Yeni schema/dependency/CLI yok.

Sinir: Assignment/resource state ile durable ledger gecisi serialize
edilir. Authority envelope policy okumasinin tam atomikligi, commit
sonrasi iptal/effect race'i, native peer proof, compensation ve diger
legacy callers kapsama dahil degildir. OBSERVING korunur; Nova9'a
yazilmaz; merge/release yok.

Yerel Python 3.13.5 / SQLite 3.46.1: sentetik iki tablo ile
BEGIN IMMEDIATE/CAS deneyi 4/4 PASS (normal gecis ve concurrent writer
SQLITE_BUSY, stale revision reddi, released assignment reddi,
ledger state/revision korunumu). Bagimsiz SQL deneyidir; commit
dosyalarinin calistirilmasi veya tam worker entegrasyonu degildir.
Onceki 11/11 raporu bu oturumda tekrar calistirilmadi. Local git
ls-remote DNS hatasi, cargo/rustc yoklugu tekrar dogrulandi.
Python syntax/integration, Rust build, Windows ve tam CI/security
NOT RUN. Merkezi v3.6.0 ve proje kurallari onceki oturumda okundu;
pinned referans erisimi 404 olarak kayitlidir.

## Atomik authority envelope kontrolu

Mevcut BEGIN IMMEDIATE transaction icinde assignment snapshot ve
primary ledger CAS arasina unique ACTIVE envelope okuma eklendi.
Goal principal ve envelope binding kontrol edilir. JSON scope listesi
yerine object veya string olmayan elemanlar reddedilir. Mevcut
GoalAuthorityService ayni check time ile capability, resource, risk
ve zaman politikasini uygular. Future issued_at ve timezone eksik
zamanlar da reddedilir; bu zaman kontrolu legacy authorize cagrisina
da uygulanir. Yeni policy engine, schema veya dependency yoktur.

Kanit: Python 3.13.5 / SQLite 3.46.1 ile yerel unittest deneyi
8/8 PASS. Yeni read_unique_active_for_goal methodunun yerel
kopyasi, minimal envelope/mapper fixture ve sentetik iki tablo
kullanildi: valid, revoked, duplicate ACTIVE, wrong principal,
wrong goal envelope, object scope, nonstring scope, missing goal.
Tam repo dosyalari, service callback, transaction integration,
legacy fixtures, Rust build/Windows ve CI/security NOT RUN.
git ls-remote DNS hatasi ve cargo/rustc yoklugu gercek yerel
komutlarla tekrar dogrulandi. Onceki oturumun 4/4 kaydi tekrar
calistirilmadi. Post-commit external effect race, native peer
authentication ve compensation halen acik; OBSERVING korunur.
Nova9, main, workflow, release degistirilmedi.

## Durable primary intent binding

GOAL: Guarded CLAIMED/IN_FLIGHT gecisi sadece revision ve caller'in
gonderdigi ActionRecord ile yetkilendirilmemeli. Mevcut BEGIN IMMEDIATE
transaction icinde kalici action row yeniden okunur. Gercek revision,
izin verilen onceki state, due time, lease sahipligi/expiry ve attempt
gecisi dogrulanir. Dataclass equality ile izinli transition alanlari
disinda operation, payload, capability, resource, risk, plugin,
idempotency ve diger alanlarin degismedigi kontrol edilir. Scope
callback kalici kaydi kullanir. Existing unguarded legacy API degismez;
bu kontrol bundled worker admission yoluna aittir.

Odakli regresyon: Python 3.13.5 ile yerelde is_primary_transition
fonksiyonunun kopyasi ve ActionRecord/enum alanlarinin kopyasi uzerinde
9 unittest PASS. Test senaryolari tools/test_worker_ledger_transition.py
olarak repo'ya eklendi; tam checkout uzerinde calistirilamadi.
Komut: python -m unittest tools.test_worker_ledger_transition.
Gercek SQLite transaction, full integration, Rust build/Windows,
CI/security NOT RUN. Yerel git ls-remote DNS hatasi ve cargo/rustc
yoklugu tekrar kontrol edildi. Bu degisiklik post-commit effect
race veya native peer proof'u cozmuyor. OBSERVING ve Nova9 korunur;
schema/dependency/workflow/merge/release degisikligi yok.

## Primary effect boundary recheck

GOAL: Bundled worker'in IN_FLIGHT commit'i ile adapter.execute
arasinda iptal, recovery veya expiry olursa stale intent'i gondermemek.
Mevcut repository transaction kontrolu ortak _read_guarded_action
metoduna ayrildi. Adapter resolve edildikten sonra yeni read-only
SQLite transaction icinde assignment/resource/worker, unique active
authority, action lease ve kalici IN_FLIGHT kaydinin birebir esitligi
kontrol edilir. Hata veya deny durumunda adapter.execute ve effect
receipt cagrilmaz; mevcut durable intent recovery icin korunur.
Desteklemeyen backend unguarded fallback yapmaz. Legacy admission
olmayan yol degismez.

Sinir: Read transaction bitisi ile external call arasinda halen
race vardir; provider tarafinda atomik admission veya native peer
authentication saglanmamistir. DB write lock dis cagrida tutulmaz.
OBSERVING korunur. Yeni schema, dependency, CLI veya worker akisi
yoktur. Nova9/main/workflow/release degistirilmez.

tools/test_worker_ledger_transition.py dosyasina commit/resolve/check
/execute sirasi, false ve exception halinde adapter/receipt cagrisi
olmamasina iliskin mocked service regression eklendi.
Komut: python -m unittest tools.test_worker_ledger_transition.
Bu commit icin tam checkout, Python testleri, Rust build, Windows
ve CI/security NOT RUN. Yerel git ls-remote DNS hatasi; cargo/rustc
PATH uzerinde yok; Python 3.13.5 mevcut. Bunlar yerel komutlarla
dogrulandi. Onceki test sonuclari tekrar calistirilmadi.

## Bundled worker native proof diagnostic

GOAL: Mevcut Rust ProcessProofAttempt protokolunu sentetik fixture
disinda gercek bundled goal_worker.py ve plugin_worker.py giris
dosyalarina baglamak. Tek exact diagnostic argumani ile runtime
import/config/DB/socket/adapter baslatmadan shared stdlib HMAC
yaniti uretilir. Diger argumanlar fail-closed; normal argumansiz
worker akisi korunur. Host mevcut original pipe, fresh random
key/session/challenge, process snapshot ve cleanup kontratini
kullanir. Yeni CLI komutu, dependency, schema veya RPC yoktur.
Diagnostic key production credential degildir; Python memory
zeroization garantisi yoktur. Diagnostic mode normal worker IPC
session'i degildir; native runtime peer authentication veya
execution admission tamamlanmis sayilmaz. OBSERVING korunur.

Kanit: Yerel Python 3.13.5, helper dosyasinin ayni yerel metni
(SHA256 6aa76dfbe8b769162896a3ce383d5cbab788e56082b6ba9cefd7331c4be36bfa)
ve minimal early-entry fixture ile subprocess deneyi 8/8 PASS:
iki entrypoint adi icin valid frame/MAC, truncated bootstrap,
zero key, extra input. Bu tam worker dosyalariyla yapilan test
degildir. Gercek bundled entrypoint'leri Rust ProcessProofAttempt
ile sinayan existing python_proof.rs integration case eklendi;
Rust test NOT RUN. Python full checkout, Windows, full CI/security
NOT RUN. Git DNS hatasi ve cargo/rustc yoklugu bu oturumda
yerel komutlarla dogrulandi. Central DevStandards v3.6.0 ilgili
kurallari tekrar incelendi. No Nova9/main/workflow/release change.

## Bundled worker RPC admission boundary

GOAL: Native peer admission tamamlanmadan normal goal ve plugin
worker socket'inden legacy token ile execution veya plugin adapter
cagrisi yapilmasini engellemek. Mevcut WorkerIpcServer'a
observation_only kapisi eklendi; iki bundled entrypoint bunu
sabit True olarak gecirir. Config, environment ve RPC payload ile
acilmaz. HELLO, HEARTBEAT ve SHUTDOWN mevcut credential/protocol
kontrollerinden sonra calisir. Diger tum operasyonlar (future
operation dahil) WORKER_IPC_NATIVE_ADMISSION_REQUIRED ile reddedilir.
Ayrica plugin health/probe cagrilari adapter'a ulasmaz.
Mevcut internal/legacy server constructor default davranisi korunur;
bundled worker execution smoke senaryolari native gate tamamlanana
kadar bu bilincli kisitlamaya takilabilir. Worker composition startup
halen adapter/config kaynaklarini kurabilir; tam sandbox degildir.
Native diagnostic basarisi normal socket icin grant degildir.
Yeni protocol, schema, dependency veya ikinci urun akisi yoktur.

Kanit: Local Python 3.13.5 / psutil 7.2.2, Linux gercek TCP
loopback uzerinde python -m unittest -v tools.test_worker_ipc_observation
5/5 PASS. Uc kaynak dosyasi Git blob SHA ile dogrulanmis kopyalardan
hazirlandi: worker_ipc_server (base 337dcaafb3077fc7c2dc847ada6aca80c634a1a5,
updated 75a0278e9bc18b876dc43a4376b685609ca69143), worker_ipc_wire
410e1df4dd482933ab763b9abec35ae45ed20a01 ve worker_ipc_contracts
e7f29db0db8879c82c0ff0a5dfe004e2d84c1982. Test blob
d273a0ee0b4314d7a46e239dffb369b4bd39b9e3. py_compile iki
test edilen dosyada PASS. Gercek server/wire ve sentetik handler
kullanildi; tam worker entrypoint startup, provider effect, native
peer proof, Rust build, Windows ve full CI/security NOT RUN.
Git DNS hatasi ve cargo/rustc yoklugu local komutlarla dogrulandi.
Project pinned v3.1.0 AGENTS/core/architecture/security/testing/Rust
dosyalari erisilebilir; pinned Python profile 404, onceki v3.6.0
Python profile referansi korunur. OBSERVING, Nova9/main/workflow
ve release sinirlari degismedi.

## Native host-owned bundled worker observation

GOAL: Test dosyasindaki dogrudan worker spawn/entropy/pipe setup
kodunu mevcut nova10-runtime sinirina tasimak ve iki bundled
entrypoint uzerinde proof sonrasi authenticated heartbeat kontratini
uygulamak. Yeni bundled_worker modulu sadece fixed Goal/Plugin
diagnostic girisini kabul eder; trusted absolute root/interpreter,
canonical script, temiz environment ve original pipe kullanir.
Fresh key/session/challenge mevcut kilitli getrandom 0.3.4 ile
uretilir. Bu dependency daha once dev-dependency olarak vardi;
yalniz experimental-auth feature icin optional runtime dependency
oldu, lock package listesi degismedi. Python helper mevcut proof
frame'ini ve iki sirali, domain-separated MAC heartbeat frame'ini
uretir. Tekrarli transcript alanlari reddedilir. Existing Rust
integration test artik runtime API'sini kullanir, iki heartbeat ve
cleanup sonucunu bekler. Default build, normal RPC ve CLI degismez.
Bu tanilama sureci ayri child'dir; normal worker transport peer
authentication, effect authority veya surekli oturum degildir.
OBSERVING ve onceki RPC admission gate korunur.

Yerel Python 3.13.5 Linux subprocess testi: iki GERCEK bundled
entrypoint dosyasinin Git blob SHA degerleri 13f177d817d2e5cb88673eec7e519741ef8a7379
ve d81f1979b35b6a90243d8b649681eea55387f9bf ile eslesen yerel kopyalari,
yeni helper blob 1db30d509d6675ebb6e032195f9caa953160328d kullanildi.
10/10 unittest PASS: her worker icin proof+iki MAC/sequence frame,
short bootstrap, repeated field, zero key, unknown argument.
Uc dosya py_compile PASS. Ayri Python verifier ile wire/MAC
dogrulandi; Rust verifier calistirilmadi. Tam worker normal startup,
Rust build/fmt/clippy/test, Windows ve full CI/security NOT RUN.
Git DNS hatasi ve cargo/rustc yoklugu bu oturumda gercek local
komutlarla dogrulandi. Native integration test komutu:
cargo test --locked -p nova10-runtime --features experimental-auth
--test python_proof bundled_worker_entrypoints_answer_native_diagnostic_proof -- --ignored
(NOVA10_TEST_PYTHON trusted absolute interpreter). Nova9/main/workflow
ve release degismedi.

## Host-driven native heartbeat challenge

GOAL: Bundled native proof sonrasi onceden buffer'a yazilmis iki
heartbeat yerine ayni original pipe ve ayni process instance uzerinde
host tarafindan istenen canli heartbeat alisverisi. Existing
ProcessProofAttempt reader thread'i proof sonrasi bounded channel
uzerinden fresh 32-byte challenge alir, original stdin'e yazar.
Worker yalniz tam, nonzero, tekrarsiz challenge'a mevcut
HEARTBEAT envelope (request_id = 64 lowercase hex) ve session MAC
ile cevap verir. Host exact challenge binding, sequence, MAC,
identity ve mevcut monotonic deadline kontrollerini uygular.
1..32 heartbeat budget, invalid budget/entropy/challenge/transport
hatalari terminal; reader ve child cleanup mevcut altyapiya bagli.
Legacy two-heartbeat fixture API korunur. Yeni dependency, CLI,
config, schema veya RPC yoktur.

Python 3.13.5 Linux: gercek goal_worker.py ve plugin_worker.py
diagnostic subprocess'leri, blob SHA 13f177d817d2e5cb88673eec7e519741ef8a7379
ve d81f1979b35b6a90243d8b649681eea55387f9bf; yeni helper blob
01b7d7be37ccbaf06e5c665d86953a931051dbe1. Iki unittest (2/2 PASS),
her worker icin bes challenge/MAC/frame, clean EOF, short challenge,
zero challenge, replay ve 33. challenge reddi (12 subprocess).
py_compile uc dosya PASS. Rust unit testleri exact challenge body
ve invalid budget icin eklendi; existing native integration test
iki gercek entrypoint icin bes heartbeat bekler. Rust build/test,
Windows, normal worker startup, full CI/security NOT RUN.
git ls-remote DNS hatasi ve cargo/rustc yoklugu local komutlarla
dogrulandi. Bu bounded diagnostic session normal RPC peer admission
degildir, surekli production oturumu veya execution grant saglamaz.
OBSERVING ve non-lifecycle deny gate korunur; Nova9/main/workflow/
release degismez.

## Canonical run native startup diagnostic

GOAL: Onceki native bundled worker API'sini sadece test kodunda
birakmadan mevcut nova10 run / run --once akisina baglamak.
CLI experimental-auth feature'i mevcut runtime feature'ini forward
eder; yeni crate/dependency/lock degisikligi yok. Iki fixed bundled
worker icin proof, uc fresh challenge heartbeat ve direct-child/
reader cleanup tamamlanmadan opt-in foreground uygulama baslamaz.
Native failure typed ve nonzero exit; unsupported OS fail-closed.
Basari mesajinda execution_enabled=false. Normal run OBSERVING
olarak kalir. Default build, check-config ve read-only query
davranisi korunur. Yeni CLI komutu veya paralel urun akisi yok.
Preflight child'lari normal worker RPC peer degildir; native
production admission, surekli worker session veya effect grant
olarak kullanilmaz.

Kanit: Onceki committeki gercek iki bundled entrypoint ve helper
yerel Git blob SHA ile eslesti (13f177d, d81f197, 01b7d7b).
Bu oturumda Python 3.13.5 ile iki diagnostic subprocess yeniden
calistirildi; her biri proof, uc fresh challenge/MAC ve clean EOF
exit dogrulamasi PASS. Yeni Rust CLI/run entegrasyonu degildir.
CLI testine missing worker fail-closed (run ve --once), trusted
Python ile iki gercek worker diagnostic ve sentetik observation
entrypoint case eklendi. Rust fmt/build/test ve Windows NOT RUN;
cargo/rustc PATH uzerinde yok, git ls-remote DNS hatasi gercek
komutla dogrulandi. Tam CI/security ertelendi, workflow degismedi.
Pinned DevStandards v3.1.0 core/architecture/security/testing/Rust
ve guncel v3.6.0 git workflow incelendi. Local worktree UNKNOWN.
Nova9/main/release degismez.

## Observation-only normal worker startup

GOAL: Normal goal/plugin worker observation startup'inda henuz
admission verilmeyen execution composition, provider adapter ve
secret store'u acmamak. Onceki execution kurulum kodu private
_build_execution_rpc factory'lerine tasindi; normal main bu
factory'leri cagirmiyor ve RPC handler vermiyor. Existing config,
trusted runtime path, plugin context descriptor shape ve lifecycle
kontrolleri korunur. Plugin manifest parse ve provider/secret
resolution intentionally deferred; observation-ready execution-ready
anlamina gelmez. Diagnostic argv ayni. Yeni runtime bagimliligi,
schema, protocol veya alternate entrypoint yoktur.

Kanit: Python 3.13.5, PyYAML 6.0.3, psutil 7.2.2 Linux.
python -m unittest -v tools.test_bundled_worker_observation
tools.test_worker_ipc_observation -> 9/9 PASS (4 yeni, 5 mevcut).
Gercek iki bundled worker normal subprocess olarak minimal gercek
observation source/config staging'inden baslatildi; execution
module'lari ve provider/secret store bulunmuyor. Gercek TCP
HELLO/HEARTBEAT, execution deny, SHUTDOWN ve registration cleanup,
fixture state dosyalari birebir korunmasi; invalid registration
ve malformed plugin descriptor reddi dogrulandi. py_compile 3/3
PASS. Test edilen yeni blob'lar a33e2b9981dedbbd0d4591dae6a9be60be23246b,
4b105f124673d0930b20b746a476177c25fdf95d ve
44578abfe295c24011947cc0db11325896247258. Unchanged test dependencies
base Git blob SHA ile eslesti. Tam repo/normal host orchestration,
native Rust integration, Windows ve CI/security NOT RUN. Local
git ls-remote DNS failure, cargo/rustc yoklugu tekrar dogrulandi.
Execution factory'leri henüz production admission ile baglanmadi.
OBSERVING korunur; Nova9/main/workflow/release degismez.

## Worker startup rollback

GOAL: LocalProcessAdapter post-spawn identity lookup failure,
handshake failure veya interruption durumunda direct child ve
credential lifecycle'i ayni rollback yolunda kapatir. Startup
basarisi oncesi launcher poll kontrolu ve HELLO sonucu icin
monotonic deadline tekrar kontrolu eklenir. Bilinen exited child
PID'i cleanup icin tekrar acilmaz. Direct child halen alive ise
PROCESS_STARTUP_CLEANUP_FAILED; credential release finally ile
denenir. Existing descendant cleanup best-effort kalir; process
tree isolation/native attestation degildir. Blocking IPC request
halen timeout budget'ini asabilir; gec donen HELLO artik kabul
edilmez. Credential issue icindeki partial write ve normal
terminate lifecycle bu degisikligin disindadir.

Kanit: Python 3.13.5, psutil 7.2.2, Linux: 7/7 unittest PASS
(4 gercek direct subprocess, diger senaryolarda mock).
tools/test_local_process_startup.py repo'ya eklendi; local test
launch, _await_handshake, _force_stop_process_tree metodlarinin
birebir kopyalari ile minimal class/import/domain fixture'inda
calistirildi. Credential store ve HELLO failure mocked.
Test edilen method uzunluklari ve FNV-1a degerleri:
3520/1117595524, 2357/3708040505, 1144/2396964992;
candidate source ile eslestirildi. Test Git blob
c190434ba16ca91596e405fe89aa753acc5887d1. Local fixture/test
py_compile PASS; tam repo import/test NOT RUN. Full CI, Rust,
Windows NOT RUN; local git DNS error ve cargo/rustc yoklugu
tekrar kontrol edildi. Current DevStandards v3.6.0 ilgili
core/architecture/security/testing/Python/git kurallari incelendi.
No schema/dependency/workflow, Nova9/main/release change.
OBSERVING ve native execution deny gate korunur.

## Worker IPC monotonic read and startup budget

GOAL: Partial socket read ile per-recv timeout'un yenilenmesini
engellemek. WorkerIpcWire.receive mevcut socket timeout'u veya
caller deadline'i (hangisi daha erken ise) header+body+decode
icin tek monotonic budget olarak kullanir. Original socket timeout
finally ile korunur, frame format ve payload limiti degismez.
Bytearray ile fragment birikimi sinirli tutulur. WorkerIpcClient
optional deadline'i connect/send/receive boyunca uygular, mevcut
connect ve request timeout'larini genisletmez. LocalProcessAdapter
HELLO startup deadline'ini client'a aktarir. Server mevcut
receive cagrisi ile aggregate read budget kullanir.
Bu OS/DNS/disk islemlerinin kesilebilirlik garantisi, native peer
attestation veya execution admission degildir. Handler runtime ve
normal terminate/descendant cleanup kapsam disi. OBSERVING korunur.

Kanit: Local Python 3.13.5, Linux socketpair, gercek socket IO.
python -m unittest -v tools.test_worker_ipc_deadline: 6/6 PASS.
Fragmented valid frame, slow header, shared header/body deadline,
explicit shorter deadline, expired buffered frame, max size.
py_compile wire/test PASS. Exact tested wire blob
77f602d823c80761c2c373931ee2507c30fe60cb, test blob
5e0fda854e9fabc46b197a1e1b3100a5d5c9cefa. Client/adapter
integration ve onceki regression suites NOT RUN; full repo
checkout git DNS failure. cargo PATH uzerinde yok. Rust, Windows,
full CI/security NOT RUN. Project pinned DevStandards v3.1.0
core/architecture/security/testing incelendi, pinned Python
profile 404; onceki v3.6.0 Python profile referansi korunur.
Local worktree UNKNOWN. No new dependency/schema/workflow or
Nova9/main/release change.

## Worker shutdown and retry-safe tracking

GOAL: Normal terminate sonunda process kapatilamasa bile finally ile
tracking/credential silinmesi hatasini duzeltmek. In-memory tracked
process token saklanir; wrong token mevcut kaydi temizleyemez.
Direct child icin original Popen handle ve wait kullanilir. Diger
process icin ayni psutil object uzerinde identity kontrolu ve signal.
Graceful SHUTDOWN request ve wait ayni monotonic deadline'i kullanir;
fallback terminate/kill ayri bounded wait. Process exit ve launcher
cleanup tamamlanmadan credential release yapilmaz; release failure
tracking'i korur ve retry edilir. AccessDenied status confirmed exit
sayilmaz. Existing native execution deny gate korunur.

Kanit: Python 3.13.5 / psutil 7.2.2 Linux, unittest 7/7 PASS.
Gercek direct subprocess'ler ile 7 senaryo; credential store ve RPC
mock, failure injection. Yerel fixture'da status/terminate/
_cleanup_tracked_process exact method kopyalari (4587 bytes,
FNV-1a 4124003548, SHA256
5620b24b9df53cb6fa41cdf32956b58c8fbd469033b7f27694d0586ba4db2249).
Minimal class/domain/dependency fixture; full LocalProcessAdapter
import veya full checkout testi degildir. Checked-in test blob
791be4e7ecdd29442d5afe3284f0b1faff90bde1. py_compile fixture/test
PASS. RuntimeSupervisor entegrasyonu, gercek graceful RPC,
descendant tree cleanup, Rust/Windows ve full CI/security NOT RUN.
Existing process cleanup helper best effort; launcher exit tam
process tree exit kaniti degildir. Graceful budget OS/disk
blocking veya fallback toplam suresi icin hard deadline degildir.
Local git DNS failure ve cargo PATH yoklugu kontrol edildi.
Pinned DevStandards v3.1.0 ilgili core/architecture/security/testing/
git workflow incelendi; pinned Python 404, current v3.6.0 Python
profile okundu. No new dependency/schema/workflow, Nova9/main/release.

## Supervisor stop intent retry

GOAL: STOPPING kaydini reconcile ve graceful_shutdown akislarinda
yeniden ele almak. Durable STOPPING/desired STOPPED kaydi korunur,
lease validation ve normal restart islemlerinden once stop intent
islenir. Eksik PID/token cifti reddedilir. Status veya terminate
hatasinda explicit lease release yapilmaz. Process zaten kapanmissa
stop retry tekrar sinyal gondermez. Graceful shutdown STOPPING
kayitlarini da kapsar; existing revision CAS korunur.
ResourceLeaseService TTL purge halen bagimsizdir; fiziksel GPU
sahipligi, atomic lease/state transition, startup identity gap,
restart sonrasi untracked credential cleanup ve tam process-tree
custody bu degisiklikle garanti edilmez. Stop failure halen caller'a
propagate eder. OBSERVING ve native execution deny gate korunur.

Kanit: Linux Python 3.13.5, unittest 6/6 PASS. Exact candidate
reconcile_all/graceful_stop/graceful_shutdown method slice
5776 bytes FNV-1a 3473610724, SHA256
a727e4e568ca0d6fb9c55bd8479839a89522c96032435f626835dbbbd9ce8fc8.
Minimal class and copied domain fixture, mock repository CAS,
process adapter and lease service. Test blob
ae731da4a2142121efb8115eb42e850ca75b04c9. Fixture and test
py_compile PASS. Full repository import, real SQLite/worker
integration, Windows/Rust and full CI/security NOT RUN.
Git ls-remote DNS failure, cargo missing on PATH verified locally.
Current DevStandards v3.6.0 relevant sections reviewed; project
AGENTS retained. No new dependency/schema/workflow; no Nova9,
main merge or release.

## Guarded action recovery and authority denial

GOAL: Worker assignment sinirinin global stale recovery scan ile
asilmasini ve primary authority denial durumunda legacy unguarded
ledger update yapilmasini engellemek. Guarded handler stale
CLAIMED/IN_FLIGHT kaydini oldugu gibi birakir; mevcut RUNNING receipt
ile bekler. Sonraki tick yeni kaydi okur. Guarded execute_claimed
authority denial halinde PermissionError verir; kaydi ve adapter'i
degistirmez. Legacy internal caller davranisi korunur.
Host startup recovery mevcut, ancak host-owned periodic recovery
ve native recovery/probe admission henuz entegre degil. Bu nedenle
guarded stale intent yeni host recovery olmadan RUNNING kalabilir;
OBSERVING ve execution deny gate korunur. Bu fail-closed taslak
degisikligidir, production recovery completion degildir.

Kanit: Python 3.13.5 local unittest 6/6 PASS, iki exact method
kopyasi (1015 bytes FNV-1a 1325967364 ve 1653 bytes FNV-1a
3183265720), minimal domain/class ve mock fixture.
py_compile fixture PASS. Existing repository regression file
4 test method ile genisletildi, tam repo import/test NOT RUN.
Git ls-remote DNS failure ve cargo/rustc PATH yoklugu kontrol
edildi. Native Rust, Windows, full SQLite/worker integration ve
full CI/security NOT RUN. Current DevStandards v3.6.0 ilgili
bolumler ve pinned security okundu; project AGENTS korundu.
No dependency/schema/workflow change, Nova9/main/release yok.

## Host-owned periodic claim recovery

GOAL: Guarded worker global recovery scan kaldirildiktan sonra
mevcut runtime dispatch tick'i icinde stale CLAIMED kayitlarini
merkezi olarak geri almak. Storage query sadece expired CLAIMED
satirlarini bounded ve deterministic order ile secer; IN_FLIGHT
ve COMPENSATING satirlari query disindadir. Service state/aware
expiry kontrolu ve existing revision CAS ile RETRY_WAIT yapar,
provider/adapter cagrisi yapmaz. RuntimeHost RUNNING durumunda
dispatch oncesi scan cagirir ve recovered_action_count toplamini
gunceller. OBSERVING tick degismez. Unsupported backend fail-closed.
Existing startup recovery ve legacy full scan degismez.
Concurrent update hata olarak propagate eder. Belirsiz external
effect/probe admission, full native production session ve startup
recovery authorization henuz tamamlanmadi; otomatik execution
kapali kalir. CLAIMED disindaki stale intent bu periodic scan ile
requeue edilmez.

Kanit: Python 3.13.5 Linux, python -m unittest -v
tools.test_host_claim_recovery 7/7 PASS (0.024 s).
Local minimal class/domain fixture, exact new SQL query + scan
+ tick methods; actual temporary SQLite selection with minimal
schema, mocked CAS and host collaborators. Method length/FNV:
693/2519680034, 1001/3574114975, 1419/479913919.
Test blob 0c907872a1ad9eceb839a8b0dc782b4e0e7b6db6.
Fixture modules/test py_compile PASS. Full repo imports,
real CAS transaction/host composition, Windows/Rust/full CI
NOT RUN. git ls-remote DNS failure observed; cargo not on PATH.
Pinned DevStandards v3.1.0 relevant core/architecture/security/
testing/git workflow read; pinned Python 404, current v3.6.0
Python profile read. Local worktree UNKNOWN. No dependency/
schema/workflow changes, Nova9/main/release unchanged.

## Host-owned unknown effect retirement

GOAL: Expired IN_FLIGHT/COMPENSATING kayitlarinin yetkisiz provider
probe veya replay olmadan belirsiz sonuc olarak kaydedilmesi.
Existing runtime_workers ve action_ledger tablolarinda BEGIN
IMMEDIATE transaction, bounded selection ve revision CAS kullanilir.
Yalniz durable STOPPED + desired STOPPED, PID/process token ve
resource lease pointer olmayan owner secilir; missing/active/
restart-intent/inconsistent owner degistirilmez. Expiry aware
olmalidir. EFFECT_UNKNOWN veya COMPENSATION_UNKNOWN sonucu
basari/tekrar deneme anlamina gelmez; intent, onceki receipt
alanlari ve attempt counters korunur. Gec receipt eski revision
ile overwrite edemez. Bu durable worker kaydi OS child exit veya
remote effect completion kaniti degildir. Gercek native custody
ve provider resolution hala gerekli. Active/unknown owner
kayitlari beklemede kalabilir. SQL ISO date filtering mevcut UTC
storage convention'a baglidir; malformed timestamps fail closed
veya atlanabilir. Startup action recovery artik claim + uncertain
local transitions kullanir; eski full scan API internal legacy
callers icin kalir. Legacy startup davranisi intentionally degisir;
full regression gerekli. RUNNING tick dispatch oncesi iki scan;
OBSERVING unchanged.

Kanit: Local Python 3.13.5, actual temporary SQLite transaction
and CAS, 6/6 unittest PASS (0.105 s), fixture module/test py_compile
PASS. Exact new repository method 2318 bytes FNV 1652255873,
service method 292 bytes FNV 1316830191; existing _update_action
and _connect copied; minimal class, equivalent domain fields,
minimal SQLite schema and fixture mapper/insert. Full repo
imports/schema/host startup and tick integration NOT RUN.
Test blob fcc4ec63ccf2f8e1ecc6f4b42693c5dddeecc600.
Prior host regression mock updated for second scan, NOT RUN.
Full checkout blocked by git DNS; cargo unavailable on PATH.
Pinned v3.1.0 core/architecture/security/testing/git workflow
reviewed, Python profile v3.6.0. No schema/dependency/workflow
changes. Nova9/main/release unchanged; OBSERVING retained.

## Caller-driven native pipe observation session

GOAL: Tek fonksiyonda biten challenged observation yerine ayni
original child/pipe/proof baglaminda host-driven tick/pulse/finish
API'si. ProcessProofAttempt.open_challenged_session bounded
ChallengedPipeSession dondurur; onceki bundled/preflight API ayni
session'i kullanir. Her pulse fresh challenge ve existing identity,
MAC, sequence, idle/lifetime kontrolleri. 1..32 pulse budget,
incomplete finish veya over-budget terminal; first failure
korunur. Explicit finish child reap ve reader join evidence
dondurur; Drop best effort. Host tick'i surdurmelidir.
Session child ve registry borrow'unu tutar; bir registry uzerinde
es zamanli session ownership, normal RPC peer admission veya
task dispatch saglamaz. Existing legacy fixture path korunur.
Python diagnostic pipe helper partial read/write tamamlar;
truncated EOF ve zero-progress IO fail closed. Wire/MAC format
degismez. OBSERVING ve normal execution deny gate korunur.

Kanit: Python 3.13.5 Linux, gercek local
python -m unittest -v tools.test_native_worker_pipe: 5/5 PASS,
0.635 s. Fragmented stream doubles, short bootstrap/nonce,
zero-progress write; iki tam bundled entrypoint ile 12 gercek
subprocess (5/32 heartbeat, truncated, replay, zero nonce ve
33rd nonce rejection; independent HMAC byte-for-byte).
py_compile 4 dosya PASS. Exact tested blobs helper
d66a407a7df14ec214a9ee974af166fa9f200130, test
f11185f8a3b1f7af008903bd8089b2107ded74e6, entrypoints
a33e2b9981dedbbd0d4591dae6a9be60be23246b ve
4b105f124673d0930b20b746a476177c25fdf95d.
Rust caller-driven complete/incomplete/over-budget/drop
regression eklendi, NOT RUN. Rust build/fmt/test, Windows,
normal worker RPC integration ve full CI/security NOT RUN.
git ls-remote DNS failure ve cargo/rustc PATH yoklugu yerel
komutla dogrulandi. Pinned v3.1.0 relevant core/architecture/
security/testing/git workflow/Rust and current v3.6.0 Python
profile reviewed. Local worktree UNKNOWN. No dependency/schema/
workflow, Nova9/main/release changes.

## Runtime host shutdown completion and retry

GOAL: Supervisor graceful_shutdown tek worker hatasinda sonraki
worker'lari terk etmemeli; Host tamamlanmayan shutdown icin STOPPED
gostermemeli. Mevcut secilen worker setinin her uyesi icin stop
denenir; ilk Exception korunur ve WORKER_SHUTDOWN_INCOMPLETE
olarak propagate edilir. KeyboardInterrupt gibi BaseException
Supervisor tarafinda yutulmaz. Host STOPPING durumunu korur,
RUNTIME_HOST_SHUTDOWN_INCOMPLETE kodu gosterir, stop retry
kabul eder; start/tick reddedilir. Yalniz basarili shutdown
STOPPED ve temiz error code uretir. OBSERVING davranisi ayni.
Yeni shutdown scheduler, thread veya alternatif CLI yoktur.
Retry mevcut Host instance'inda caller tarafindan tetiklenir;
process restart, native descendant custody ve concurrent start/stop
serialization bu degisikligin kapsami disindadir.

Kanit: Python 3.13.5 Linux, python -m unittest -v
tools.test_host_shutdown_retry: base 62f93f0 1 PASS, 2 FAIL,
1 ERROR; aday 4/4 PASS (0.007 s). Gercek iki child subprocess,
fault-injected process adapter, mock repository revision CAS
ve resource lease. Iki TAM production service module ve iki
domain contract module ile SystemClock staging'e kopyalandi;
base service blob'lari 1b1228f746ee9f397eaa6d0a4161cb30645fa59d
ve 1521eab2cc300c6c619f0817d412195bc53bb8df; contracts
bbebfa57212b6459af5b7fa3148ebf26172e5b8e,
f6fa0dc3eacff2c3aac8ba25b56f4fe5104c04e8, clock
dd1f0a6506661bb7aa024a243091d88e7d6ee65c.
Unused imported annotation dependencies minimal stubs;
full repo composition veya production process adapter testi
degildir. Candidate service/test Git blobs
646a2af8adefb9ce5e18cb0e20e003d9b006cee4,
8a31c2280bbe3a70aabd2cd5f49ce5a652afbf34,
d60ba1898e127c5e0061aa57be9df3361a90b60f.
py_compile 3/3 PASS. Git checkout DNS blocked; Rust cargo/rustc
PATH uzerinde yok. Rust native session, Windows, real SQLite
composition and full CI/security NOT RUN. Pinned v3.1.0
core/architecture/security/testing/git workflow/Rust and current
v3.6.0 Python profile reviewed. No dependency/schema/workflow,
Nova9/main/release changes. OBSERVING retained.

## Worker revision integrity and durable shutdown regression

GOAL: Worker optimistic concurrency generation'ini Action Ledger
ile ayni exact positive increment kuraliyla korumak. Existing
SqliteWorkerRepository.update_worker, positive int expected
revision ve tam +1 int candidate revision disindaki yazilari
SQL calistirmadan reddeder. Existing WHERE revision CAS korunur;
bool/float, same/decreased/skipped revision reddedilir. Existing
Supervisor _save path her update'te +1 kullanir. Insert policy
ve schema degismez. Dogrudan SQL kullanan diger writer'lar icin
global DB invariant veya concurrent lifecycle serialization
garantisi degildir.

Kanit: Python 3.13.5 Linux, python -m unittest -v
tools.test_host_shutdown_retry. Base 949378c repository ile
5/6 test method PASS, 1 FAIL (6 invalid revision subcase
beklenmedik sekilde write kabul etti). Candidate 6/6 PASS
(0.109 s), 6 independent invalid revision subcase reddedildi.
Existing multi-worker shutdown testi mock repository yerine
actual SqliteWorkerRepository ve iki real child kullanir.
STOPPING, STOPPED ve lease pointer kalici saklama; repository
reopen sonrasinda retry; stale revision CAS reddi dogrulandi.
Lease service ve process adapter fault-injected mock olarak
kalir. Actual full host/supervisor/repository modules ve actual
domain contracts, repository ABC, clock staging; kullanilmayan
annotation import dependencies stub. Full runtime composition
ve production process adapter testi degildir. py_compile 2/2
PASS. Tested candidate blobs:
43457912e8b5856be2dc835d940238bd770a9958,
e7a67de163c87a52588024ce6bf5f758493ca8dd.
Unchanged staged source blob checks: host 646a2af,
supervisor 8a31c22, runtime contracts f6fa0dc, bootstrap
contracts bbebfa5, clock dd1f0a6, worker repository ABC ac57fb6.
Full repo checkout git DNS blocked; cargo/rustc not on PATH.
Rust/Windows/full CI/security NOT RUN. Pinned v3.1.0 related
standards and current Python profile read. No schema/dependency/
workflow changes, Nova9/main/release unchanged. OBSERVING retained.

## Tracked worker identity conflict integration

GOAL: LocalProcessAdapter.status tracked PID/token conflict'i
confirmed exit olarak dondurmemeli. Mismatch artik terminate
ile ayni PROCESS_IDENTITY_MISMATCH ValueError uretir; Supervisor
graceful_stop ve reconcile_all hata yolunda explicit lease
release veya exit transition yapmaz. Matching tracked token ve
untracked PID davranisi degismez. Credential ve child tracking
korunur. Fixture'da dogru token bilerek geri yuklenir ve stop
retry edilir; production operator repair API veya otomatik
identity recovery eklenmedi. Resource lease TTL purge ve native
process-tree custody bu degisikligin garantisi disindadir.

Kanit: Python 3.13.5, psutil 7.2.2, Linux.
Base dbea5f8: python -m unittest -v
tools.test_worker_identity_integration -> 1 PASS, 2 FAIL.
Candidate: python -m unittest -v tools.test_worker_identity_integration
tools.test_host_shutdown_retry tools.test_worker_shutdown
-> 16/16 PASS (0.185 s), 12 real direct subprocess invocations.
py_compile changed Python files 3/3 PASS.
New integration uses complete actual LocalProcessAdapter,
SqliteWorkerRepository, RuntimeSupervisorService and
WorkerIpcCredentialStore; real temporary SQLite DB, random
fixture credentials and Python sleep subprocess via actual launch.
Normal stop, conflicting durable token in graceful_stop/reconcile,
record/credential preservation and corrected-token retry verified.
Lease and inventory are mocks; no live GPU, IPC client or sandbox.
Existing tests contain fault-injection and mock collaborators.
Full source modules staged and Git blob verified; unused annotation
imports stubbed (lease, inventory, registry, sandbox and IPC client).
Tested candidate blobs:
05099c5a490479df45d8debf728ab922d7ef4698 (adapter),
616c011217165742836fac1166f0fe264096037c (new integration),
3aea2adb9849a45ff2cd5f987e317110f8d30396 (shutdown regression).
Actual full repo checkout git DNS blocked; cargo/rustc not on PATH.
Rust, Windows, full composition, full CI/security NOT RUN.
Pinned DevStandards v3.1.0 relevant core/architecture/security/
testing/git/scope/Rust and current Python profile reviewed.
No dependency/schema/workflow changes, Nova9/main/release unchanged.
OBSERVING retained.

## Strict worker IPC JSON and protocol contract

GOAL: Worker IPC wire ve registration parsing icin ambiguous
duplicate JSON members, non-finite numbers (including overflow)
ve non-integer protocol versions reddedilir. Shared strict
decoder nested object members dahil uygulanir. Outgoing JSON
allow_nan=False; decode/encode errors stable frame error olur.
Registration host string ve port exact int kontrolu, request/
response/registration version exact int kontrolu eklenir.
Valid wire format ve mevcut deadlines korunur. Legacy bearer
transport native peer attestation degildir. Credential store
JSON parsing, outbound duplicate keys after serialization,
registration size limits, process/sandbox custody and handler
error sanitization outside scope. OBSERVING ve execution deny
gate korunur.

Kanit: Python 3.13.5, psutil 7.2.2, Linux.
python -m unittest -v tools.test_worker_ipc_contract
base a510a8a: 6 test methods, failures=9, errors=4 (subcases).
Candidate 6/6 PASS (1.268 s), real loopback TCP server/client,
actual temporary credential store and registration, socketpair.
Only handler, malformed response generation and no-connect
assertion use mocks. Normal HELLO/heartbeat/shutdown, denied
goal.start, malformed request/response/registration and
non-finite outgoing payload verified. All six tests use
complete actual modules without import stubs. py_compile 4/4
PASS. Exact candidate blobs wire f34cb59310a8d190917525f2e5a8e3cdeda91ce1,
client dd75ceba80e052e644258531a97b087d18388a53,
server 3d7afc20038d7b2a9ba5a5dbc1f7639ca4a1983c,
test 7146dcc11f6d07483ead921d424c8c7e9c27f1d0;
unchanged credential 03beb21884a60f7b9613210aa6d8be402159ac6e
and contracts e7f29db0db8879c82c0ff0a5dfe004e2d84c1982.
Full checkout blocked by Git DNS; cargo not on PATH.
Full regression, bundled entrypoint/adapter integration,
Windows, Rust and CI/security NOT RUN. Pinned v3.1.0
core/architecture/security/testing/git/Rust and current
v3.6.0 Python profile reviewed. No dependency/schema/workflow
changes, Nova9/main/release unchanged.

## Worker IPC lifecycle response consistency

GOAL: Existing WorkerIpcClient basarili lifecycle response
sonucunu secilen registration ile karsilastirir. HELLO ve
HEARTBEAT worker_id/process_token, SHUTDOWN worker_id ve
exact boolean accepted=True gerektirir. Existing caller
expected token pre-connect kontrolu, remote error ve deadline
davranisi korunur. Wire format ve non-lifecycle RPC kontrati
degismez. Bu native peer authentication veya process exit
kaniti degildir; shutdown ACK sonrasinda mevcut process wait
halen gereklidir. OBSERVING ve execution deny korunur.

Kanit: Python 3.13.5 Linux, git blob dogrulamali tam IPC
modulleri ve gercek temporary credential store; import stub yok.
python -m unittest -v tools.test_worker_ipc_contract:
base 74ef072 11 test method, failures=8 (3 method/subcases),
3.259 s. Candidate 11/11 PASS (3.106 s), py_compile 2/2 PASS.
Gercek loopback request/response, fault-injected lifecycle
result, pre-connect mismatch, ayrica bir gercek Python child
process icinde actual WorkerIpcServer ile HELLO, HEARTBEAT,
goal.start denial, SHUTDOWN, exit code ve registration cleanup.
Child fixture bundled goal/plugin entrypoint veya production
LocalProcessAdapter degildir. Full repo checkout git DNS
blocked; cargo PATH uzerinde yok. Full regression/Windows/
Rust/native session/full CI/security NOT RUN.
Tested candidate blobs client
948a4417422d3caecacbfb68febca82bc25cc351, test
2155f4b67946fb0e47d4a2e24a2508e31d4bf46a.
Pinned v3.1.0 AGENTS/core/architecture/security/testing/git
and current v3.6.0 Python profile reviewed. No dependency/
schema/workflow, Nova9/main/release changes.

## Bundled worker lifecycle and tracked duplicate launch

GOAL: Existing canonical bundled commands, LocalProcessAdapter and
actual goal/plugin entrypoints together exercise HELLO, HEARTBEAT,
execution denial, graceful shutdown and credential cleanup.
Sequential duplicate launch on the same adapter is refused before
issuing credentials while a worker ID remains tracked, even when
its child already exited. Cleanup must complete before relaunch.
This prevents old tracked children from losing their current
credentials or deleting a newer registration during cleanup.
This is not a cross-process reservation, concurrent launch lock,
persistent generation guard or native peer attestation.
OBSERVING and execution denial remain unchanged.

Kanit: Linux Python 3.13.5, psutil 7.2.2, PyYAML 6.0.3.
Base 6d81341, python -m unittest -v
tools.test_bundled_worker_lifecycle: 2/4 PASS, 2 FAIL (6.822 s).
Candidate python -m unittest -v tools.test_bundled_worker_lifecycle
tools.test_worker_ipc_contract: 15/15 PASS (10.122 s).
Seven actual bundled child invocations plus one IPC fixture child
on candidate, real loopback IPC, isolated OS data root, actual
credential and context stores. Canonical commands ignore invalid
environment launch strings; two workers coexist, denied execution,
clean shutdown, duplicate refusal and relaunch after exit cleanup
verified. Full actual staged production sources verified by Git
blob, unused sandbox annotation imports stubbed; no sandbox,
Supervisor, SQLite or full composition in this test.
py_compile 2/2 PASS. Candidate blobs adapter
a681e44e2e183be81b4653e5ae1204108bfac3b7,
test f68d736b1a04a3fbce8459ce75f6cb06e4a41c07.
Full checkout Git DNS failure and missing cargo on PATH observed.
Rust, Windows, full regression and CI/security NOT RUN.
Pinned project DevStandards v3.1.0 and current Python profile
reviewed in preceding development checkpoints. No dependency,
schema, workflow, Nova9/main, merge or release changes.

## Local adapter lifecycle serialization

GOAL: Existing LocalProcessAdapter launch/status/terminate calls
serialize under one instance lifecycle lock. Sequential duplicate
launch check now also covers concurrent calls; credential issue,
child tracking and cleanup are inside the same critical section.
Launch queued during cleanup can proceed only after the previous
credential release and tracking removal. No new execution authority,
entrypoint, dependency or schema. Instance-wide lock deliberately
favors correctness over concurrent launch throughput; slow startup,
shutdown or IPC can delay unrelated lifecycle calls, and the caller's
lock wait is not included in the internal IPC deadline. No reentrant
adapter callbacks, multi-instance/process lock, durable reservation,
Supervisor transaction serialization or native custody guarantee.

Kanit: Python 3.13.5, psutil 7.2.2, PyYAML 6.0.3, Linux.
Base e141b29: two new concurrent test methods, 1 FAIL + 1 ERROR
(1.910 s). Candidate python -m unittest -v
tools.test_bundled_worker_lifecycle tools.test_worker_ipc_contract:
17/17 PASS (13.539 s), py_compile changed Python files 2/2 PASS.
Actual bundled goal/plugin processes, temporary credential/context
stores and loopback IPC; controlled thread events and fault injection
at credential issuance/release. Full 21 source/test Git blobs matched
(excluding two unused sandbox annotation stubs). No real sandbox,
Supervisor/SQLite composition, Windows, Rust or full CI/security
tests in this run. Full checkout DNS failed; cargo/rustc unavailable.
Pinned v3.1.0 core/architecture/security/testing/git/scope/Rust
and current Python profile checked. Nova9/main unchanged,
no merge/release; execution deny and OBSERVING preserved.

## Atomic observed heartbeat and resource lease renewal

GOAL: WorkerHeartbeatService.poll eski IPC reply'ini yeni
worker generation'a uygulamamali. RuntimeSupervisorService
heartbeat_for_snapshot original WorkerRecord ve timing callback
ile existing SQLite worker repository'yi kullanir. Canonical
runtime composition worker ve resource lease repository'lerini
ayni database_path ile kurar. BEGIN IMMEDIATE icinde full
snapshot equality, RUNNING/desired RUNNING, pid/token/revision,
aware clock (lock sonrasi), exact lease id/owner/device set ve
unexpired lease dogrulanir. Device olmayan worker icin lease
pointer ve lease row bulunmamali. Lease expiry kisaltilmaz;
worker heartbeat/update timestamp/revision ve varsa lease expiry
tek transaction icinde commit edilir. Storage update hatasi
ikisinin de rollback edilmesine yol acar. Stale veya inconsistent
snapshot -> None; poll bu kaydi refreshed saymaz ve process
terminate/release yapmaz. Reconciliation kendi mevcut akisinda
ayri kalir. Legacy heartbeat(worker_id) API korunur; unsupported
repository default fail-closed. TTL hesaplamasi ortak expiry_at
method'una alindi. OBSERVING ve execution deny degismez.
Bu degisiklik OS/GPU custody, native peer authentication,
legacy heartbeat callers veya tum lifecycle transaction'lari
icin global garanti degildir. Lease expiry purge ve reconciliation
politikalari degismez; bozuk lease/device durumu stale recovery'ye
kalabilir. Runtime DB schema ve bagimliliklar degismez.

Kanit: Python 3.13.5 Linux, psutil 7.2.2, PyYAML 6.0.3.
Base 98051f6 new tools.test_worker_heartbeat_transaction:
1 PASS, 4 FAIL, 1 ERROR (7.064s); candidate 6/6 PASS (8.409s).
Combined python -m unittest -v tools.test_worker_heartbeat_transaction
tools.test_bundled_worker_lifecycle tools.test_worker_ipc_contract:
23/23 PASS (24.058s). Changed Python files py_compile 6/6 PASS.
Actual complete Supervisor, WorkerHeartbeatService, ResourceLeaseService,
SqliteWorkerRepository, SqliteResourceLeaseRepository, LocalProcessAdapter,
IPC client/server/credential/context stores and bundled goal/plugin
entrypoints. Real SQLite schema and transactions, 8 real child launches
in six new tests, controlled clock and synthetic device IDs, inventory
mock, fault injection after actual heartbeat response and SQLite trigger.
Late reply after actual stop/relaunch, stop intent, expired/mismatched
lease, rollback and normal refresh/stop verified. 32 source/test/config
blob hashes verified in staged slice (two unused sandbox annotation
stubs excluded). No live GPU or sandbox. Full checkout Git DNS blocked;
cargo not on PATH. Full application composition, Rust, Windows,
full CI/security NOT RUN. Pinned v3.1.0 core/architecture/security/
testing/git and current v3.6.0 Python profile reviewed. Local worktree
UNKNOWN. No Nova9/main writes, workflow/schema/dependency change,
merge or release.

## Expired resource reservation retention

GOAL: Expired lease validity ile device reservation ayrilir.
SQLite purge, BEGIN IMMEDIATE icinde sadece daha yeni ve temiz
durable STOPPED/desired STOPPED owner kaydi (pid/token/lease
pointer yok; worker updated_at > lease issued_at) olan expired
lease'i siler. Active, starting, stopping, missing/inconsistent
owner ve eski stop kaydi korunur. Worker table yoksa purge
no-op. Existing UTC ISO timestamp storage convention kullanilir.
Scheduler'in mevcut leased_device_ids API'si expired ama hala
saklanan device row'larini da busy sayar; list_active ve validate
validity anlamini korur. Expired renew lease'i silmez.
Ayni worker icin farkli device set acquire, existing lease'i
silmek yerine RESOURCE_LEASE_BUSY verir. Explicit release
davranisi degismez; unknown owner icin manual/confirmed cleanup
gerekebilir. Bu tasarim availability yerine ihtiyatli retention
secer. Durable state native process exit kaniti degildir;
start/stop generation, explicit release, cross-process races,
physical GPU custody ve legacy renew concurrency halen ayri
cozulmelidir. No schema/dependency/workflow change.

Kanit: Python 3.13.5 Linux, python -m unittest -v
tools.test_resource_reservation_retention. Base 3ab2923:
1/7 PASS, 6 FAIL (0.142s). Candidate 7/7 PASS (0.130s).
py_compile 4/4 PASS. Actual full SQLite lease repository,
resource lease ABC, service, ID generator and clock copied
and base Git hashes verified. Minimal fixture runtime worker
table and copied ResourceLease/WorkerState/DesiredWorkerState
definitions, deterministic mocked clock; real SQLite lease
schema and transactions. Candidate source/test blobs
5bd76eb8db56ab1a48eb17c57028df0581022d07,
409f926bb27029753ad2ec0a2099ac33ae3903e7,
c54312d6685a8ff1ed8c5633d69d9db159b892f4,
a0a7af758534b6f4d4dcb4e4b49cfa913da12ac7.
Full worker repository, scheduler/host integration, OS child,
actual GPU, prior 23-test regression, Rust/Windows/full
CI/security NOT RUN in this turn. Git checkout DNS failure;
cargo/rustc absent. Pinned DevStandards and Python profile
reviewed in continuing task. Local user worktree UNKNOWN.
No Nova9/main writes, merge or release; OBSERVING retained.

## Atomic worker start intent and reservation

GOAL: Canonical Supervisor ensure_running must commit STARTING
and exclusive device reservation in one SQLite transaction before
launch. New WorkerRepository.begin_start fails closed for unsupported
storage. SQLite checks original worker snapshot, eligible state, no
existing identity or lease pointer, backoff and time; validates fresh
lease proposal (exact normalized device set and owner). Existing
reservation for the worker is not overwritten. Device conflict and
worker update failure roll back all inserted rows. Clock sampled
inside transaction; no OS call in transaction. ResourceLeaseService
propose_lease prepares without storage side effects. After launch,
RUNNING write failure attempts termination and retains STARTING and
reservation. Identityless STARTING cannot be cleared by ordinary
graceful_stop/reconcile (may require explicit verified recovery).
Existing launch exception _after_exit, legacy report_exit/release,
cross-process lifecycle coordination and native custody remain
unresolved; this is not atomic OS launch/exit or full recovery.
No new CLI, dependency/schema/workflow, Nova9/main/release writes.

Kanit: Local Python isolated fixture, python -m unittest -v test_atomic:
8/8 PASS (0.095s). Exact candidate begin_start method (4004 ASCII
characters, FNV-1a32 951037035, SHA256
32f167aa5da9b20481745012e32c8e4b776d1a05dca352440c9c0615dada9ab1)
executed against real SQLite transactions using minimal worker
schema/mapper/domain fixture. Three additional isolated tests of
exact candidate ensure_running method (2721 ASCII characters,
FNV-1a32 1358925704) with the same SQLite method, mocked process,
lease proposal, and save: 3/3 PASS (0.041s), including write failure
before launch and termination attempt on failed RUNNING write.
Local harness py_compile PASS. Not full source module validation,
not actual OS subprocess launch, not candidate repository suite.
Added production-module regression tools/test_worker_start_transaction.py
and adapted previous identity test to actual lease repository; these
are NOT RUN in current environment. Identityless STARTING stop/reconcile
guard, proposal service and complete integrated call path NOT RUN.
Full checkout Git DNS failure and cargo/rustc unavailable. Rust/Windows/
full CI/security NOT RUN. Pinned project standards core/architecture/
security/testing/git/scope and current Python profile reviewed.
Local user worktree UNKNOWN. OBSERVING and execution deny retained.

## Atomic graceful stop and exact reservation release

GOAL: Canonical RuntimeSupervisorService.graceful_stop writes
STOPPED and releases its exact device reservation in one SQLite
transaction, after the existing process status/termination path.
WorkerRepository.complete_stop defaults to unsupported. SQLite
checks full observed snapshot, allowed source state, complete
identity pair, exact stopped candidate and +1 revision; rejects
different owner lease pointer, never deletes by worker name alone.
If no lease row exists, final stop may proceed. Foreign keys
enabled in worker repository connections for device cascade.
Both deletes and worker write roll back together; stale snapshot
returns False. Same process-status/termination contract and
identityless STARTING guard retained. No OS call inside transaction.
Legacy _after_exit, report_exit, launch exception paths and native
custody not changed; no proof of cross-process lifecycle serialization.

Kanit: Python local isolated harness with real temporary SQLite,
minimal worker mapping/schema and actual candidate method text.
python -m unittest -v test_stop: 10/10 PASS (0.106s); exact method
3079 ASCII characters, FNV-1a32 1855292778, SHA256
4ebb03aa6e293d58a80c0d4a1472b5ed4421bc52ca14fe41b518ea979e256f2e.
Four additional selected unittest methods in test_supervisor:
4/4 PASS (0.057s). Exact graceful_stop 2662 ASCII characters,
FNV-1a32 1198267062, SHA256
f7e5b63697df6d4ab548c116e1c2be8d63d7a165db69cfafd31b5d2bdc599929.
Includes one real child with mock process adapter, STOPPED write
failure and retry without second termination, unknown status,
conflicting registered reservation and identityless STARTING.
Harness py_compile 2/2 PASS. Not full production modules or
actual adapter test. Full repository regression extended and prior
stop/identity/host fixtures updated, NOT RUN. Production connection
foreign-key change not tested in complete repository. Previous
atomic start full test suite also NOT RUN. Git clone DNS failed,
raw source download unavailable, cargo/rustc not on PATH.
Pinned standards and Python profile reviewed. No schema/dependency/
workflow, Nova9/main writes, merge or release; OBSERVING retained.

## Atomic exit recovery and launch uncertainty

GOAL: RuntimeSupervisorService._after_exit no longer releases
a reservation before committing the recovery state. Repository
complete_exit atomically checks exact original snapshot, +1
revision, allowed terminal/restart state, identity and matching
reservation pointer; updates restart window/count, backoff and
exit diagnostics, and deletes exact reservation with device cascade.
Ordinary recovery requires recorded process status no longer running;
status errors and missing identity retain reservation. Legacy
report_exit still accepts worker_id/exit_code but now checks current
recorded process status; not a native generation-bound exit event.
Pre-spawn ProcessLaunchRejected is a ValueError subtype; LocalProcessAdapter
uses it for unknown launcher profile, missing command and empty
command before credential issuance or process creation. Duplicate
tracked worker and other failures are not classified as rejected.
Only explicitly rejected STARTING attempts may recover without
identity. Other launch exceptions retain durable STARTING and
reservation for verified recovery rather than assume cleanup.
This deliberately favors retention over automatic retry; post-spawn
cleanup/custody and operator recovery of identityless STARTING remain
unresolved. No changes to observation/execution admission, schema,
dependencies, workflow, Nova9/main or release.

Kanit: Python 3.13.5 Linux isolated local harness, real temporary
SQLite minimal worker schema/mapper/domain fixture, existing exact
begin_start method and three exact candidate methods.
python -m unittest -v test_exit -> 14/14 PASS (0.242s).
Harness py_compile PASS. Cases: backoff, quarantine, no restart,
restart window reset, stale/concurrent snapshot, lease conflict,
invalid transition, SQL rollback/retry, live/unknown process,
explicit stop intent, pre-spawn rejection vs uncertain failure.
One real child subprocess via mocked process status adapter;
other collaborators and clock mocked. Candidate method text
length/FNV-1a32: complete_exit 4481/1686753897,
_after_exit 3574/3034307747, ensure_running 2771/1794351414.
Full source regression cases added but NOT RUN, actual adapter
classification and full composition NOT RUN. Previous full atomic
start/stop suites still NOT RUN. Git checkout DNS blocked; raw source
unavailable; cargo/rustc not on PATH. Windows/Rust/full CI/security
NOT RUN. Pinned project standards and current Python profile reviewed.
User local worktree UNKNOWN. OBSERVING retained.

## Scoped native bundled observation driver

GOAL: Existing canonical nova10 run preflight uses the fixed bundled
worker launcher and caller-driven challenged pipe session together.
drive_bundled_worker_session owns path resolution, entropy, key,
spawn, proof and finalization; exposes only a borrowed diagnostic
session after successful proof. Existing observe_bundled_worker
delegates to this driver with its original pulse loop, preserving
preflight behavior and error/cleanup evidence. No alternate CLI or
normal RPC admission. The trusted caller can tick and pulse between
host operations within the existing lifetime/idle/pulse budgets.
Returning early yields incomplete observation; stored pulse/tick
failure is preserved. Callback panic uses existing best-effort Drop
cleanup, not an explicit success verdict. Caller must drive time;
there is no independent timeout while callback is running. The
registry remains borrowed for session lifetime. Added regression
cases use fixed launcher for both bundled entrypoints, success,
early return, exhausted budget, invalid input callback denial and
interleaved goal/plugin diagnostics with separate scoped registries.
Canonical preflight remains sequential; the interleave test is not
production concurrent scheduling or persistent worker authentication.

Kanit: Base 2149d67 exact 13 Python source/test blobs rechecked,
python -m unittest -q tools.test_worker_start_transaction
tools.test_resource_reservation_retention -> 27/27 PASS (1.087s).
This confirms unchanged Python lifecycle scope only. New Rust
implementation and tests reviewed against existing public signatures,
not compiled or executed: cargo/rustc unavailable, Git checkout DNS
blocked. Existing feature CI already selects python_proof ignored
tests; no workflow or dependency change. Rust fmt/clippy/build,
new native diagnostic tests, normal RPC/native peer admission,
full app integration and Windows/full CI/security NOT RUN.
No production execution grant, Nova9/main changes, merge or release.

## Independent owned native diagnostic sessions

GOAL: Move the verified child into its observation session and
release the single-use proof registry borrow once proof is consumed.
ProcessProofAttempt separates registry and child lifetimes; private
ProofChild supports original borrowed fixture children and owned
bundled children. Verified ProcessObservation stores only custody,
original snapshot and integrity. No key or original OS handle
is returned separately. Existing borrowed proof API remains
behaviorally intended to be compatible; explicit type annotations
of ProcessProofAttempt now require two lifetimes. An owned
proof-only verdict drops its child. The existing fixed bundled
launcher uses begin_owned and open_bundled_worker_session, with
typed setup vs proof-cleanup errors. The scoped driver and one-shot
preflight delegate to the owned session, preserving their result
contracts. Session lifetime remains bounded by existing timers and
pulse budget, not by the Rust static lifetime. Host drives tick.
No normal RPC admission, execution, independent timeout monitor,
descendant custody or production host lifecycle integration.
The existing CLI remains the only product entrypoint.

Kanit: Source review of current proof registry, process identity,
owned child, fixed launcher and existing call sites. Added ignored
feature-CI regression for two fixed bundled children sharing one
registry with independent interleaved pulses and explicit cleanup;
also checks incomplete session cleanup does not stop its peer.
Existing bounded callback tests retained. Rust fmt/clippy/build
and new native tests NOT RUN: no cargo/rustc in current environment,
Git checkout DNS unavailable. No Python source change; previous
27/27 Python regression at 2149d67 is historical, not rerun here.
No schema/dependency/workflow changes, Nova9/main writes,
merge or release. OBSERVING and execution denial unchanged.


## Host-owned bounded diagnostic session set

GOAL: The existing native startup preflight delegates session custody
to BundledWorkerSessions, with one fixed slot for Goal and Plugin,
one shared proof registry and no duplicate attempt within the scope.
Open, tick, pulse and finish operate on the selected worker only;
finish_all independently reports both retained child/reader outcomes.
A completed or failed attempt cannot be replaced within the scope,
even if cleanup was uncertain. A new scope is not a cross-process
reservation or proof of previous cleanup. The canonical preflight
remains sequential, with the same three pulses and fail-closed
checks; the session set also allows the trusted host to interleave
bounded diagnostic children. No alternative CLI, persistent host
timer, normal worker RPC binding or production task admission.

Kanit: Source review at b9a136e; new unit and ignored feature-CI
integration tests cover missing slots, duplicate/failed attempts,
interleaving, incomplete peer cleanup, completed scope and canonical
preflight. Rust fmt/build/clippy/tests NOT RUN: cargo/rustc absent
from PATH and Git checkout DNS blocked. Existing prior Python
27/27 results are historical and not rerun; no Python changes.
Full application, Windows, CI/security NOT RUN. No dependency,
schema/workflow, Nova9/main writes, merge or release.
OBSERVING and execution denial remain unchanged.


## Failed normal worker startup custody

GOAL: LocalProcessAdapter retains a worker-keyed pending launch record
before credential issue and stores the original Popen object immediately
after spawn returns. Startup exceptions attempt direct-child cleanup and
credential revocation; failure of either retains the record and prevents
duplicate launch before credential issuance. The existing lifecycle lock
serializes explicit cleanup retries. Successful startup transfers custody
to the established tracked-worker maps. The existing supervisor stop path
attempts known local failed-start cleanup for identityless STARTING but
still rejects durable stop and preserves the reservation. No missing
record, successful cleanup retry or absent child is treated as durable
generation-bound exit proof. Popen interruption before handle return,
descendant custody, cross-instance/process recovery, and RUNNING-write
failure recovery remain separate issues. No task admission or native RPC
binding; OBSERVING unchanged.

Kanit: Python 3.13.5 Linux / psutil 7.2.2 isolated harness ran 5/5
unittest cases (0.010s) with exact candidate _launch,
retry_failed_launch_cleanup and _cleanup_pending_launch methods,
4471 chars/FNV-1a32 1358685283. Real sleep subprocesses, mocked
handshake, credential store and cleanup implementation, minimal domain
fixtures. Actual production adapter/repository/supervisor integration,
new committed regression module, Windows and Rust build/CI/security NOT
RUN. Cargo/rustc absent from PATH; Git checkout DNS unavailable.
Historical 27/27 Python suite not rerun. No dependency/schema/workflow
changes, Nova9/main writes, merge or release.


## Exact start snapshot custody

GOAL: Bind the existing normal worker startup/cleanup path to the
exact durable STARTING WorkerRecord. RuntimeSupervisorService passes
the committed snapshot via ProcessAdapter.launch_for_start. The
base adapter preserves legacy launch semantics but cannot confirm
bound cleanup. LocalProcessAdapter retains the immutable snapshot
in a pending record with the original process handle and spawn flag.
Bound retries require full equality; legacy worker-id-only retries
cannot touch bound records and bound requests cannot touch legacy
records. Invalid start state, partial identity and invalid revision
are rejected. A Popen call without a returned handle remains unknown:
credentials are revoked where possible, pending custody is retained,
and replacement is blocked. This conservatively includes ordinary
spawn errors until a qualified recovery mechanism is implemented.
Existing identityless STARTING stop attempts only exact matching
cleanup and still retains durable reservation, even on success.
No persistent receipt, cross-process custody, descendant guarantee
or RUNNING-write-failure recovery; no change to RPC/task admission.

Kanit: Isolated Python 3.13.5 Linux harness, 7/7 unittest PASS
(0.011s), py_compile PASS. Exact candidate methods (length/FNV-1a32):
launch_for_start 690/3881009222,
retry_failed_launch_cleanup 331/2685924926,
retry_failed_start_cleanup 556/3987916665,
_cleanup_pending_launch 947/1346260091.
Three real sleep subprocesses; minimal snapshot fixture, mocked
launch, credential release and process tree cleanup. Tests cover
exact binding, invalid states, stale and legacy denial, unknown
handle, credential retry and live child retention. Full production
launch/stop/repository and new committed regression cases NOT RUN.
Cargo/rustc absent from PATH; Git checkout DNS blocked.
Rust/Windows/full CI/security NOT RUN. Previous 27/27 historical
Python results not rerun. No dependency/schema/workflow changes,
Nova9/main writes, merge or release. OBSERVING unchanged.


## Restart-safe unresolved worker recovery

GOAL: Preserve durable STARTING intents after host restart without
automatically adopting a process based on saved PID or liveness.
The ordinary supervisor reconciliation no longer upgrades STARTING
to RUNNING or probes/stops these unresolved records. Explicit stop
continues to use the existing matching local cleanup contract.
Identityless RUNNING or lease-bearing stop records cannot finalize
a stop; the SQLite stop transaction also rejects a reservation
pointer without identity and malformed nonempty process identity.
Clean identityless stop without a lease remains supported.
The existing read-only health graph distinguishes unresolved
STARTING, structurally invalid active identity and runtime
degradation; no new entrypoint, no process ownership claim.
A valid-looking PID/token is not native custody evidence. Legacy
STARTING with an identity now requires explicit verified recovery;
automatic adoption was intentionally disabled. CPU-only identityless
STOPPING without a lease remains a legacy ambiguity. No persistent
native receipt, cross-process cleanup, or execution admission.

Kanit: Local Python 3.13.5 / Linux isolated harness: 8/8 unittest
PASS (0.058s), py_compile PASS. Exact complete_stop and
_worker_health method texts (length/FNV-1a32 3156/663529768 and
1635/1626152176) tested with real temporary SQLite minimal tables,
minimal domain fixture and health constants. Tests cover invalid
identity, identityless reserved stop, valid stop, clean CPU stop and
health classification. No complete production repository, supervisor
reconciliation, full health graph, or committed regression execution.
Added three production-module regression cases for reopened state,
stop reservation and health graph; NOT RUN. Git checkout DNS failed;
cargo/rustc absent from PATH. Full Windows/Rust/CI/security NOT RUN.
Previous Python results not rerun. No dependency/schema/workflow,
Nova9/main changes, merge or release; OBSERVING unchanged.


## Durable returned process identity and final reservation gate

GOAL: Preserve the returned normal worker identity before final
RUNNING transition, and atomically validate the exact reservation
at finalization time. The canonical supervisor writes the PID/token
into STARTING using the existing revision CAS, then calls the
repository complete_start transaction. The final write checks the
full snapshot, state, process identity shape, current clock, exact
lease ownership, expiry and device set; CPU-only starts must have
no reservation. It does not re-adopt STARTING on restart. A failed
final write attempts termination and retains the recorded identity
and reservation. This adds one durable revision to successful
startup, without schema or dependency changes. No new CLI,
execution grant or native proof. The normal adapter identity is
not a native cryptographic receipt; the crash window before the
identity write, cross-process custody and descendant ownership
remain unresolved. Finalization tests use the trusted repository
boundary; storage alone does not prove OS process liveness.

Kanit: Isolated Linux Python harness, real temporary SQLite with
minimal schema and domain mapping, 8/8 unittest PASS (0.079s).
Exact complete_start block (including annotations) 3391 chars,
FNV-1a32 2351646958. Success/replay, expiry, stale snapshot,
wrong device set, missing lease, CPU-only, invalid identity and
trigger rollback tested. Full production repository/service and
three added integration cases NOT RUN; Git checkout DNS blocked.
Cargo/rustc absent from PATH; Rust/Windows/full CI/security NOT
RUN. Existing historical tests not rerun. OBSERVING unchanged;
no Nova9/main writes, merge or release.


## Normal IPC target instance binding

GOAL: The existing local startup handshake validates registration
PID/creation-time and launcher relationship before the client connects
and transmits its bearer credential. The same checks after HELLO remain.
Normal requests carry the registration process token, and the bundled
observation-only server requires the token to match its own process
instance before dispatch (including SHUTDOWN). Legacy internal server
mode accepts an omitted token but rejects an explicitly wrong one.
SHUTDOWN replies now include the process token and the client validates
it along with worker ID and acceptance. Raw observation test clients
were updated. Old normal RPC peers without the target field are
intentionally incompatible; update bundled host and workers together.

Risk boundary: this rejects inconsistent target identities but does
not prove TCP listener ownership, prevent a forged registration with
a matching token, remove all check/connect races, or provide native
cryptographic admission. The existing Python bearer credential and
launcher/descendant model remain; native proof children are still
diagnostic only. OBSERVING and execution deny are unchanged. No new
entrypoint, dependencies, schema or workflow changes.

Kanit: Python 3.13.5 isolated unittest harness ran 7/7 PASS
(0.001s), exact candidate _validate_request method (1187 chars,
FNV-1a32 2816259953) with minimal field/server fixtures.
Covers current, missing/stale/malformed target, auth/protocol order,
and legacy omitted/incorrect target. New real loopback/client and
startup-guard regression cases added but NOT RUN. Updated one older
spawn failure test to match the existing conservative unknown-custody
contract. Full checkout blocked by Git DNS; cargo/rustc absent.
Full application, Rust, Windows and CI/security NOT RUN; historical
test results not rerun. No Nova9/main writes, merge or release.


## Normal worker TCP socket owner check

GOAL: Before sending any credential or request bytes on a normal
worker connection, require OS-observed ownership of the accepted
TCP socket by the selected PID/creation-time instance. Reuse the
existing psutil dependency and the existing request deadline; do
not introduce a second transport, CLI or Rust/Python bridge.
WorkerIpcClient now requires the exact reverse local/remote
loopback tuple, address family, stream type and established state
in that process's TCP connection table. It rechecks the process
instance using a fresh OS lookup and repeats any startup registration
guard before writing the request. Missing, stale or inaccessible
ownership fails closed; a wrong listener receives no request bytes.
No wire, dependency, schema, workflow or authority change.

Sinirlar: This is an OS observation using psutil, not a native
process-handle or cryptographic peer proof. OS table scans may
take longer than the deadline; the deadline is checked again
before send. Socket transfer, same-user compromise, privileged
interference and check/use races are not eliminated. Windows
socket-table visibility, permissions and request latency require
qualification. No execution admission, durable native receipt or
descendant custody; OBSERVING remains unchanged. The future native
host must bind real worker execution to its own process and channel.

Kanit: Linux Python 3.13.5 / psutil 7.2.2, staged exact modules;
python -m unittest -v tools.test_worker_socket_identity: 10/10
PASS (1.768s), no skips; py_compile on three changed/new Python
modules PASS. Real IPv4/IPv6 sockets, real child processes,
actual WorkerIpcClient, credential store and wire code; fixture
TCP responder. Wrong-owner and changed-guard listeners received
zero bytes. OS denial fault injected. Exact staged Git blob IDs:
worker_socket_identity.py f5ad22b8e08cea778e1c85d8ad7b44c6fda6d6e1;
test_worker_socket_identity.py f4d9666e01e8b2efc7055d43d0073c369f8f92e7;
worker_ipc_client.py 1f4b190ef5aa193ed42160cd03e1e0e5fe39176c.
Unchanged wire, credential store and contracts matched remote
blob IDs. Full repo checkout unavailable (Git DNS), Rust toolchain
absent. Bundled worker/server integration, previous test suite,
Windows, Rust and full CI/security NOT RUN. No Nova9/main
writes, merge or release.


## Native host-to-worker challenge authentication

GOAL: Extend the existing original-pipe diagnostic session with
direction-specific host challenge integrity, without enabling
normal RPC execution. Rust derives a separate zeroizing host
challenge key from the verified bootstrap transcript. The
bounded challenged session sends a fixed 64-byte nonce + HMAC
packet, bound to protocol version, session and next sequence.
Python verifies it before emitting the existing authenticated
heartbeat reply. Rust allows one outstanding challenge, verifies
the exact nonce response and clears both keys on terminal error
or close. Invalid/unsigned/truncated challenges, replay and
cross-session messages cannot renew a challenged observation.
The unchallenged synthetic integrity fixture remains unchanged;
it is not a fallback in the bundled challenged path. Existing
diagnostic argument, deadlines, budget and direct-child cleanup
remain. Old diagnostic worker/host pairs with 32-byte unsigned
challenges are intentionally incompatible; ship matched versions.

Sinirlar: Shared bootstrap key is still sent on original private
pipes. This does not establish independent host identity, protect
against same-user compromise, guarantee descendant containment,
bind the normal TCP RPC peer or grant action authority. No actual
task execution, model/provider access or native durable receipt.
No second transport or CLI. OBSERVING and default-deny unchanged.

Kanit: Linux Python 3.13.5, staged actual goal_worker.py and
plugin_worker.py plus changed probe/test sources.
python -m unittest -v tools.test_native_worker_pipe: 7/7 PASS
(0.306s), 14 real entrypoint subprocess cases, fragmented IO,
bad MAC/key/context/sequence, replay, zero nonce, unsigned and
truncated packets, 32-pulse budget. py_compile two changed
Python files PASS. Git blob IDs:
probe 743ef62382a46b6e7e4d3debbb2632cda56e47e4;
test 156822bbfe90b18c8d87758d1a3164bfb5f2d8b5;
goal a33e2b9981dedbbd0d4591dae6a9be60be23246b;
plugin 4b105f124673d0930b20b746a476177c25fdf95d.
Four Rust unit tests added including independent Python HMAC
vector, NOT RUN. Cargo/rustc unavailable; Git checkout DNS
blocked. Rust/Python cross-language verification, fmt, clippy,
Windows, full CI/security and prior regressions NOT RUN.
No new dependency/schema/workflow, Nova9/main writes, merge
or release.


## Native action-authority assignment correlation

GOAL: Extend the existing read-only action-authority query with the
current goal assignment, worker state, claim owner and linked resource
and scheduler reservation. Use the same SQLite read transaction for
both action/envelope and assignment projections. A bounded query returns
zero, one or two rows (two means ambiguous, including duplicate linked
rows); no arbitrary selection. Python projects non-secret link equality
and identity-presence facts, never exports process or lease tokens.
Rust evaluates assignment expiry, goal/worker state, matching envelope,
reservation expiry, scheduler handoff and claim ownership for CLAIMED
or IN_FLIGHT actions. Output adds assignment_observation and always
keeps execution_enabled=false. No new entrypoint, effect, claim,
credential access, schema or dependency. N10AS3 replaces N10AS2:
host and snapshot exporter must be updated together. Requires the
existing initialized runtime/assignment/scheduler/lease tables.

Sinirlar: Consistent is a read-only durable-link observation, not
native custody, an authenticated worker session, lease renewal,
or execution permission. Link equality and process identity shape
are projected by trusted Python storage; live OS identity, device
set, plan/action payload integrity, admission transaction and
effect fencing are not established by this diagnostic. Actual task
execution remains disabled.

Kanit: Linux Python 3.13.5, real temporary SQLite minimal tables,
8/8 isolated SQL tests PASS (0.162s). Exact _ASSIGNMENT_SELECT
885 chars, SHA-256 83ec83fb2be8f03d4ec68274773dbb2ae7457f19bf48d9318ffa228fa2519690.
Normal join, wrong scheduler/lease worker, lease mismatch, missing
worker, terminal assignment, duplicate active rows and CPU-only
covered. Full production snapshot/export and CLI integration NOT RUN.
Two native unit tests added, NOT RUN; cargo/rustc unavailable and
Git checkout DNS failed. Windows, Rust compilation, format/lint,
full CI/security and earlier regressions NOT RUN. No Nova9/main
writes, merge or release. OBSERVING unchanged.


## Transaction-bound active plan check

GOAL: Connect the existing guarded action ledger transition and final
pre-adapter read to the current unique ACTIVE execution plan, not only
the earlier plan read in the goal worker. A shared read-only SQLite
helper requires the persisted action's goal, envelope, sequence,
capability, resource, risk, plugin, operation, exact payload text and
delivery mode to match the active plan step. Missing or ambiguous
plans, missing steps and mismatches reject guarded claim/IN_FLIGHT
updates and the final pre-adapter check. The helper uses the caller's
transaction, neither writes nor commits. Existing legacy unguarded
internal methods are unchanged; no execution path is newly enabled.

The existing Rust action-authority query receives the same plan
observation in the same SQLite read snapshot. N10AS4 replaces N10AS3,
and only fixed native-allowlisted observation strings are printed.
No payload or token export, new CLI, dependency, schema or workflow.
Host and exporter must be updated together. The result remains
execution_enabled=false; this does not issue a native grant or fence
the external effect after the last read. It checks exact current
step content, not a pinned plan revision when content is identical.
Live native session custody and the actual dispatch connection
remain unresolved; observation-only bundled startup is unchanged.

Kanit: Python 3.13.5, actual staged helper and new regression module:
python -m unittest -v tools.test_active_plan_action_check: 10/10
PASS (0.071s), including seven individually changed execution fields,
replacement, missing/ambiguous plan, and concurrent WAL reader/writer
snapshot. Minimal real temporary SQLite schema. py_compile of those
two files PASS. Exact Git blobs helper
acabcb75ed1d87b0742f7006b20942d754f23bc8 and test
1b2b5f1225ee6b2a5e66e9b239628d0294598433. Full ledger transaction,
production snapshot/export/CLI, Rust compilation/fmt/clippy, Windows,
previous suite and full CI/security NOT RUN. Cargo/rustc unavailable;
Git checkout DNS failed. No Nova9/main writes, merge or release.


## Native-owned canonical observation application

GOAL: Keep the native host alive during the actual application
lifecycle instead of replacing it with Python after preflight.
The existing experimental-auth run/run --once branch retains
the original direct Child and an empty stdin lifetime pipe, and
waits for the child's foreground exit. The normal non-native
Unix exec and read-only operator/config paths are unchanged.
The existing nova9.py observation entrypoint receives one internal
lifecycle marker; it starts a daemon watcher on the pipe and shares
the stop event with the existing observation shutdown path.
EOF, unexpected data or read error requests stop; non-pipe input
is rejected. The pipe never carries commands, credentials or a
grant. Early stop skips runtime startup where possible. Stdout
readiness/status and the existing observation-only control plane
remain unchanged. No public CLI command, dependency, schema,
workflow or alternative execution path added.

Sinirlar: This retains the application process, not authenticated
normal Goal/Plugin worker sessions. A cooperative stop request
is not guaranteed termination, descendant containment, signal
forwarding, a bounded shutdown or proof of native authority.
An inherited/duplicated writer can delay EOF; a hung child cannot
be guaranteed to stop. The existing opt-in diagnostic is still a
separate preflight. Rust stays in the foreground until child exit;
a forced host termination cannot itself report child cleanup.
Windows pipe type detection and console signal behavior need
qualification. Execution remains disabled.

Kanit: Linux Python 3.13.5, python -m unittest -v
tools.test_native_host_lifetime: 6/6 PASS (2.191s), real pipes,
real child EOF and actual synthetic parent process termination;
read error injected, non-pipe input rejected. py_compile on
the two staged helper/test files PASS. Exact Git blob IDs:
tools/native_host_lifetime.py 25953f1e7e8887953acb226fe013c460c7782257;
tools/test_native_host_lifetime.py f773a35df97c519d64f8d666594f4a668b178f52.
The existing ignored CLI integration fixture now checks that
the lifetime pipe remains open in the Python application
during run and run --once; NOT RUN. No real runtime composition,
Rust build/fmt/clippy, full regression, Windows or CI/security
test run. Cargo/rustc unavailable; Git checkout DNS failed.
No Nova9 repository or main writes, merge or release.


## Bundled worker parent lifetime chain

GOAL: Extend the existing cooperative native application lifetime
chain to ordinary bundled Goal and Plugin observation workers.
The existing LocalProcessAdapter retains each worker's empty stdin
pipe with its Popen and sets the internal lifetime mode only for
bundled commands. Legacy launchers retain DEVNULL and cannot inherit
the internal marker accidentally. Both normal entrypoints reuse
the existing lifetime watcher; pipe loss or unexpected bytes request
the existing TCP server shutdown, with registration cleanup.
The adapter closes its writer only after confirmed launcher exit
and preserves existing credential cleanup and ownership tracking.
Normal authenticated shutdown is unchanged. The diagnostic entrypoint
still returns before normal runtime imports; no execution grant,
new public CLI, transport, dependency, schema or workflow.

Sinirlar: The Python adapter remains the direct worker owner; the
Rust host owns the application in experimental mode, not the worker
handles. This is a cooperative lifetime chain, not native worker
admission, OS containment, authenticated proof or guaranteed
shutdown. Wrapper stdin forwarding, inherited pipe writers,
hung processes, cross-instance credential cleanup and Windows
pipe semantics require qualification. No runtime mode now starts
workers automatically; OBSERVING and default deny remain unchanged.
The normal bundled commands now require matching updated entrypoints.

Kanit: Python 3.13.5, staged exact helper and test:
python -m unittest -v tools.test_worker_lifetime_watch: 4/4 PASS
(0.051s), real pipe EOF, unexpected bytes, invalid/absent mode.
py_compile on these two files PASS. Helper blob
f131d6436f0099740a067f211f3a4871b32cba0c and test blob
cc492235517bf0706905912f40251931bc6d5bd3. Added two
integration tests covering both actual entrypoints and adapter
cleanup, NOT RUN. Full repo checkout unavailable (Git DNS),
cargo/rustc unavailable; complete app/worker integration,
Windows, Rust and full CI/security NOT RUN. No Nova9/main
writes, merge or release.


## Native direct custody for ordinary bundled observation workers

GOAL: Use the already-selected native executable as a fixed internal
child launcher for the existing LocalProcessAdapter in experimental
native observation mode. Rust supplies its own executable path to
the Python application; the existing composition root selects fixed
Goal/Plugin command vectors. The internal child role resolves only the
bundled script and selected absolute interpreter. Rust owns the actual
worker Child, preserves its existing environment and TCP registration
contract, and relays parent loss over a separate empty lifetime pipe.
The host closes the worker pipe on EOF, unexpected input or monitor
failure; after five seconds it attempts direct-child termination and
reap, with typed error and cleanup outcome. The normal child exit
is reaped without waiting for the parent pipe to close.
Non-native commands remain unchanged; invalid native selection has no
Python fallback. No new public product entrypoint, external API,
credential format, dependency, schema or workflow.

Sinirlar: The main native host still owns the Python application;
each worker has a separate Rust launcher owning its direct child,
not one centralized native process registry. The Python adapter
continues its existing launcher/descendant and TCP identity checks.
The internal role and inherited environment are not authentication
or authority; the normal worker remains observation-only and no
automatic worker launch or dispatch is added. Sandbox wrapper
compatibility, Windows console/pipe behavior, forced launcher loss,
descendant containment and real TCP lifecycle must be qualified.
The grace limit is not a guarantee of OS call or descendant latency.
The single parent reader may remain blocked until the internal
launcher process exits. No execution grant or release.

Kanit: Python 3.13.5, actual staged bundled_worker_commands.py,
test_native_worker_commands.py and unchanged application_paths.py:
python -m unittest -v tools.test_native_worker_commands: 6/6 PASS
(0.009s); py_compile on changed command/test modules PASS.
Tested Git blobs 345398b5b9599206e0351a43588f670f992b7f1b
and 91000f602d4f1aecf96b4a559d7bc145e201b2f3; unchanged
application_paths.py 851bbd9afee9e022f4a2f386954d744ff9d3f938.
Added native CLI tests for unknown profile and real synthetic
child parent-EOF relay; NOT RUN. Rust toolchain missing and Git
checkout DNS unavailable. Full native composition, worker TCP
integration, Windows, Rust build/fmt/clippy, full CI/security
and prior suite NOT RUN. No Nova9/main writes, merge or release.


## Native launcher custody-aware cleanup

GOAL: Align the real LocalProcessAdapter startup/stop boundaries
with the native worker owner introduced in the preceding checkpoint.
Explicit native supervision is selected by the existing composition
root. The normal worker HELLO must belong to a direct child of the
retained native launcher, with matching OS process-instance token;
the launcher itself and arbitrary descendants are not accepted.
The internal launcher exit contract reserves 0 and 70 for a reaped
direct child (successful or failed respectively); 70 also covers
supervision errors with confirmed direct-child cleanup. Other
exit codes, missing pipe, wait failure or timeout remain uncertain.
Native stop and failed-start cleanup close the original lifetime
pipe and wait up to 12 seconds for that contract, rather than
signaling the launcher or its descendants from Python. Tracked
cleanup additionally checks that the worker instance is no longer
running before releasing its credential and forgetting custody.
A live worker with an exited launcher is uncertain. An untracked
native stop cannot fall back to PID-based signals. Non-native
launch and cleanup paths retain their previous behavior.
Native mode rejects a changed sandbox command vector before spawn;
wrapper exit semantics are not qualified. No new public CLI,
dependency, schema or workflow; observation-only remains in effect.

Sinirlar: The exit contract relies on the trusted original native
launcher process and matching binary/source versions; no durable
receipt, authenticated live session, independent OS containment
or native task admission. Native cleanup uses its own fixed
12-second wait budget, not the legacy RPC grace setting. Unknown
custody can leave a tracked or STARTING record unresolved until
operator recovery; existing failed-start credential revocation
is preserved. A restarted adapter cannot recover the original
native handles from the database. Untracked status remains an
OS observation, not a durable cleanup receipt. Windows, actual
native worker parent/child topology and sandbox integration
remain unqualified. No execution enabled.

Kanit: Linux Python 3.13.5, actual staged native_worker_custody.py
and test_native_worker_custody.py: python -m unittest -v
tools.test_native_worker_custody: 6/6 PASS (3.735s). Real synthetic
subprocess exit codes, repeated cleanup, process identity, timeout
and access-denied fault cases; py_compile both files PASS.
Tested Git blob IDs ba5c5ed5db15b4670defc1117eba0f23f5717856
and 7b4af66eb108078a9575af353e3ddbf1b6ce458f.
Three adapter regression cases and one native CLI case added,
NOT RUN. Actual Rust binary/worker integration, full adapter
tests, Windows, Rust build/fmt/clippy and full CI/security NOT RUN.
Cargo/rustc unavailable and Git checkout DNS blocked.
No Nova9/main writes, merge or release.


## Native observation continuity at start and heartbeat

GOAL: Keep the current original native launcher and direct worker
relationship in the actual durable startup and heartbeat paths.
The existing native peer check now also requires a live launcher
and an open retained lifetime writer, both before and after the
OS worker check. LocalProcessAdapter requires the tracked worker
id, PID/token and original launcher under its lifecycle lock.
Native RUNNING status rejects live but detached/stopping workers.
The supervisor rechecks the observation before final STARTING to
RUNNING, before returning an existing RUNNING worker, and before
heartbeat renewal. The heartbeat service checks before connection,
through the existing registration guard before credential send,
and after the reply before the existing SQLite CAS renewal.
A negative observation never proves process exit. Legacy adapters
retain their existing contract. No execution grant, new CLI,
schema, dependency or workflow.

Sinirlar: Current custody is an in-process OS observation, not
authenticated native admission, a durable receipt or atomic
cross-OS/SQLite effect fence. The pipe's open writer does not prove
that its reader is alive. Race windows remain; existing snapshot
CAS is preserved. Untracked restart cleanup and independent
native session authorization are still unresolved. Native check
exceptions propagate at the supervisor; the heartbeat polling
path ignores pre/post-IPC observation failures. No new dispatch
or worker startup is enabled by OBSERVING.

Kanit: Linux Python 3.13.5, actual staged native_worker_custody.py
and test_native_worker_current.py, 6/6 unittest PASS (6.601s),
py_compile both PASS. Real synthetic launcher/direct child, closed
writer, wrong instance, launcher-as-peer, injected exit race and
access denial. Tested blobs:
68f8570d578852c644e0e49be5850502e9f8f409 and
71dcad6692c5dbb67d41f1f1525e910b57cc1b4f.
Two full heartbeat/SQLite regression cases added and the existing
native startup test adjusted; NOT RUN. Full integration, Rust
build/fmt/clippy, Windows, prior regression suites and CI/security
NOT RUN. No Nova9/main writes, merge or release.


## Durable native observation generation

GOAL: Correlate the original locally tracked native observation
with the existing SQLite start and heartbeat transitions. The
adapter assigns a random UUID4 observation ID per native launch;
it is not a credential or a Rust-issued proof. The supervisor
requires a current local ID before finalizing native startup.
The existing complete_start transaction stores the latest worker
ID, PID, process token, start revision and observation ID together
with RUNNING. The additive table is initialized idempotently.
Heartbeat renewal checks that exact record inside the existing
SQLite write transaction before changing worker or resource lease.
Missing, stale or different observation IDs cannot renew a
recorded native session. Direct heartbeat uses the guarded
transaction in native mode or for a recorded native session.
The latest record is retained after exit and replaced (or removed
on a successful non-native start) by the next completed start.
No new public CLI, dependency or workflow.

Sinirlar: This is durable observation correlation, not authenticated
native session ownership, execution admission or cleanup receipt.
A crash before complete_start may leave no session record; a
restarted process cannot recover the local ID/handle. Historical
records are not proof of current liveness. Existing stop/exit
recovery and legacy internal mutation interfaces are unchanged;
no cross-OS/SQLite atomic effect fence or task execution is enabled.
Schema addition is local to Nova10; migration of a real existing
installation and full integration are unqualified.

Kanit: Python 3.13.5, actual staged helper/test, real temporary
SQLite: python -m unittest -v tools.test_native_worker_session
6/6 PASS (0.099s), py_compile both PASS. Exact Git blobs
cebf2cc1e4130d931917ec741a2cac3754fdd4ab and
065900574e1bba48cba4135a763a120960384da1.
Tests cover legacy, matching generation, reopen, replacement,
rollback and invalid/duplicate ID. Two full supervisor/SQLite
integration tests added NOT RUN; full checkout DNS unavailable,
cargo unavailable. Full repository integration, Windows, Rust
build/fmt/clippy, prior suites and CI/security NOT RUN.
No Nova9/main writes, merge or release.


## Native session boundary in existing action admission

GOAL: Connect the durable worker observation generation to the
existing guarded action transition and native authority query.
The shared read-only SQLite observation distinguishes absent
record, missing worker, inactive history, inconsistent generation,
and matching recorded generation. The guarded Action Ledger
claim, IN_FLIGHT and pre-adapter read all reject a native record,
even when it matches, until a real native admission exists. Only
a genuinely absent record follows the existing legacy guarded
path; an unavailable session schema is an error, not absence.
This is an additional denial, not a new execution path. The
existing action-authority operator query now projects the same
observation within its SQLite snapshot (UNASSIGNED for zero or
ambiguous assignments). N10AS5 exports only the fixed state, not
the session ID or process token. Rust rejects invalid states and
assignment-count inconsistencies. Execution remains disabled.

Sinirlar: The guard cannot authenticate a live native owner or
recover original handles. A recorded UUID is not a capability.
The legacy unguarded internal interfaces and observation-only
canonical startup are unchanged; do not claim complete isolation
or executable task admission. Old databases must initialize the
existing additive session schema before these reads; paired
Python/Rust binaries must use the same snapshot version.

Kanit: Linux Python 3.13.5. Real temporary SQLite:
python -m unittest -v tools.test_native_session_observation
tools.test_native_worker_session: 14/14 PASS (0.182s), eight new
observation cases and six prior session cases. py_compile on
changed helper/test PASS. Exact tested Git blobs:
dc1406f00f7dc207262e1a6f31352fb063aaf7fe and
cb24af71c3a59f6421145846dfe708ec1b244c11.
Missing schema, record mismatch, history, stop intent and WAL
read snapshot are covered. Actual integrated ledger transitions,
authority export/CLI decoder, Rust build/fmt/clippy, Windows,
migration and full CI/security NOT RUN. Rust compiler missing,
Git checkout DNS unavailable. No new dependency/schema/workflow,
Nova9/main writes, merge or release.


## Native proof on the normal observation worker

GOAL: Verify the same normal Goal/Plugin child that subsequently
opens the observation RPC server. The fixed native supervisor
passes an internal startup argument and uses fresh bootstrap
material and the existing one-use process-bound proof registry on
that child's original pipes. After proof verification Rust sends
a domain-separated signed startup confirmation, consumes the
temporary integrity keys and receives the original stdin writer
back from the bounded IO thread. The worker validates the
confirmation before importing normal runtime modules, redirects
application stdout to stderr and continues with the existing
lifetime-only pipe and observation server. No substitute
diagnostic process proves the normal child. Existing diagnostic
challenge mode is retained. Startup proof errors use existing
direct-child cleanup semantics. No new dependency, schema,
workflow, user command or execution grant.

Sinirlar: This is one-shot launch confirmation, not a persistent
MAC session, independent OS attestation, TCP admission or
execution capability. The bootstrap secret is in the child;
a compromised trusted binary or same-user pipe access is not
contained. Parent-loss monitoring begins after the bounded
startup proof; the Python cleanup timeout may expire if the
launcher is still handling startup. Native worker session IDs
remain local observation correlation only. No changes to
automatic dispatch, effect execution or legacy behavior.
The Rust handoff, cleanup and actual bundled startup must be
qualified before enabling execution.

Kanit: Linux Python 3.13.5, actual staged native_worker_probe.py
and test_native_startup_proof.py, python -m unittest -v
tools.test_native_startup_proof: 6/6 PASS (3.416s); py_compile
both PASS. Independent signed confirmation vector, truncated
packet, wrong MAC/context/key, diagnostic domain mismatch and
three real synthetic subprocess cases. Exact tested Git blobs
7f7589201db5823384445b80cd282a29ae487d4b and
cba900d8e539d31e6f4573a857ca0e0ac56cde6e.
Rust independent-vector test and existing CLI relay fixture
updated; NOT RUN. Rust/cargo missing, Git checkout DNS failed;
real Rust/Python handoff, actual Goal/Plugin TCP startup,
Windows, prior diagnostic suite and CI/security NOT RUN.
No Nova9/main writes, merge or release.


## Continuous native observation on original worker pipes

GOAL: Keep the actual normal Goal/Plugin observation child under
signed liveness checks after startup rather than treating a
one-shot proof as continuous authority. The existing verified
startup derives separate runtime host/worker HMAC keys, retains
both original pipes and an OS process snapshot. The same native
supervisor sends one fixed-size random challenge at a time, with
implicit strictly increasing u64 sequence, checks the reply and
original child identity, and repeats after two seconds. Five
seconds without a valid reply is terminal: the supervisor drops
the pipe channel and attempts direct-child cleanup. On parent
loss it stops sending pulses and requests normal shutdown via
EOF; the existing five-second grace and reap remain. Normal
workers retain their original binary streams in a daemon watcher
and use its stop event instead of a competing lifetime reader.
Old diagnostic limits and non-native worker startup remain.
No task messages, new user command, dependency, schema or
workflow; execution remains denied.

Sinirlar: Liveness is not encryption, live TCP admission,
independent attestation, OS containment or task authority.
Runtime keys are per launch and do not rotate during the
session; sequence cannot wrap. The watcher may respond while
the application itself is stalled. No autonomous worker-side
heartbeat deadline; the owning Rust supervisor enforces time.
A blocked pipe thread is not guaranteed joined on termination;
the short-lived native launcher exits after direct-child cleanup.
Parent loss during an in-flight read may require forced cleanup.
A process may exit before the next check; no effect fence.
Neither the persistent SQLite observation generation nor the
legacy guarded action denial is changed.

Kanit: Linux Python 3.13.5: actual staged helper and new test
with unchanged startup test; python -m unittest -v
tools.test_native_startup_proof tools.test_native_runtime_pulse:
11/11 PASS (6.368s), including 100 sequential MAC exchanges,
replay, out-of-order, tamper, partial, zero nonce, domain
mismatch and three real synthetic subprocess cases. py_compile
changed helper and new test PASS. Exact tested blobs
5063b8e882b6256b90f3a428b83ea78fc563420b and
09a1a7a22f64b23fb3dc33da8ef7c3e162574de2; unchanged startup test
cba900d8e539d31e6f4573a857ca0e0ac56cde6e.
Rust vector and real bundled observation integration test added,
CLI fixture adjusted, NOT RUN. Rust compiler/cargo unavailable,
Git checkout DNS failed. Real Rust/Python handoff, actual worker
TCP lifecycle, Windows, diagnostic regression, fmt/clippy and
full CI/security NOT RUN. No Nova9/main writes, merge or release.


## Native liveness requires fresh normal server progress

GOAL: Prevent a responsive daemon pipe watcher from masking an
unresponsive normal observation server loop. After validating a
runtime challenge MAC, the normal worker waits for a fresh
progress generation from the existing IPC serve_forever loop.
The mixin advances only from service_actions, after bind and
registration. An old generation, closed server or three seconds
without new progress yields no MAC reply and requests worker stop.
The existing native owner retains its five-second response
deadline. The same observation server is used; no new public
CLI, alternate server, task operation, dependency or schema.
The normal pipe watcher uses duplicated unbuffered descriptors
rather than holding Python buffered stream locks during process
shutdown. Existing diagnostic and non-native paths retain their
protocol and behavior. The bundled TCP fixture now waits for the
actual signed reply before closing the parent pipe.

Sinirlar: This is loop progress, not proof of goal execution,
individual TCP handler health, authorization or independent
containment. A compromised worker could falsely advance its
counter. Slow native startup/serving may fail closed at the
three-second progress deadline; timeout tuning remains to be
qualified on Windows and actual installations. No task execution
grant; the durable native generation and action denial are
unchanged. Rust production code is unchanged in this checkpoint.

Kanit: Linux Python 3.13.5, actual staged modules and tests:
python -m unittest -v tools.test_native_startup_proof
tools.test_native_runtime_pulse tools.test_native_runtime_progress:
20/20 PASS (11.506s). Six startup, eight runtime pulse and six
progress cases: actual synthetic subprocesses, stalled main loop,
100 sequential HMAC exchanges, actual bound/serving loopback TCP
fixture, stale generation, close and buffered-lock shutdown.
py_compile staged files PASS. Exact tested Git blobs:
native_worker_probe.py d129f5d3c3b70d8547a9ace80181c4130d745a74;
test_native_runtime_pulse.py 7be2b660e510802ba9138514cc02b0712387ea2f;
native_runtime_progress.py 972d24ec9a32da834cdaf020e8dfdc74fe7b088f;
test_native_runtime_progress.py 3dad331cba607afe1150f6f5d7eecb71761d21cc;
unchanged test_native_startup_proof.py cba900d8e539d31e6f4573a857ca0e0ac56cde6e.
Full bundled Goal/Plugin TCP and Rust CLI fixtures adjusted,
NOT RUN. Local checkout DNS failed; Rust compiler/cargo not
available. Actual native binary, Windows, full CI/security and
complete application integration NOT RUN. No Nova9/main writes,
merge or release.


## Native observation startup cleanup

GOAL: Preserve the existing nova10 observation-only worker lifecycle.
Bind failure now closes progress and signals stop. Registration cleanup
only removes a record successfully published by this run; cancellation
during bind or failed publication no longer removes an earlier record.
Parent loss closes progress before waiting for server shutdown.
No execution grant, schema, dependency, protocol or entrypoint change.

Kanit: exact source blobs staged on Linux Python 3.13.5 (psutil 7.2.2)
because Git checkout DNS failed. Before fix, regression suite reproduced
one failure and two errors in nine tests. After fix:
python -m unittest -v tools.test_worker_ipc_observation: 9/9 PASS
(1.478s); actual loopback RPC, parent stop and fault injection.
python -m py_compile tools/*.py services/*.py: PASS for five staged
Python files. Exact tested blobs: worker_ipc_server.py
138af2190122b2a75b4986e9a6ca7fae14baa870;
test_worker_ipc_observation.py 63586183f722e0fead69b4d6c82c79c72c423919;
unchanged runtime progress 972d24ec9a32da834cdaf020e8dfdc74fe7b088f,
wire f34cb59310a8d190917525f2e5a8e3cdeda91ce1,
contracts faf68c6c69c16d03a7a010948762d7ddd93edd6f.
No full checkout, Rust toolchain, bundled entrypoint or Windows runtime
test; full CI/security deferred under existing development policy.
Registration ownership after successful publication is not a general
concurrent-writer protection. Next: actual bundled Goal/Plugin and native
host integration, keeping execution denied until native admission.
No Nova9/main writes, merge or release.


## Native observation pipe transport validation

GOAL: Keep the canonical nova10 bundled Goal/Plugin observation startup
on the existing pipe transport. The Rust launcher already configures
Stdio::piped() for both worker streams. Normal Python startup now checks
that stdin and stdout are pipe-backed before reading bootstrap bytes or
emitting proof. Missing streams and regular-file redirection fail closed.
The diagnostic exchange, HMAC transcript, TCP protocol and default-deny
execution boundary are unchanged. No schema, dependency or CLI change.
Pipe type alone is not proof of native parent identity, pipe ownership
or task admission; named pipes are not distinguished from anonymous pipes.

Kanit: Linux Python 3.13.5; four exact Git source blobs staged locally
because Git checkout DNS failed. Two new real subprocess regressions
failed on the previous code (regular file stdin and stdout accepted).
After correction, python -m unittest -v tools.test_native_startup_proof
tools.test_native_runtime_pulse: 16/16 PASS (9.499s). Python py_compile:
PASS on all four staged files. Tested blob hashes:
native_worker_probe.py a77c613b635bd55475320cb4546a1f79efe092d5;
test_native_runtime_pulse.py 4a969b966cab85db8b56e752085fdfcde0631664;
unchanged native_runtime_progress.py 972d24ec9a32da834cdaf020e8dfdc74fe7b088f;
unchanged test_native_startup_proof.py cba900d8e539d31e6f4573a857ca0e0ac56cde6e.
Windows pipe compatibility, real bundled Goal/Plugin TCP lifecycle,
Rust host integration, full CI/security NOT RUN. Existing development
policy defers full CI; no execution grant, Nova9/main change, merge or
release. Next: actual bundled entrypoint and native host integration.


## Native launcher product lifecycle integration gate

GOAL: Validate the existing nova10 native launcher through the real
LocalProcessAdapter, WorkerIpcClient and bundled Goal/Plugin entrypoints
rather than adding another runtime interface. The existing lifecycle
suite now includes an opt-in real native binary case. Both workers use
isolated temporary state and actual loopback requests, verify direct
launcher-child topology, reject execution, keep observing beyond the
pulse deadline, reject duplicate launch, stop independently, clean up
credentials and relaunch the same ID after confirmed exit. Native
fixture cleanup uses the existing custody contract, not launcher kill.
This is a test addition only; no runtime permission or protocol change.
Survival over the pulse deadline is not independent MAC telemetry.

Explicit local verification:
  cargo build --locked -p nova10-cli --features experimental-auth
  Set NOVA10_TEST_NATIVE_HOST to the absolute built nova10 binary
  (nova10.exe on Windows), then:
  python -m unittest -v tools.test_bundled_worker_lifecycle.BundledWorkerLifecycleTests.test_real_native_bundled_workers_lifecycle

Use existing requirements.txt in an isolated test Python environment.
The new case is SKIP when no explicit binary is supplied, not PASS.
No runtime test was executed in this session: local Git clone cannot
resolve github.com and cargo/rustc are absent. The actual native binary,
Python integration, full CI and Windows behavior remain NOT RUN.
Next: execute this exact gate on a built native host, resolve actual
integration failures before moving to task admission. No Nova9/main
writes, new branch, merge or release.


## Interactive native pipe protocol verification

GOAL: Exercise the actual normal Python pipe watcher in the same
request/response ordering as the native host, rather than only sending
a preassembled input stream. The new regression launches a synthetic
Python child importing the actual watcher and progress module, waits
for the proof before host confirmation, verifies five consecutive
MAC replies individually, then verifies clean EOF and replay-triggered
termination in separate child processes. Replay emits no additional
reply and does not require host EOF. No execution authority, production
source, protocol, CLI, dependency or schema change.

Kanit: Linux Python 3.13.5. Four files copied from GitHub and their
original Git blob hashes matched the exact revision 2515551 before
testing. Existing suite 16/16 PASS (9.945s). With new interactive case,
python -m unittest -v tools.test_native_startup_proof
tools.test_native_runtime_pulse: 17/17 PASS (11.387s).
python -m py_compile tools/*.py: PASS for four staged files.
Exact tested blobs:
test_native_runtime_pulse.py 3d788a9e77707b1a69f77b1ecab717f99c6aae68;
native_worker_probe.py a77c613b635bd55475320cb4546a1f79efe092d5;
native_runtime_progress.py 972d24ec9a32da834cdaf020e8dfdc74fe7b088f;
test_native_startup_proof.py cba900d8e539d31e6f4573a857ca0e0ac56cde6e.

Sinirlar: Synthetic Python host/child tests are not the actual Rust
launcher or bundled Goal/Plugin lifecycle. Git clone still fails DNS,
cargo/rustc are absent. The native product integration gate from
2515551 remains BLOCKED/NOT RUN; Windows, full CI/security NOT RUN.
Do not treat this regression as completion of native task admission.
No Nova9/main writes, merge, release or CI workflow change.


## Native watcher failure exit propagation

GOAL: Preserve the native launcher's existing distinction between clean
exit and confirmed failed child exit. The normal Python watcher had
discarded the runtime exchange result, causing the actual entrypoints
to return zero after a rejected or truncated pulse. The watcher now
records its terminal outcome under the existing progress condition
before setting stop. Both entrypoints propagate exit code 3 on watcher
failure, including an early stop before config setup. Clean EOF and
ordinary server shutdown retain exit zero. First terminal transition
wins: a later cleanup cannot erase a recorded failure; a failure arriving
after deliberate server closure cannot reclassify that closure. A
concurrent shutdown can therefore win over a pending pulse rejection.
The Rust CLI already maps a nonzero reaped child exit to 70; no Rust
protocol, custody or authority change. No task admission, new dependency
or schema. This is exit classification, not containment proof.

Kanit: Linux Python 3.13.5, local staged source. Original watcher blob
a77c613b635bd55475320cb4546a1f79efe092d5 verified; the new subprocess
regression reproduced two failures (invalid MAC and truncated record
returned zero) before the watcher fix. After correction:
python -m unittest -v tools.test_native_startup_proof
tools.test_native_runtime_progress: 16/16 PASS (4.450s).
python -m py_compile tools/*.py: PASS for four staged files.
Tested blobs:
native_runtime_progress.py ec1e531144558124a69c6cf4b8e352bf4c48a954;
native_worker_probe.py cff6ce7dac514839ecc2119cb43414cd0c5584df;
test_native_runtime_progress.py b38ff5d16147e113017c92ad84522ea535659b5c;
unchanged test_native_startup_proof.py cba900d8e539d31e6f4573a857ca0e0ac56cde6e.
Real subprocess and loopback fixtures, not full product runtime.

Sinirlar: Both actual bundled entrypoints and their new negative test
are draft changes NOT RUN in this environment. Git remote DNS fails;
cargo/rustc absent. Rust launcher exit mapping was read, not executed.
The real native integration gate, Windows, full CI/security remain
NOT RUN/BLOCKED. No Nova9/main writes, workflow change, merge or release.


## Bundled Python observation acceptance checkpoint

GOAL: Resolve the previously unexecuted actual Goal/Plugin entrypoint
regressions from cf4ff62 without altering production code or introducing
an alternative launcher. The complete 16-file observation dependency set
and five existing test files were staged from exact Git blobs. All 21
local file hashes were matched against the recursive tree of
cf4ff62c2aebb142ae4bdb50738c1754a9343e64. Linux Python 3.13.5, installed
PyYAML 6.0.3 and psutil 7.2.2. Temporary Nova10 state only; no Nova9 data,
real providers or secrets.

Kanit:
- python -m unittest -v tools.test_bundled_worker_observation:
  7/7 PASS (9.429s), actual Goal and Plugin subprocesses, loopback TCP,
  signed pulse, invalid runtime MAC exit 3, normal EOF exit 0,
  registration removal, denied execution and invalid path/context.
- python -m unittest -v tools.test_native_startup_proof
  tools.test_native_runtime_pulse tools.test_native_runtime_progress
  tools.test_worker_ipc_observation tools.test_bundled_worker_observation:
  43/43 PASS (24.466s), including the seven bundled cases.
- python -m py_compile *.py tools/*.py services/*.py: PASS (20 files).

This supersedes the bundled Python NOT RUN status in the previous
checkpoint. The exact tested revision is cf4ff62; this follow-up changes
documentation only. The host fixture is Python, not a compiled Rust
launcher. The real Rust-Python lifecycle gate in
tools/test_bundled_worker_lifecycle.py remains BLOCKED: local Git DNS
resolution failed and cargo/rustc are absent. Windows and full CI/security
NOT RUN. Native execution admission remains denied. No production code,
dependency, schema, workflow, Nova9/main, merge or release change.

Staged blob manifest:

| Path | Git blob SHA |
| --- | --- |
| `config/worker_runtime.yml` | `251eb8c526d63eaf9238c18a33102d2ab41be8f4` |
| `goal_worker.py` | `c64f68fe9b07aaf2dea719b97be173f629c92369` |
| `plugin_worker.py` | `7727540bd1e5f972d08c0007c12721d5efb1e54f` |
| `services/bootstrap_contracts.py` | `bbebfa57212b6459af5b7fa3148ebf26172e5b8e` |
| `services/plugin_worker_context_service.py` | `ef37cf6edcc818aebe789cba7676b9e819c66a8c` |
| `services/worker_ipc_contracts.py` | `faf68c6c69c16d03a7a010948762d7ddd93edd6f` |
| `services/worker_runtime_config_service.py` | `c08347f0135e884997473fccde33af71624b1378` |
| `tools/application_paths.py` | `851bbd9afee9e022f4a2f386954d744ff9d3f938` |
| `tools/native_host_lifetime.py` | `f131d6436f0099740a067f211f3a4871b32cba0c` |
| `tools/native_runtime_progress.py` | `ec1e531144558124a69c6cf4b8e352bf4c48a954` |
| `tools/native_worker_probe.py` | `cff6ce7dac514839ecc2119cb43414cd0c5584df` |
| `tools/plugin_worker_context_store.py` | `4672a326ef19293fcf4e2a603ed24b3235a89fc6` |
| `tools/test_bundled_worker_observation.py` | `40f8b6211282375c27104db4e42c38733afe2240` |
| `tools/test_native_runtime_progress.py` | `b38ff5d16147e113017c92ad84522ea535659b5c` |
| `tools/test_native_runtime_pulse.py` | `3d788a9e77707b1a69f77b1ecab717f99c6aae68` |
| `tools/test_native_startup_proof.py` | `cba900d8e539d31e6f4573a857ca0e0ac56cde6e` |
| `tools/test_worker_ipc_observation.py` | `63586183f722e0fead69b4d6c82c79c72c423919` |
| `tools/worker_ipc_credential_store.py` | `03beb21884a60f7b9613210aa6d8be402159ac6e` |
| `tools/worker_ipc_server.py` | `138af2190122b2a75b4986e9a6ca7fae14baa870` |
| `tools/worker_ipc_wire.py` | `f34cb59310a8d190917525f2e5a8e3cdeda91ce1` |
| `tools/yaml_config_loader.py` | `ab9c2d8c3139fe46bb34dbb7c6e43a89c1ba91d0` |


## Confirmed native launcher exit outcome in process status

GOAL: Complete the existing exit classification path into the Python
RuntimeSupervisor. The adapter previously discarded the confirmed native
launcher result and returned ProcessStatus(running=False, exit_code=None).
Reconciliation then substituted -1 even for clean exit, so ON_FAILURE could
restart a cleanly exited worker. The tracked cleanup now returns the native
launcher result (0 or 70), only after the existing reap, worker absence
and credential cleanup checks. Status propagates that result. Legacy
cleanup remains unchanged. Code 70 is the launcher classification, not the
original Python exit code. Unknown custody remains an error.

Kanit: Linux Python 3.13, focused extracted-method harness: actual status
and cleanup methods from blob fc3a342707c8764de42bd02ba1135befbfcb8728
were copied and matched by length and FNV-1a fingerprints (2086/07dc5c17
and 1364/0b1583d1). The unchanged native_worker_custody.py file matched
Git blob 68f8570d578852c644e0e49be5850502e9f8f409. Real subprocesses
simulated launcher exit 0, 70, and 1; real reaped child identities were
used, with injected credential failure and worker-still-running checks.
Before: 2/5 PASS, 3/5 FAIL. After applying the same method changes:
5/5 PASS (3.376s); harness and custody module py_compile PASS.
The actual repository adapter regressions have been added but the full
adapter test module was NOT RUN (dependencies not staged). This is not
a full adapter/supervisor or actual Rust integration test.

Sinirlar: Result is returned on successful tracked status cleanup only;
no durable exit-result journal or new recovery guarantee across controller
restart or failed supervisor persistence. No execution admission or
schema change. Git DNS and local Rust compiler still unavailable.
Actual Rust launcher, Windows, full CI/security NOT RUN. No workflow,
Nova9/main, merge or release change.


## Native terminal receipt and durable transition correlation

GOAL: Complete the native exit path without a second launcher or execution
grant. A confirmed launcher result was consumed by the first status
lookup. A failed SQLite transition could therefore turn a clean exit
into an unknown failure on retry, and persisted native generations had
no terminal session check. The existing local adapter retains one
immutable receipt per worker (worker ID, PID, process token, session
ID, launcher exit classification) after reap, worker absence and
credential cleanup. Repeated status and terminate reuse that exact
receipt. The supervisor acknowledges it only after a successful
transaction. A new launch replaces the old local receipt; a stale
acknowledgment cannot delete a different generation.

The existing SQLite complete_stop/complete_exit transaction checks
the same recorded session alongside the worker snapshot before
releasing the lease. Legacy workers without a native session retain
their existing path. Native report_exit uses the confirmed launcher
classification rather than a caller's claimed code, except for explicit
internal stale heartbeat/lost lease policy failures. Missing or
mismatched native correlation fails closed. Identityless rejected
launches and already stopped records do not require a historical receipt.
No new schema, protocol, dependency, release or authority.

Kanit: Linux Python 3.13.5. New receipt module and test module were
executed locally: 6/6 PASS; both blobs match the local tested source
(499ae71970417e5d927087d68ffdab1f73b87934 and
260ffd15fdfb08f0a4172abb72969b039e916a4a). Unchanged custody module
68f8570d578852c644e0e49be5850502e9f8f409. py_compile of those three
staged files PASS. Extracted adapter methods from eb88cf0, fingerprints
2103/badec68a and 1506/905e3f3d, exercised against real synthetic
launcher processes: 5/7 PASS before (two repeated-status failures);
7/7 PASS after the proposed method changes (4.904s). No actual Rust.
The added full adapter and SQLite/supervisor tests are NOT RUN;
the integrated production changes remain draft.

BLOCKERS: Git DNS and local Rust compiler still unavailable; full
repository and Windows/CI/security verification pending. Receipts are
host-local, not a crash-proof journal. A controller restart without a
receipt cannot establish a durable native exit; incomplete STARTING
records without a matching persisted session also remain blocked.
No automated recovery or execution capability is enabled. The existing
lease expiry mechanism is unchanged; this gate protects explicit
terminal release, not every possible resource reassignment. No Nova9,
main, workflow, merge or release change.


## Native terminal transaction focused SQLite verification

GOAL: Validate the terminal transition and restart policy of b1ca1f3
without extending the execution boundary. Actual repository
complete_stop/complete_exit and supervisor _confirmed_exit_session,
_after_exit and graceful_stop method text was staged in a focused test
harness. Native session module Git blob matched exactly:
dc1406f00f7dc207262e1a6f31352fb063aaf7fe. Extracted method text length
and FNV-1a fingerprints matched the remote source:
- Repository terminal methods plus following annotation:
  8953 / 5e58f796 (blob addc085f8a51b195f5f1eeac4ca63472ee069d8e).
- Supervisor _after_exit: 4309 / 976408e9.
- Supervisor _confirmed_exit_session: 508 / 4334e6ac.
- Supervisor graceful_stop: 4087 / 2ced23a2.
  Supervisor blob c93896355e1cf242cad0ee73689d154f7aaf9b56.

Kanit: Linux Python 3.13.5, real temporary SQLite database with fixture
schema, mapping, stop-intent persistence and simulated process adapter.
python -m unittest -v test_transactions: 14/14 PASS (0.145s).
The scenarios cover clean/failed exit overriding claimed code,
ON_FAILURE restart selection, missing/wrong session, live/unknown
process, legacy-mode protection of a recorded native session,
policy failure, stale snapshot, stop transaction guard, failed exit
commit with rollback and retry, and three graceful-stop cases
including one termination only across a failed commit and retry.
python -m py_compile test_transactions.py native_session.py: PASS.

Sinirlar: This is extracted-method verification, not the full repository
test module, production schema/mapping, real process adapter or Rust host.
The harness is temporary and not a new product entrypoint. The complete
tools.test_worker_start_transaction and tools.test_local_process_startup
suites remain NOT RUN. Git clone DNS failure was reproduced and cargo
is absent. Host restart recovery without an exit receipt and uncertain
STARTING cleanup remain fail closed; no changes to receipt persistence,
lease expiry, authority, CI or production code. No Nova9/main writes,
merge or release. Next: real repository and native host integration.


## Focused bundled-worker verification in the existing foundation script

GOAL: Make the remaining actual native integration gate reproducible
without running the deferred full CI or accepting a skipped lifecycle
fixture. Use the existing verification script on a trusted Windows or
Linux checkout of the active revision:

```powershell
pwsh -NoProfile -File scripts/verify-foundation.ps1 -BundledWorkerLifecycleOnly
```

Requires the pinned Rust toolchain, PowerShell 7+, Python 3.10+ with
the existing PyYAML and psutil dependencies, and a trusted source
checkout. An explicit absolute PythonPath can be supplied. The focused
mode runs verification-helper regressions, the existing experimental-auth
CLI test target including ignored cases, and a locked build of the
nova10 binary. It uses Cargo's compiler-artifact executable path,
not a guessed target directory or an older standalone executable.
The existing actual bundled native lifecycle fixture and four relevant
Python modules (bundled observation, start/exit SQLite transaction,
local process startup, exit receipt) must all run and pass. Missing,
empty, skipped or unsuccessful test suites cannot be accepted. Native
host environment is restored in finally; the focused mode is mutually
exclusive with full platform qualification flags. The default foundation
path and CI workflow remain unchanged. No product CLI, execution
admission, dependency or schema change.

Kanit: Linux Python 3.13.5.
python -m unittest -v tools.test_native_worker_verification: 8/8 PASS
(0.005s). python -m py_compile of the two new Python files: PASS.
The tests use actual unittest results with synthetic fixture suites
and test the required host-path precondition. Exact tested blobs:
native_worker_verification.py c94a4607cea1dbee9035fcf2fe1b137033f7ab11;
test_native_worker_verification.py a407b0421f342a40e28ced7ae680d6997bdcf07e.

BLOCKERS: Git DNS failure was reproduced. cargo/rustc and pwsh are
not available in the local environment. The PowerShell mode, actual
Rust build, bundled lifecycle, full repository integration and CI
remain NOT RUN. The focused mode is not a replacement for the existing
mandatory full platform/security delivery gates. No main/Nova9 writes,
merge, release or new workflow.


## Full Python process adapter and bundled lifecycle verification

GOAL: Replace the earlier extracted adapter method evidence with actual
repository module tests. Reused previously verified staged files and
retrieved the missing sources through the repository connector. All 36
local source/config/test files matched the exact tree of
c2cd22fa614f40d13edf4ba99984f78f7a577e1c. The original full LocalProcessAdapter
module was executed, not an extracted-method harness. Temporary fixture
state only; no Nova9 data, providers or real credentials.

Kanit: Linux Python 3.13.5, psutil 7.2.2, PyYAML 6.0.3.
- python -m unittest -v tools.test_local_process_startup
  tools.test_native_worker_exit_receipt:
  21/21 PASS (15 adapter tests + 6 receipt tests; 0.079s).
  Actual subprocess launch/rollback and injected fault paths; native
  launcher exit outcomes in these tests are mocked.
- python -m unittest -v tools.test_bundled_worker_lifecycle:
  8 discovered, 7 PASS, 1 SKIP (12.895s). Actual bundled Python
  Goal/Plugin processes with real TCP IPC and socket-owner checks,
  concurrent launch/cleanup and relaunch, registration and credential
  removal, denied task execution and lifetime EOF. The single real
  native-host test is SKIP/BLOCKED, not PASS.
- python -m py_compile of all 35 staged Python files: PASS.

Total for these invocations: 29 discovered, 28 PASS, 1 SKIP.
This supersedes the full adapter startup NOT RUN status in preceding
checkpoints. The complete SQLite worker start transaction module has not
been staged or run. Actual Rust integration, PowerShell mode, Windows,
full CI and security remain unverified. Git DNS failure was reproduced,
and cargo/rustc/pwsh are unavailable. No production source, authority,
schema, dependency or workflow change. No Nova9/main writes, merge or
release. This is a documentation-only commit following the tested
revision. Source manifest for reproducibility:

| Path | Git blob SHA |
| --- | --- |
| `config/worker_runtime.yml` | `251eb8c526d63eaf9238c18a33102d2ab41be8f4` |
| `goal_worker.py` | `c64f68fe9b07aaf2dea719b97be173f629c92369` |
| `plugin_worker.py` | `7727540bd1e5f972d08c0007c12721d5efb1e54f` |
| `services/bootstrap_contracts.py` | `bbebfa57212b6459af5b7fa3148ebf26172e5b8e` |
| `services/plugin_worker_context_service.py` | `ef37cf6edcc818aebe789cba7676b9e819c66a8c` |
| `services/runtime_contracts.py` | `f6fa0dc3eacff2c3aac8ba25b56f4fe5104c04e8` |
| `services/sandbox_runtime_contracts.py` | `2b93f38372eeaa9eac2a02726d23fb5d1f5d85be` |
| `services/worker_ipc_contracts.py` | `faf68c6c69c16d03a7a010948762d7ddd93edd6f` |
| `services/worker_runtime_config_service.py` | `c08347f0135e884997473fccde33af71624b1378` |
| `tools/application_paths.py` | `851bbd9afee9e022f4a2f386954d744ff9d3f938` |
| `tools/bundled_worker_commands.py` | `345398b5b9599206e0351a43588f670f992b7f1b` |
| `tools/local_process_adapter.py` | `23a222df0aaa04f5382688830c2feef7a9175024` |
| `tools/native_host_lifetime.py` | `f131d6436f0099740a067f211f3a4871b32cba0c` |
| `tools/native_runtime_progress.py` | `ec1e531144558124a69c6cf4b8e352bf4c48a954` |
| `tools/native_worker_custody.py` | `68f8570d578852c644e0e49be5850502e9f8f409` |
| `tools/native_worker_exit_receipt.py` | `499ae71970417e5d927087d68ffdab1f73b87934` |
| `tools/native_worker_probe.py` | `cff6ce7dac514839ecc2119cb43414cd0c5584df` |
| `tools/plugin_sandbox_adapter.py` | `df625388407e03aacbfa69a5a854ca58c800a967` |
| `tools/plugin_worker_context_store.py` | `4672a326ef19293fcf4e2a603ed24b3235a89fc6` |
| `tools/process_adapter.py` | `da2cfe6e3011aa9dace18912884193a7563e6591` |
| `tools/sandbox_execution_context_resolver.py` | `a1d30155ec89d7a2a2ef738cfe8e2ab860c569ea` |
| `tools/sandbox_runtime_adapter.py` | `a394e10a7f753fcb7a24928ff773285d39198572` |
| `tools/test_bundled_worker_lifecycle.py` | `9671f57d5c5d35b72d595f1c520369f522b452b2` |
| `tools/test_bundled_worker_observation.py` | `40f8b6211282375c27104db4e42c38733afe2240` |
| `tools/test_local_process_startup.py` | `f4132bdcee4cf7d8e786a72cdae9bc7ff168fd60` |
| `tools/test_native_runtime_progress.py` | `b38ff5d16147e113017c92ad84522ea535659b5c` |
| `tools/test_native_runtime_pulse.py` | `3d788a9e77707b1a69f77b1ecab717f99c6aae68` |
| `tools/test_native_startup_proof.py` | `cba900d8e539d31e6f4573a857ca0e0ac56cde6e` |
| `tools/test_native_worker_exit_receipt.py` | `260ffd15fdfb08f0a4172abb72969b039e916a4a` |
| `tools/test_worker_ipc_observation.py` | `63586183f722e0fead69b4d6c82c79c72c423919` |
| `tools/worker_ipc_client.py` | `1f4b190ef5aa193ed42160cd03e1e0e5fe39176c` |
| `tools/worker_ipc_credential_store.py` | `03beb21884a60f7b9613210aa6d8be402159ac6e` |
| `tools/worker_ipc_server.py` | `138af2190122b2a75b4986e9a6ca7fae14baa870` |
| `tools/worker_ipc_wire.py` | `f34cb59310a8d190917525f2e5a8e3cdeda91ce1` |
| `tools/worker_socket_identity.py` | `f5ad22b8e08cea778e1c85d8ad7b44c6fda6d6e1` |
| `tools/yaml_config_loader.py` | `ab9c2d8c3139fe46bb34dbb7c6e43a89c1ba91d0` |


## Atomic native STARTING identity and generation

GOAL: Close the failed-finalization gap in the existing worker lifecycle.
Previously PID/token were persisted in STARTING but the native session
was created only by the final RUNNING transaction. When that transaction
failed, even confirmed local reap/credential cleanup could not match the
durable session, leaving the reservation blocked. Now the native process
identity and UUID session are committed together in STARTING, with exact
snapshot CAS and no lease release. RUNNING finalization requires the
already-bound generation; it cannot create, replace or downgrade it.
The supervisor rechecks live correlation before finalizing. The previous
historical session is retired atomically on the next accepted start;
legacy start remains supported without a session. STARTING with a session
is still INACTIVE in durable observation and never execution admission.

Kanit: Linux Python 3.13, focused extracted-method harness with actual
worker schema/mapping, SQLite transaction methods, native session module,
runtime contracts, and simulated process/lease adapter. Source method
length/FNV-1a fingerprints before change: start 7414/ed296e5d,
ensure_running 3716/b38390a7, storage support 6423/fe063354, map 3000/f75ea2fb.
After: start 10045/df6c7849, ensure_running 4301/d78153c6; exact matches
checked before commit. Native session, runtime contracts and process
adapter files matched Git blobs dc1406f00f7dc207262e1a6f31352fb063aaf7fe,
f6fa0dc3eacff2c3aac8ba25b56f4fe5104c04e8 and
da2cfe6e3011aa9dace18912884193a7563e6591. Existing terminal method text
matched fingerprints recorded in the preceding transaction verification.

Baseline: 3/7 PASS, 4/7 FAIL. After: 7/7 PASS on the same scenarios.
Four additional negative/rollback scenarios: total 11/11 PASS (0.221s).
Includes failed RUNNING write followed by wrong and correct exit
correlation, missing/mismatched generation, duplicate session rollback,
no downgrade, legacy start, stale/invalid snapshot, and atomic historical
session retirement. Focused harness and staged Python modules py_compile
PASS. Six repository-level regression tests added to the existing
tools.test_worker_start_transaction module; that full module is NOT RUN.

Sinirlar: New local correlation enables explicit stop only when identity
and native session were successfully recorded and confirmed exit receipt
is available. Failure before that atomic write, missing session, controller
restart without receipt, and old incomplete STARTING records remain
fail closed; no automatic recovery or new task authority. Git checkout
DNS failure, cargo/rustc/pwsh unavailable; full repository integration,
real Rust/Windows and CI/security remain NOT RUN. No schema, dependency,
workflow, main/Nova9, merge or release changes.


## Reconciliation of locally confirmed failed native starts

GOAL: Complete the previously recorded STARTING generation path through
the existing reconciliation loop. Only a native-supervised STARTING
record with a valid PID/token, a durable session row and a local exit
receipt can enter the existing terminal gate. The gate rechecks process
status and correlates the exact session inside the SQLite transaction.
An incomplete start is a launch policy failure even if stopping the
launcher produced exit 0. Existing restart/backoff policy is used, not
an immediate relaunch. Missing receipts, legacy starts and incomplete
identity remain untouched; no PID-only signals or new execution grant.
Wrong session, stale snapshot and transaction failure propagate without
acknowledging the receipt. A lost receipt after controller restart is
not recoverable through this change.

Kanit: Linux Python 3.13.5. A temporary extracted reconcile_all method
harness used mocked repository, terminal gate, clock and process adapter.
The old and new method length/FNV-1a fingerprints were compared with
the remote method: 2794/cac1b681 and 3457/844b11f5 respectively.
BASELINE=1 python test_reconcile.py: 8 PASS, 2 FAIL.
python test_reconcile.py: 10/10 PASS (0.004s).
python -m py_compile test_reconcile.py: PASS. These are control-flow
tests only; no actual terminal gate or SQLite transaction was executed
in this harness. Five SQLite transaction regressions were added to the
existing test_worker_start_transaction module, NOT RUN. The existing
fixture was also corrected to pass restart_policy to register_worker,
rather than attempting to change an immutable field through update_worker.

BLOCKERS: local Git remote resolution failed (exit 128), cargo/rustc/pwsh
not available. Full repository tests, Rust integration, Windows and
CI/security NOT RUN. No schema, dependency, native admission, workflow,
main/Nova9, merge or release changes. This is a draft development commit.


## Integrated Python worker recovery with production SQLite modules

GOAL: Verify the combined STARTING, RUNNING, receipt, rollback and
reconciliation paths, replacing extracted-method evidence for these
scenarios with full production modules. The 38 staged source/config
files below match the exact Git tree of
7b024e9d9c1d6c8e723e06ab064af309b1988b35. SQLite repository,
resource lease repository, RuntimeSupervisorService, ResourceLeaseService,
LocalProcessAdapter, native custody/receipt modules, worker IPC and both
actual bundled Python worker entrypoints were executed together.

Kanit: Linux Python 3.13.5, SQLite 3.46.1, psutil 7.2.2, PyYAML 6.0.3.
Local-only temporary fixture launcher owns a real Python worker with a
stdin lifetime pipe and reports the child's reaped exit classification.
It is a synthetic stand-in, not the Rust host, and the workers run
their existing legacy observation startup, not native MAC startup.
No native authentication proof or execution grant is tested. The
fixture used temporary data roots, generated local credentials, a
deterministic test clock, simulated device IDs and no real providers.

python -m unittest -v test_sqlite_real_modules: 6/6 PASS (14.361s).

- Actual Goal/Plugin startup, durable session, TCP heartbeat and task
  denial, persisted heartbeat, graceful stop and device release.
- Failed RUNNING write: real child cleanup, exit receipt, reconcile
  to BACKOFF and new launch with a different session.
- Failed terminal write: real SQLite rollback, receipt/lease preserved
  until successful retry.
- Wrong durable generation: fail closed, original receipt retained.
- Fresh controller without receipt: expired device reservation retained.
- NEVER policy: recovered failed start remains STOPPED.

python -m py_compile of 37 staged production Python files and both
local-only fixture files: PASS. This is a temporary integration
harness using real production modules and schema, not execution of
the complete tools.test_worker_start_transaction module. Actual Rust
launcher, native MAC lifecycle, Windows, full CI/security and complete
repository checkout remain NOT RUN/BLOCKED. Local cargo/rustc/pwsh
unavailable; git ls-remote failed with DNS resolution error (128).
Do not enable native task admission on the basis of this evidence.
No production code, dependency, schema, workflow, Nova9/main,
merge or release change in this documentation-only checkpoint.

| Path | Git blob SHA |
| --- | --- |
| `config/worker_runtime.yml` | `251eb8c526d63eaf9238c18a33102d2ab41be8f4` |
| `goal_worker.py` | `c64f68fe9b07aaf2dea719b97be173f629c92369` |
| `plugin_worker.py` | `7727540bd1e5f972d08c0007c12721d5efb1e54f` |
| `repositories/native_worker_session.py` | `dc1406f00f7dc207262e1a6f31352fb063aaf7fe` |
| `repositories/resource_lease_repository.py` | `5bd76eb8db56ab1a48eb17c57028df0581022d07` |
| `repositories/sqlite_resource_lease_repository.py` | `409f926bb27029753ad2ec0a2099ac33ae3903e7` |
| `repositories/sqlite_worker_repository.py` | `62a08d29cadd58169181097da36f57ac1580bab1` |
| `repositories/worker_repository.py` | `c915f3b4f26bf99328725183d339b98a8cd15408` |
| `services/bootstrap_contracts.py` | `bbebfa57212b6459af5b7fa3148ebf26172e5b8e` |
| `services/plugin_worker_context_service.py` | `ef37cf6edcc818aebe789cba7676b9e819c66a8c` |
| `services/resource_lease_service.py` | `3ce91a5e90a313f515d93d9826b5205f1548ff11` |
| `services/runtime_contracts.py` | `f6fa0dc3eacff2c3aac8ba25b56f4fe5104c04e8` |
| `services/runtime_supervisor_service.py` | `1a4865e1fd50f01f427cf6a38674fd3a4e844fd8` |
| `services/sandbox_runtime_contracts.py` | `2b93f38372eeaa9eac2a02726d23fb5d1f5d85be` |
| `services/worker_ipc_contracts.py` | `faf68c6c69c16d03a7a010948762d7ddd93edd6f` |
| `services/worker_runtime_config_service.py` | `c08347f0135e884997473fccde33af71624b1378` |
| `tools/application_paths.py` | `851bbd9afee9e022f4a2f386954d744ff9d3f938` |
| `tools/bundled_worker_commands.py` | `345398b5b9599206e0351a43588f670f992b7f1b` |
| `tools/id_generator.py` | `5ecd7f5da3b40b73d5089f6cfb9f4d18462e2690` |
| `tools/local_process_adapter.py` | `23a222df0aaa04f5382688830c2feef7a9175024` |
| `tools/native_host_lifetime.py` | `f131d6436f0099740a067f211f3a4871b32cba0c` |
| `tools/native_runtime_progress.py` | `ec1e531144558124a69c6cf4b8e352bf4c48a954` |
| `tools/native_worker_custody.py` | `68f8570d578852c644e0e49be5850502e9f8f409` |
| `tools/native_worker_exit_receipt.py` | `499ae71970417e5d927087d68ffdab1f73b87934` |
| `tools/native_worker_probe.py` | `cff6ce7dac514839ecc2119cb43414cd0c5584df` |
| `tools/plugin_sandbox_adapter.py` | `df625388407e03aacbfa69a5a854ca58c800a967` |
| `tools/plugin_worker_context_store.py` | `4672a326ef19293fcf4e2a603ed24b3235a89fc6` |
| `tools/process_adapter.py` | `da2cfe6e3011aa9dace18912884193a7563e6591` |
| `tools/resource_inventory_adapter.py` | `4f1338bff5ebec41362211b2579e6845514b0075` |
| `tools/sandbox_execution_context_resolver.py` | `a1d30155ec89d7a2a2ef738cfe8e2ab860c569ea` |
| `tools/sandbox_runtime_adapter.py` | `a394e10a7f753fcb7a24928ff773285d39198572` |
| `tools/system_clock.py` | `dd1f0a6506661bb7aa024a243091d88e7d6ee65c` |
| `tools/worker_ipc_client.py` | `1f4b190ef5aa193ed42160cd03e1e0e5fe39176c` |
| `tools/worker_ipc_credential_store.py` | `03beb21884a60f7b9613210aa6d8be402159ac6e` |
| `tools/worker_ipc_server.py` | `138af2190122b2a75b4986e9a6ca7fae14baa870` |
| `tools/worker_ipc_wire.py` | `f34cb59310a8d190917525f2e5a8e3cdeda91ce1` |
| `tools/worker_socket_identity.py` | `f5ad22b8e08cea778e1c85d8ad7b44c6fda6d6e1` |
| `tools/yaml_config_loader.py` | `ab9c2d8c3139fe46bb34dbb7c6e43a89c1ba91d0` |


## Reject legacy control of active durable native workers

GOAL: Preserve the native custody boundary when an application is
reopened without native supervision. Previously a legacy supervisor
could accept a native RUNNING record as current, write STOPPING before
checking custody, or invoke the legacy terminate path on stale heartbeat
or expired resource lease before the terminal session check rejected
release. Now the service rejects a recorded active native generation
in legacy mode before process adapter calls or stop-intent mutation.
Observation returns false; heartbeat, exit, stop and reconciliation
remain fail closed. Historical sessions on identityless terminal records
do not block ordinary idempotent stop. No new execution authority.

Kanit: Real production SQLite repository, lease repository, session
module, runtime supervisor and service dependencies; simulated process
adapters in the new test module. Source before:
1a4865e1fd50f01f427cf6a38674fd3a4e844fd8.
Baseline 2/10 PASS, 8/10 FAIL (0.226s).
After: python -m unittest -v tools.test_native_worker_mode_guard:
10/10 PASS (0.269s). Tested new source blob
c7c5338ba7aa2224448169969114abb39deb4b5a; test blob
8fa17e5eedddbf21432d0621b0a20065d4b50514.
The preceding 38-file integration harness was also rerun with the
changed production supervisor: python -m unittest -v
test_sqlite_real_modules, 6/6 PASS (13.945s). Real bundled Python
worker processes, SQLite and IPC; synthetic Python launcher, not Rust.
py_compile of changed service and new test PASS. The new regression
module is included in the existing focused verification helper.
The updated focused native gate and complete repository suite are NOT RUN.

Sinirlar: The guard protects recorded native sessions in the trusted
service path; it is not an OS security boundary, a cross-controller
atomic lock, crash recovery without a receipt, or proof for an unbound
STARTING record. Existing fail-closed reconciliation may stop the batch
at an error. Actual Rust build remains BLOCKED: local cargo/rustc/pwsh
not found and git ls-remote DNS failure (128). No workflow, schema,
dependencies, Nova9/main, merge or release change.

## NOVA10 / AURA orkestrasyon hedefi (2026-12-17)

Kullanici hedef degisikligi: Nova9 oldugu gibi kalir; AURA entegrasyonu Nova10'da gelistirilir. Mevcut aktarma tabanindaki aura-windows adapteri kullanilir; yeni urun giris noktasi, yeni model yonetim loop'u veya Nova9 state aktarimi yok.

- Hedef: kanonik nova10 akisi -> mevcut goal/worker/Action Ledger -> izinli AURA read-only pilot. Nemotron ana karar modeli hedefi korunur, kesin model ve deployment OPEN. BILGE opsiyonel ve ayri.
- Mevcut windows.list v1 reader, uint64 canonical HWND ve truncated=true icin tam 64 kayit sinirini dogrular. Mevcut fake smoke'a dort pozitif ve bes negatif sinir vakasi eklendi. Degisiklik mevcut NOVA10 kaynaklari uzerindedir; ozel AURA kaynagi aktarilmadi.
- Plugin otomatik ENABLED olmaz; native authority, sandbox, yerel izin ve veri izolasyonu korunur. Model ve gercek Windows worker E2E NOT RUN. Yeni capability, capture, input veya network yetkisi yok.
- Kabul sirasinda mevcut fake bridge, izole ledger, gercek disposable Windows read-only smoke, kanonik worker ve ledger E2E, daha sonra model tool calling. Bu degisiklik icin odakli smoke ve tam CI NOT RUN; mevcut toplu test politikasi korunur. Main/merge/release yok; Nova9 degistirilmedi.

## AURA Goal / Action Ledger fixture adaptation

The imported smoke still replaced data/nova9_goal_registry.db, while
all five current SQLite configs use the Nova10 filename. Adapt the
existing fixture to the disposable directory, enforce the exact five
database references, and validate typed config database/worker/control/
display paths before composition. No production database or runtime
configuration changed. Legacy plugin identifier remains compatible.
Both existing manual AURA helpers now require an independently
verified EXE SHA-256 alongside the absolute binary path; the fake
ledger test still hashes its synthetic binary. No new entrypoint.

Acceptance (existing tools, not a second product CLI):

- `python -m tools.smoke_aura_windows_bridge`
- `python -m tools.smoke_aura_goal_ledger`
- Manual only with an explicitly approved local read-only profile in
  a disposable Windows account: add `--aura-binary <absolute-exe> --aura-sha256 <trusted-digest>`
  to the ledger helper or use the same arguments for
  `python -m tools.manual_aura_windows_bridge`.
- Revoke the profile after manual verification; do not activate the
  real plugin registry during fixture smoke.

AURA fixture and manual helpers: source changes only, actual Nova10
module tests NOT RUN. Local GitHub DNS unavailable; full CI deferred
per current revision phase. Real Windows, native worker and Nemotron
E2E NOT RUN. Nova9 remains untouched; no AURA private source copied,
no new capability, main merge or release.

## AURA ledger outcomes and replay

NOVA10 revision scope: keep the existing GoalPlan materializer and Action
Ledger handler. Existing fake smoke now runs three independent disposable
SQLite cases: success, AURA permission denial, malformed protocol. Before
the provider call, a mismatched authority envelope must leave the action
PLANNED with zero attempts. Success persists SUCCEEDED; both negative
receipts must persist DEAD_LETTER, no result/external reference or active
lease, and one attempt. Repeated start/status must return the same receipt
and record without a second adapter call. Manual mode retains the existing
explicit binary pin and one approved read-only operation. Assertions cannot
be disabled. This is an in-process fixture, not native assignment guard,
sandbox or worker IPC verification.

Focused adapter evidence on parent 38c81be66bd50118e85ac15942141d62dd605db9:
five connector-retrieved source files reproduced in isolated Linux temp
directory and verified by git hash-object (adapter blob
568e0d21b3e3124fd44c663b542466aedb90fc90, action_contracts
d77aae6bc593804861aee5920f5e35a4de354394, plugin_contracts
05976fb985e8564fedc601ba1f40232d6b62c1f7, action_executor_adapter
5aa38bf7753b6edcffe08261a0a9d436babf5e1a, plugin_runtime_adapter
e282f230cf90a8702b6e79c854cd60d1910d625f). Python unittest with fake
subprocess and temporary synthetic file: 23/23 PASS (0.017s). Includes
uint64/uint32 limits, 64 records, truncation, duplicate handles, title
rejection, refusal, timeout, malformed UTF-8/JSON, size, pin mismatch,
non-Windows, payload and operation restrictions. Actual repository smoke,
ledger cases, Windows EXE, native worker, and Nemotron NOT RUN (local
git ls-remote DNS failure; full CI deferred per revision policy). No
production change, new capability, new dependency, main merge or release.

## AURA worker routing integration and native blocker

The current bundled plugin_worker.py starts WorkerIpcServer with
observation_only=True and does not invoke _build_execution_rpc.
WorkerIpcServer rejects non-lifecycle operations until native admission.
This is an intentional production authority boundary, not a missing
setting to toggle. Native worker execution and actual NOVA10-to-AURA
dispatch are BLOCKED until the existing host-owned native admission,
worker identity, isolation and lifecycle acceptance gates are satisfied.

Reuse the existing fake ledger smoke (no new entrypoint). Fake mode
now uses a deterministic manifest worker ID, synthetic worker record
only in the disposable SQLite database, real PluginRuntimeRecoveryService,
WorkerProxyPluginAdapterFactory, PluginWorkerBridgeService and
PluginWorkerRpcService with a test-only in-process transport and fake
EXE runner. Authority mismatch must cause no RPC or provider call;
success/denied/malformed cases traverse the existing proxy and RPC
serialization. A fourth synthetic transport refusal case must produce
EFFECT_UNKNOWN, no provider invocation or replay, one ledger attempt.
Manual mode still uses the existing independently pinned direct read-only
EXE and never a fabricated worker identity. No network/socket, native
admission or production plugin activation by the fixture. No changes
to worker permissions, schema, native code, real user config or Nova9.

Tests NOT RUN: local git ls-remote failed with GitHub DNS (128), cargo
not found. AURA prior target-change CI SUCCESS is separate evidence.
NOVA10 full CI deferred under the existing revision-phase policy.
Next: existing native admission path and real Windows acceptance;
Nemotron/model tool calling remains blocked by that boundary.

## AURA native observation versus plugin dispatch

The existing plugin bridge accepted a RUNNING worker and process token
without distinguishing a recorded native observation session. Bundled
workers still reject execution, but the legacy bridge could attempt an
RPC and report an ambiguous effect. Reuse the existing durable session
query to reject recorded native workers before plugin execute/probe/
health transport. A known local execute refusal returns
PLUGIN_WORKER_NATIVE_ADMISSION_REQUIRED with PERMANENT_FAILURE and no
result, rather than inventing an applied or unknown remote effect.
Health is explicitly UNHEALTHY; probe remains UNKNOWN. Existing
non-native transport semantics are retained. This is a point-in-time
preflight, not atomic native admission or proof of process custody;
the server remains observation-only. No native execution grant,
capability expansion, production activation or new dependency.

Three focused regressions added to the existing real-SQLite native
worker mode guard suite (synthetic IPC). NOT RUN: local GitHub checkout
failed DNS resolution (git ls-remote exit 128), cargo unavailable.
Full CI remains deferred under the existing revision phase.
NOVA9 unchanged; AURA read-only protocol unchanged. Live native
worker execution, Windows acceptance and Nemotron remain BLOCKED.

## AURA strict JSON boundary

Reuse the existing worker IPC strict_json_loads decoder in the AURA
adapter. Reject duplicate object members (including nested identifiers),
non-finite numbers and recursive/invalid JSON without leaking raw data;
bound the request string and retain the existing response byte limit.
No change to the canonical windows.list v1 operation, subprocess flags,
permission policy or model/worker admission. Existing fake bridge smoke
gains seven raw response cases and three invalid request cases. Full
repository smoke and native Windows tests NOT RUN at commit time.
Native sandbox qualification remains unqualified; no admission bypass,
NOVA9 change, new dependency, merge or release.

## AURA model proposal adapter (P0.02.32h)

Nemotron provider identity and deployment remain OPEN. Use the existing
GoalPlanRequest and GoalPlanService instead of creating a second planner
or runtime. Add a pure provider-neutral decoder for the read-only AURA
pilot: one steps item, exact windows.list and aura:desktop:local, empty
object payload; host chooses the existing goal ID. Model cannot supply
authority, provider, risk, operation, grant or delivery metadata. Strict
JSON and 4096 UTF-8 byte limit, no execution or persistence. The existing
isolated ledger smoke consumes a synthetic model reply via this decoder;
GoalPlanService still resolves and authorizes the request. No production
model provider or additional CLI entrypoint, dependency, AURA private
source transfer, or native admission change.

Actual focused Linux execution: python -m unittest -v
tools.test_aura_goal_proposal, 10/10 PASS (0.003s); py_compile of both
new files PASS. The copied existing source dependency blobs matched
GitHub via git hash-object: action_contracts
d77aae6bc593804861aee5920f5e35a4de354394, goal_plan_contracts
8b8b41f27fd254f52cc012744990fbe56fa64280, worker_ipc_wire
f34cb59310a8d190917525f2e5a8e3cdeda91ce1. New tested blobs:
17bf808742959da71e1666553c005e65e0960e19 and
de90f45e70f0ec57ca7621286f390c1b6ecff628.
This is a narrow parser test, not full repository integration.
Full checkout git ls-remote failed DNS (128); cargo unavailable.
Ledger smoke, actual model inference, native execution and Windows
E2E NOT RUN. Existing full CI deferral remains. Nova9 unchanged.

## Nemotron provider boundary (P0.02.32i)

GOAL: connect a host-selected Nemotron-compatible chat completion to the
existing read-only AURA goal proposal decoder and GoalPlanService, without
another CLI or authority path. The canonical nova10 flow remains unchanged.
The new adapter requires an explicitly supplied completion transport and
model identifier. Only the fixed windows.list pilot schema is sent, never
the host goal ID, user data, authority envelope, or tool execution metadata.
The adapter requests non-streaming output with a 2048-token budget, passes
a 30-second timeout and 64 KiB response limit to the transport, checks the
returned model identifier and one completed assistant text choice, and
rejects tool calls, refusals, duplicate JSON fields and invalid proposals.
No retry or automatic provider fallback. Real network transport must
enforce its timeout and response budget before it is enabled.

The existing isolated ledger smoke now uses a synthetic completion through
the adapter. Correct the fixture provider worker ID return that was
unreachable in the admission helper. No production plugin registration,
native authority change, private AURA code, or Nova9 change.

Focused Linux execution: python -m unittest -v
tools.test_nemotron_goal_provider, 7/7 PASS (0.003s).
New tested blobs 71b3ef653956bd529bbd6e3ca42e0fac8da688fb and
ac5eba0e0cf3cc2a2dac8035b4dd0581c12134a0; four copied dependency
blobs matched GitHub (action_contracts, goal_plan_contracts, aura_goal_proposal,
worker_ipc_wire). py_compile of two new files PASS.
Full checkout blocked by GitHub DNS in the local runner (git exit 128).
Ledger smoke, real model, network timeout enforcement, native worker,
Windows E2E and full CI NOT RUN. Model/revision, deployment, credentials,
license, quota, retention and actual transport remain OPEN.
Full CI deferral remains as approved for this draft development branch.
No merge or release.

## Nemotron HTTP transport (P0.02.32j)

GOAL: provide a real HTTP transport implementing the existing
CompletionTransport callable; no new entrypoint or authority path.
The existing shared HTTP JSON helper is left unchanged because it
follows redirects and does not bound response reads. The new adapter
requires a host-supplied explicit /v1/chat/completions endpoint, HTTPS
with verified default TLS context, or literal loopback HTTP without
credentials for local inference. Optional bearer credential is provided
at runtime, never committed. No automatic proxy, redirect, retry,
fallback, plugin registration, or production activation. Request
maximum 16 KiB, response maximum 64 KiB, socket timeout maximum 30s,
monotonic deadline checks between operations. The socket timeout and
checks are not a strict wall-clock DNS/header/body deadline; hard
cancellation and slow-trickle protection remain acceptance blockers.
429 produces a dedicated transport error, not a retry; existing
provider currently maps transport errors to its generic safe code.
Account quota enforcement and error propagation remain OPEN.

Linux Python 3.13.5 focused execution:
python -m unittest -v tools.test_nemotron_http_transport
10/10 PASS (1.127s); py_compile both files PASS. Real loopback HTTP
fixture covers POST, redirect, 429, bounded reads, truncation, malformed
encoding, validation and socket timeout; HTTPS context is mocked, not
a real TLS handshake. Tested source blobs
be089f7aaa5f1a08b256a463cdbcf382b619c6e0 and
6d41a779f05261c11a99c020e0fefac3f737526d.
Full checkout blocked by DNS (git ls-remote exit 128). Provider+HTTP
combined test, ledger smoke, real model, actual TLS handshake, native
worker, Windows and full CI NOT RUN. Model/deployment selection and
network activation still OPEN; no secrets, Nova9 or AURA changes,
new dependencies, merge or release.

## Nemotron provider composition (P0.02.32k)

GOAL: compose the existing proposal provider and HTTP transport with the
existing YAML loader and SECRET_STORE adapter contract. No new CLI,
dispatch, production composition activation, or execution authority.
Add disabled-by-default config/nemotron.yml. Host must explicitly select
the model, enable the configuration and pass the exact approved endpoint
from its trusted authorization context. The factory does not itself
authorize an endpoint or send requests. Invalid or disabled config and
unapproved endpoints do not resolve secrets. Approved HTTPS requires the
fixed existing secret-store reference nemotron/api_key; no plaintext
credential in YAML. Literal loopback HTTP uses no token. Missing or
unavailable secret fails closed. No new dependencies or fallback.
The actual runtime secret-store resolver and canonical NOVA10 entrypoint
still need wiring through a trusted host approval path; no live credentials
or external requests were used. Strict total deadline/cancellation, quota
enforcement, provider model identity/deployment/license and full ledger
and native execution integration remain open. YAML is trusted local config,
not model input.

Linux Python 3.13.5 / PyYAML 6.0.3 focused execution:
python -m unittest -v tools.test_nemotron_provider_factory
8/8 PASS (0.026s); py_compile both Python files PASS.
Real loopback HTTP fixture exercises factory -> provider -> HTTP transport
-> proposal decoder -> GoalPlanRequest; Secret Store is mocked.
Nine copied dependency blobs verified against parent commit; tested
new Python blobs 66c0e7982300b1876e8d7996eee7169f458f4f3c and
f126cbf6541f3d9367f29884569e64bb81fa9785. Config blob
dd87e8259fae256d7da65110c8c9c3eb893daa6d.
Git checkout remains blocked by DNS; no full checkout, full CI, real
Nemotron, real Secret Store backend, TLS handshake, GoalPlanService
submission, Action Ledger or Windows runtime validation. Nova9 and
AURA repositories unchanged. No merge or release.

## Nemotron GoalPlan preflight bridge (P0.02.32l)

GOAL: connect existing proposal and provider composition to the same
GoalPlanService checks without a new CLI, API route or authority path.
Add non-persisting validate_proposal, sharing READY/envelope resolution
with submit and the existing provider/risk policy. The bridge validates
the fixed read-only request before provider construction and after
inference, rejects any changed goal/step, and returns a request only.
Normal submission and execution authorization remain required. Existing
submit replay behavior is unchanged. The runtime composition exposes
the bridge only outside observation mode, with lazy factory and existing
driver registry secret resolver; canonical Rust CLI remains read-only
and does not expose or invoke it. No startup network or credential read.
The exact endpoint must come from a trusted host approval path; actual
operator approval integration remains OPEN. The isolated existing ledger
smoke now includes a synthetic bridge preflight and no-plan-persistence
assertion before normal submit. No real Windows or model execution.

Focused Linux Python 3.13.5 execution: python -m unittest -v
tools.test_nemotron_goal_plan_bridge, 8/8 PASS (0.002s); py_compile
both new Python files PASS. Four copied dependency blob identities
matched GitHub (goal_plan_contracts, action_contracts, worker_ipc_wire,
aura_goal_proposal). Tested new blobs
2b4d5200262042431314f2200ff3f05518f24462 and
9458536019d51e3adef0c6c653c86facbe0d9ba6.
Tests use mocked policy/provider, not actual GoalPlanService or runtime.
Changed service/composition/smoke source NOT RUN. Local git ls-remote
failed DNS (128); cargo unavailable. Full integration, CI, native worker
authorization, hard deadline/cancellation, quota, real model and Windows
runtime remain open. No Nova9/AURA repository change, dependency, merge
or release.
