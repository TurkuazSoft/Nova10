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
- Public repo: private kaynaklar, kimlik bilgileri ve ic ortam ayrintilari yasak.
- Anlamli paketler; CI PENDING taslak ilerlemeyi engellemez. Main merge/release ayri onay ister.
- [Foundation kontrati](docs/foundation.md) ve [mimari karar](docs/architecture.md) takip edilir.

## Gecici Rust urun gelistirme fazi (kullanici karari)

- GOAL: Nova9'un kullanilabilir islevlerini koruyan, Rust agirlikli Nova10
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
