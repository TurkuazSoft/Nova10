<!--
Dosya Yolu: REPO_ROOT/AGENTS.md
Amac: Proje gelistirme sozlesmesi
Modul - Markdown
Version: 0.1.0
Aciklama: Proje gelistirme sozlesmesi
Bagimli Oldugu Katman: Documentation
-->
# NOVA10 Agent Contract

BURAK DEV STANDARD v3.1.0 uygulanir. Yetkili gelistirici merkezi kaynagi commit 4de0db5ab25a59c06e841958aae1ecb136bb2577 uzerinden okumali; erisim yoksa acikca raporlamali. Rust profili, scope, security, testing, portable paths ve git workflow baglayicidir.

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
  v3.1.0 BURAK-FLOW-001 ve zorunlu teslim kapilari gecerlidir.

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
