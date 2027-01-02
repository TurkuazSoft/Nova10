<!--
Dosya Yolu: REPO_ROOT/AGENTS.md
Amac: Proje gelistirme sozlesmesi
Modul - Markdown
Version: 0.1.0
Aciklama: Proje gelistirme sozlesmesi
Bagimli Oldugu Katman: Documentation
-->
# NOVA10 Agent Contract

BURAK DEV STANDARD v3.6.0 merkezi main kaynagi, commit
`95f9ea8361a83fe71d93b470db725437115c9476` (TurkuazSoft/DevStandards)
pinlenmistir. Yetkili gelistirici kaynak AGENTS ve uygulanabilir standartlari
okumali; erisim yoksa acikca raporlamali. Rust, Python,
TypeScript/JavaScript, AI/LLM, PowerShell ve Linux/bash profilleri;
scope, security, testing, portable paths, documentation ve git workflow
baglayicidir. Kullanici talebiyle v3.6.1 palet adayi #41
`2afad1d1d34ce7cd88443aeee9f608d53dad33c0` ile BURAK-TEST-001/002 adayi
#43 `536b6be5739f0244a4daf4eb74568dbd713a94d7` ayrica uygulanir;
bunlar merkezi main/release olarak sunulmaz. Mevcut lisans degismez.

## Kullanici ve yonetim ayrimi (30 Aralik 2026)

Kullanici talebiyle BURAK-ADMIN-001 aday kuralini uygula:
DevStandards taslak PR #47, exact commit
`26e7ffb4a3cd1286cb49416ed83232fe3724a6f4`, `standards/ui-ux.md`.
Bu kural merkezi main/release olarak sunulmaz. Kisisel tercihler ve
sistem yonetimi ayri navigasyon ve mevcut gercek izinler ile ayrilir.
Paired masaustu operatorunun model yetkisi, web-admin veya native
OWNER yetkisi degildir. Mevcut AdminPanel, calisan servisler, veri ve
yetkiler korunur; ikinci panel veya yetki genisletme yok. Dogrudan API
ve rol/kapsam negatif testleri, gercek arayuz ve migration kabul
kapilari zorunludur. PDF/Bilgi Tabani yalniz gercek portable islev
dogrulandiginda gorunur/etkin olur.

## Test hatasi onleme ve kalici envanter (28 Aralik 2026)

- BURAK-TEST-001: pahali/native/manuel test oncesi repo/branch/SHA,
  senaryo, lock, arac/runtime/OS/mimari, beklenen digest, izin/disk/port,
  yalitim ve cakismayan run ID/rapor yolunu kontrol et. Eksik on kosul
  NOT_RUN; baslayan asamanin FAIL'i ile karistirma.
- Ilk hatada gate, arindirilmis komut/kanit, aday, ortam, exit/status,
  sure, beklenen/gozlenen ve siradaki kontrolu kaydet. En kucuk
  deterministik tekrarla altyapi/harness/urun ayrimini yap; urun
  kontratini degistirmeden regresyon ekle. Ayni gate ikinci ayni hatada
  yeni kanit ve duzeltilmis on kosul olmadan tekrar kosulmaz; diger
  guvenli isler devam eder.
- BURAK-TEST-002: [kalici envanteri](tools/test-registry.json) ve
  [uygulama/kanit kurallarini](docs/test-policy.md) koru. Test ID'leri
  degismez, yeni davranisa tekrar atanmaz. Belirsiz etki genis test
  secimi gerektirir; mevcut CI ve son teslim kapilari azaltilmaz.
- Kaynak ve girdi hash'leri, runtime, fixture, lock ve aday kimligi
  eslesmeden eski PASS veya cache hit yeni kabul degildir. Run kaniti
  benzersiz ve arindirilmis olmalidir; gercek Windows/model ile
  sentetik test ayridir. Manuel kabulde once gelistirici testleri,
  tek kanonik komut ve guvenli rapor/hataya yonlendirme hazirlanir.

- Tek kanonik CLI: nova10.
- Rust enforcement; Python proposals only. Default deny.
- Public repo: kullanicinin acikca onayladigi Nova9 uygulama kaynagi aktarilabilir. Diger private kaynaklar, kimlik bilgileri, gercek kullanici verileri ve ic ortam ayrintilari yasak.
- Anlamli paketler; CI PENDING taslak ilerlemeyi engellemez. Main merge/release ayri onay ister.
- [Foundation kontrati](docs/foundation.md) ve [mimari karar](docs/architecture.md) takip edilir.

## Gecici Rust urun gelistirme fazi (kullanici karari)

- GOAL: Nova9'un kullanilabilir islevlerini koruyan, gerektiginde Rust kullanan Nova10
  urunu. Nova9 salt okunur referanstir; Nova9 deposuna yazma.
- Oncelik: gercek urun modulleri ve kanonik nova10 uygulama akisinin
  tamamlanmasi. Rust Foundation mevcut calismasi korunur ve gerektigi
  yerde kullanilir. BILGE ayri opsiyonel model dalinda kalir.
- Rust isleri bitene kadar her mikro degisiklikte tam CI, yeni genis
  guvenlik test paketleri, paketleme ve tekrar eden test raporlari yerine
  anlamli uygulama paketlerini tamamla. Gerekli odakli derleme ve
  kontrat kontrolleri imkan dahilinde yapilir; calistirilmayanlar NOT RUN
  olarak izlenir. Bilinen arizayi gizleme veya bypass etme.
- Taslak gelistirme commitlerinde tam push/PR CI ertelenebilir
  (`[skip ci]`); workflow ve required check kurallari degistirilmez.
  Mevcut guvenlik mekanizmalari, default deny ve yetki sinirlari korunur.
  Test edilmemis kod production kullanimi icin onaylanmis sayilmaz.
- Urun modulleri tamamlandiginda kullaniciya toplu dogrulama asamasini
  bildir; son aday SHA icin temiz build, fmt, clippy, unit, integration,
  Windows/Linux CI, guvenlik, Nova9 davranis esdegerligi ve gercek
  uygulama smoke kontrollerini birlikte calistir. Zorunlu kontroller
  gecmeden main merge/release yok; kullanici onayi ayrica gerekli.
- Bu gecici gelistirme fazi yalniz Nova10 icindir. Merkezi standart
  v3.6.0 BURAK-FLOW-001 ve zorunlu teslim kapilari gecerlidir.

## Nova9 kaynak aktarimi ve urun revizyonu

- Aktif revizyon dali: feat/nova9-revision. Nova9'un kaynak deposu salt okunur kalir.
- [Aktarim envanteri ve plan](docs/nova9-revision.md) gecerli urun hedefidir. Foundation kontrati Rust modullerine uygulanmaya devam eder.
- Aktarilan nova9.py, nova9ctl.py ve worker dosyalari tarihsel kaynak tabanidir; yeni alternatif urun giris noktasi degildir. Kanonik nova10 akisi tamamlanmadan bu dal production olarak sunulmaz.
- Python'dan Rust'a gecis ancak olculebilir performans, kaynak kullanimi, native platform entegrasyonu veya mevcut Rust authority siniri icin somut ihtiyac varsa yapilir. Calisan Python modulleri ve veri/IPC sozlesmeleri korunur. Tumden yeniden yazim ve sahte esdegerlik yoktur. Gercek Nova9 kullanici verisine veya runtime dizinine baglanma; ayri Nova10 veri ve kimlik alanlari kullan.
- Tam CI ve kapsamli guvenlik testleri kullanici karariyla Rust urun isleri tamamlanana kadar ertelenir. Mevcut yetki kontrolleri korunur; zorunlu teslim kapilari kaldirilmaz.

## Secici Rust kullanimi (kullanici karari, 2026-12-12)

- Hedef Rust oranini artirmak degil, Nova9 islevlerini koruyarak Nova10'u
  tamamlamaktir. GUI, orkestrasyon, is kurallari, SQLite ve model/adapter
  katmanlarini yalniz dil degistirmek icin yeniden yazma.
- Rust Foundation'daki mevcut authority, native process ve izolasyon
  sinirlarini gevsetme. Yeni Rust modulu ancak somut ihtiyac, mevcut
  kontrat, beklenen yarar ve etkilenen uygulama akisiyla gerekcelendirilir.
- Calisan Python kodunu tekrar yazmak yerine kullan. Performans
  iddialari daha sonra gercek olcumlerle dogrulanir. Rust ve Python
  arasinda gereksiz IPC/FFI katmani veya ikinci urun akisi ekleme.
- Varsayilan urun config yolu dosya konumundan, veri yolu OS uygulama
  dizininden cozulur. Nova9'a ait state/credential/import yok. Acikca
  secilen harici config'lerin veri hedefleri ayrica incelenmelidir.
- Gecici gelistirme fazi ve toplu test politikasi degismez.

## AURA entegrasyon hedefi (2026-12-17, kullanici karari)

- NOVA9 oldugu gibi kalir, salt okunur referanstir. Yeni AURA orkestrator entegrasyonu NOVA10 uzerinde, mevcut feat/nova9-revision / PR #4 kapsaminda ilerler.
- Mevcut aura-windows worker adapteri, Goal Engine, Action Ledger ve kanonik nova10 akisi korunur. AURA bagimsiz executor kalir. Nemotron ana karar modeli hedefi; tam model/deployment/kota OPEN. BILGE ayri opsiyonel hedef olarak kalir.
- Pilot sadece izinli windows.list v1; plugin varsayilan ENABLED degil. Model veya worker kendine yerel izin veremez. Harici capture/input, ag, yeni capability ve production dagitim ayri onay/test ister.
- Public NOVA10 deposuna AURA private kodu, ic ortam detaylari, secret veya gercek kullanici verisi tasinmaz. Mevcut test/teslim politikasi degismez.


## Portable dagitim dizin sozlesmesi (29 Aralik 2026)

- Paket kokunde tek kanonik `nova10.exe`, `app/` (uygulama ve WebUI),
  `runtime/` (Python, Ollama ve gerekli runtime bagimliliklari),
  `workspace/` (yalniz kullanici ve yapay zeka calisma ciktilari, ihtiyac halinde olusturulur), manifest
  ve kullanici dokumani bulunur. OS sistem DLL'leri ve donanim suruculeri
  portable olarak yeniden dagitilmaz; gerekli istisnalar belgelenir.
- Kod, test girdileri, test ciktisi ve calisma raporlari `workspace/` altinda tutulur;
  `runtime/` ve `app/` ile karistirilmaz. Daha onceki calisma dosyalari otomatik
  tasinmaz, silinmez veya uzerine yazilmaz.
- Python ve paketleri resmi sabit ve hash-dogrulanmis girdilerden
  `runtime/python/` altinda gelir. Ollama ilk acik istekle dogrulanarak
  `runtime/ollama/` altina kurulur; model dosyalari burada korunur.
- Sistem PATH/registry, yonetici izni veya global Python/Node/Rust/Ollama
  kurulumu gerekmez. Eski model klasoru otomatik silinmez, tasinmaz veya
  uzerine yazilmaz; kapali uygulamadan dogrulanmis yeni dizine kopyalanir.
- Native Windows paketi ve tek giris noktasinda runtime konumu, izolasyon,
  butunluk, yeniden kullanma ve temiz kapanma dogrulanir.
