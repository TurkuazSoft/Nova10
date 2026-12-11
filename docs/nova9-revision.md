<!--
Dosya Yolu: REPO_ROOT/docs/nova9-revision.md
Amac: Nova9 uygulama kaynak tabanini ve Rust urun donusumunu izlemek
Modul - Markdown
Version: 0.1.0
Aciklama: Kullanici onayli kaynak aktarimi; test ve yayin onayi degildir
Bagimli Oldugu Katman: Documentation
-->
# Nova9 revision - Nova10

## Gorev kontrati

- GOAL: Nova9 islevlerini koruyan, Rust agirlikli, kullanilabilir Nova10.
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
3. Rust core, veritabani ve kalici durum; gorev motoru, scheduler ve plugin davranisini koruyarak moduler gecis.
4. Model yonetimi ve grafik arayuz; BILGE yalniz opsiyonel model olarak ayri kapsamda.
5. Son adayda toplu Windows/Linux build, unit, integration, GUI/runtime smoke, guvenlik ve uyumluluk dogrulamasi. Ardindan paketleme, kullanici onayli merge/release.

Durum: kaynak aktarimi SHA eslesmesi PASS. Derleme, runtime, Nova9 esdegerligi, CI ve guvenlik testleri NOT RUN. Bu dal kurulum paketi veya production surum degildir.
