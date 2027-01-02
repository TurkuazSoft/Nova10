<!--
Dosya Yolu: REPO_ROOT/docs/future-owner-features.md
Amac: Onaylanan gelecek gelistirme sirasi ve kapsam sinirlari
Modul - Markdown | Version: 0.1.0 | BURAK DEV STANDARD
Bagimli Oldugu Katman: UI | Data | Runtime | Authorization
-->
# Nova10 — Sonraki özellikler (31 Aralık)

Kullanıcının 02:06–02:15 fikirleri. Bunlar henüz ürün özellikleri
değildir. Mevcut hata düzeltmeleri, PostgreSQL, OCR/Web Search,
veri ayrımı ve doğrulama tamamlandıktan sonra sıraya alınır.
Mevcut Yönetim Merkezi ve Kullanıcı Ayarları/izinleri korunur;
Nova9 salt okunur. Ana dal/release/canlı kullanıcı verisi değiştirilmez.

## Veri Seti Merkezi

Yerelde ve açık seçimle JSONL/Parquet veri seti hazırlama/doğrulama.
Kaynak, lisans, hash, sürüm, duplicate/çelişki inceleme, insan
düzeltmesi, train/validation/test ayrımı (veri sızıntısını engelle)
ve sürüm geri dönüşü. PostgreSQL'in doğrulanmış güncel OEM bilgisi
eğitim verisiyle karışmaz. Kullanıcı kendi verisini indirme/yükleme
ayrıca korunur. Eğitim otomatik başlatılmaz.

P0.80 ilk yerel urun adayi: mevcut Yonetim Merkezi > Veri Seti
Merkezi. Web-admin veya mevcut dogrulanmis yerel PostgreSQL owner
oturumunun yalniz dataset.preview.local izni. Genel admin veya sunucu
verisi erisim yetkisi vermez. Acik secilen en fazla 2 MiB / 5000 UTF-8 JSONL kaydi tarayici
belliginde dogrulanir. Her kayit input/output/source/license/group/split
icerir; tekrarlanan girdi, gruplar arasi sizinti, eksik bolum ve gecersiz
girdi reddedilir. Acik hak teyidiyle uc ayri JSONL ve SHA-256 manifesti
indirilir. Sunucu istegi, veri tabani yazimi, egitim, otomatik hak
dogrulamasi veya dis aktarim yok. Bu asama yalnizca onizleme/ayirma;
kalici versioning, Parquet ve private HF sync sonraki asamalardir.

P0.80b yerel yanit revizyonu: mevcut dogrulanmis kayit secilir, yalniz
yanit ve acik duzeltme nedeni/dayanak alinir. Orijinal kaynak, input,
lisans, grup ve split degismez. Her duzeltme onceki/sonraki kayit ve
veri seti SHA-256 ile baglanir. En fazla 100 duzeltme, ayni dosya
limitleri ve yeniden hak teyidi; yeni JSONL ve revizyon manifesti ayri
indirilir. Orijinale don veya temizle gecici durumu siler. Sunucuya
yazma, kalici versiyon deposu veya egitim yok; kaynak haklari otomatik
dogrulanmaz.

P0.80c: ayri yerel geri yukleme dosyasi (en fazla 5 MiB JSON)
her duzeltmenin yanitini ve hash zincirini icerir; ozel veri olabilir.
Birebir orijinal JSONL ve bu dosya secilerek tum ara adimlar,
son dosya ve uc bolum hashleri yeniden hesaplanir. Hatali/orijinali
farkli/duplicate/ek alan/kanonik olmayan dosya reddedilir. Mevcut
hash-only manifest degismez; geri yukleme sonrasi hak teyidi yeniden
gerekir. Hash zinciri gercek kaynak hakki, gerekcenin dogrulugu veya
yazarin kimligi icin imza degildir. Kayitlar tarayici disina cikmaz; otomatik egitim veya kalici
veri deposu yoktur.

P0.80d: aynı Veri Seti Merkezi içinde yeni yerel taslak oluşturma.
Elle kayıt ekleme/düzenleme/çıkarma veya kesin altı sütun başlığı ile
Excel düz TSV yapıştırma. En çok 1000 taslak/2 MiB, açık kaynak ve kullanım
hakkı, normalize mükerrer girdi ve grup sızıntısı reddi; taslak geçici
eksik olabilir ama üç bölüm eksiksiz değilse final önizleme/indirme yok.
Tam orijinal JSONL, mevcut bölüm dosyaları ve SHA manifesti açık hak
teyidiyle indirilir. Düzenleme önceki önizleme ve teyidi iptal eder.
Görünüm değiştirme/temizleme yerel taslağı siler; sunucuya kayıt, otomatik
eğitim, kaynak hakları doğrulaması veya dış yükleme yoktur. Gerçek owner
React/browser kabulü ve veri yedeği/sunucu isteği olmaması ayrıca kapıdır.

P0.80e: tek dosyalık 10 MiB yerel JSON yedeği. Orijinal JSONL
baytları (BOM/CRLF/alan sırası dahil) ve düzeltme günlüğü ayrı kanonik
base64 alanları içinde tutulur; SHA-256 kaynak, her ara sürüm ve
final bölüm hashleri tekrar hesaplanır. Fazla/çift alan, bozuk kodlama,
yanlış sürüm veya iptal edilen geri yükleme kabul edilmez. Açılan paket
yalnız geçici önizlemedir; indirme için yeni hak teyidi gerekir.
Orijinal JSONL indirimi artık içe aktarılmış dosyada da birebir bayttır.
Sunucuya yazma, kalıcı sürüm deposu, eğitim veya dış aktarım yoktur.

GitHub kaynak kodu/şema/eğitim araçları için; [Hugging Face Dataset
depoları](https://huggingface.co/docs/hub/datasets-adding) isteğe bağlı
özel veri seti sürümleri için. Yerel varsayılan, açık izinli fine-grained
anahtar ve repo önizlemesi; dış depoya veri yükleme/oluşturma ayrı açık
onay ister. Kullanıcı sohbeti, müşteri bilgisi, parola/anahtar, lisanssız
kaynak ve ServiceBox verisi otomatik aktarılmaz. Sağlayıcı ücreti veya
eğitim harcamaları otomatik başlatılmaz.

## Nova10 Gözcü — üç nesil

Sadece instance sahibi Burak; ordinary web admin ve paired model
operatörü otomatik izin almaz. Sunucu/native tarafında açık ayrı izin,
UI görünürlüğü tek başına yetki değildir. Mevcut task scheduler ve
native authority kontratlarıyla uyum; model kendi izin kararını vermez.
Sistem verileri PostgreSQL system şeması/rolü, kullanıcı verilerinden
ayrı.

1. **Read-only bakım asistanı:** yerel motor/DB/izinli uygulama
   sağlık kontrolleri, güvenli sanitizasyon, hatalar, başarısız işler,
   resmi izinli güncelleme kaynakları. Deterministik kanıt + seçili
   yerel Nemotron veya başka modelin Türkçe yorum/önerisi; model yoksa
   gerçek kural tabanlı rapor. Zamanlama/on-demand/pause, fingerprint
   dedup, acil ve yeni bulgu bildirimi. Kullanıcı sohbeti/dosyası/
   müşteri kaydı ve raw secret okunmaz, otomatik dış ağ/eylem yok.
2. **İzole yeni sürüm adayı:** izinli repo/SHA ve ayrı klasör.
   Build, SBOM/lisans, güvenlik, regresyon ve gerçek Windows/Linux
   kabul kapıları. Aynı workload ile önceden belirlenmiş eşikler,
   medyan/p95, CPU/RAM, disk/açılış, hatalar/kalite. Model aday önerir;
   bağımsız test kapısı PASS/FAIL/NOT_RUN raporlar, yetki vermez.
3. **Yan yana güvenli geçiş:** eski çalışan sürüm silinmez veya
   üzerine yazılmaz. Yeni sürüm izinli kardeş klasör, kendi process/
   port/runtime ve test DB kopyasıyla; ayrı PostgreSQL cluster/DB
   gerektiğinde. Kaynak salt okunur snapshot, sayım/hash ve restore,
   tek live writer. Kullanıcı onayından sonra kontrollü durdurma,
   son değişiklik uzlaştırması, aktif sürüm seçimi ve sağlık kontrolü.
   Sorunda önceki çalışan sürüm ile doğrulanmış snapshot korunur;
   yeni sürümde oluşan kullanıcı verisi sessizce kaybolmaz, rollback
   öncesi uzlaştırma/önizleme. Depolama/retention, cleanup yalnız
   sahip tarafından. Auto-install/merge/release yok; ileride yalnız
   açık ayrı kapsam ve doğrulanmış eşik/rollback onayıyla otomasyon.

## Görünüm ve tema

Mevcut BURAK DEV palette: macOS esintili açık, Windows 11 esintili
antrasit/mavi koyu, ayrı Turkuaz. Otomatik saat/sistem tercihi,
kalıcı tercih ve mevcut ekran/işlev/izinler korunur. Daha yumuşak
dekoratif ayırıcılar ve erişilebilir fonksiyonel bordürler, tutarlı
spacing/ikon/hiyerarşi/typography, responsive mobil/klavye ve ölçü
ayarları. Harici font/CDN yok. Gerçek Windows/desktop/mobile ve
üç tema önce/sonra regresyon, kontrast ve izin testleri zorunlu.

02:20 görsel konseptler kullanıcıya gönderildi: A Odak (sade sohbet),
B Studio (açılıp kapanabilir kaynak/model/proje yan paneli),
C ayrı Yönetim Merkezi (Gözcü, sürüm yönetimi, veri seti kartları).
Öneri: A/B tek mevcut sohbet arayüzünde iki görünüm, C mevcut
AdminPanel; her üç tema ile kullanılabilir. Görseller örnek durumlar
içerir, ürün kabulü değildir.

03:03 kullanıcı onayı: **Studio varsayılan**, Odak alternatif görünüm;
mevcut Yönetim Merkezi aynı görsel sistemde uygulama içi geniş
modal (ayrı tarayıcı penceresi değil), desktop genişletilebilir ve
mobilde tam ekran. Modal aç/kapat, Escape, focus trap/return, mevcut
sohbet state'i ve gerçek server-side rol/kapsam korunur. Yönetim
verisi kişisel ekrana sızmaz; ikinci admin paneli oluşturulmaz.
Önce mevcut işlevler, sonra görünüm ve gerçek browser kabulü.

## Zamanlanmış görevler ve telemetri (03:09–03:10, kullanıcı onayı)

Mevcut scheduler ve native authority sınırını genişlet; ikinci scheduler
yok. Kişisel görev/hatırlatma, yönetim/Gözcü görevlerinden ayrı owner
scope ve job kind geliştir. UTC + yerel timezone, bir defalık/tekrar,
duraklat/iptal, restart recovery, lease/dedup ve çakışmasız execution,
kaynak bütçesi ve audit; model kendi yetkisini veremez. Gerçek Windows
ve Linux'ta timezone/DST, aynı tetik, crash/restart, iki kullanıcı ve
owner-only denemeleri. Gözcü read-only kontrolleri sınırında çalışır;
yeni sürüm veya harici veri gönderimi kendi kendine başlamaz.

SCHED-01 (takvim veri temeli adayi): mevcut scheduler repository
kontratinin ayri tipli kullanici-verisi portu. Bir defalik hatirlatma
icin UUID, yerel dakika, pinli IANA bolgesi, tzdata surumu ve UTC epoch; DST gap/fold
otomatik secilmez. Zaman sorgusu mevcut imzali oturum orneginin alt
sinirini kullanir; gecersiz/eski ornek erken onaya izin vermez. Acik
kullanici onayi/iptal atomik ve idempotent; terminal kayit degismez.
Ayri SQLite/PG aday tablolarinda iki sahip ve yeniden acilis testi,
PG mevcut enrollment transaction + FORCE RLS + sinirli update grant.
Bu asama yalniz sentetik veri adapteri; canli schema migration, kisisel
yedekleme entegrasyonu, tekrarlama, arka plan tetik, HTTP/UI ve Gozcu
yetkileri henüz etkin degildir. Mevcut OBSERVING/worker kapisi ve
resource placement tick korunur; ikinci timer/execution yok.

SCHED-02 takvim yedek adayi: schema14 dokuz tablo yedegi oldugu
gibi korunur; ayri kanonik, owner-free nova10-calendar-backup v1
(128 KiB, en fazla 100 kayit). Tam UTC/zone/rules/state korunur,
yetki ve saat olcumu aktarilmaz. Acik yerel secim, salt okunur
inceleme, 300 saniyelik tek kullanimlik oturum/digest makbuzu,
bos hedef ve son transaction kontrolu. Ayri mevcut QA restore rolu
yalniz fixed takvim alanlarini okur/ekler; app rolu terminal
kayit ekleyemez. SQLite ve PG ayni mantiksal baytlari geri yukler;
iki sahip, degisen dosya/hedef, iptal ve rollback testleri olmadan
urun yukleme yok. Kullanici Veri ayarlariyla entegrasyon, urun
schema upgrade ve canli aktivasyon sonraki adimdir.

SCHED-03 takvim Tasks yuzeyi adayi: mevcut Gorevler bolumunde
yalniz acik secilmis native owner PG calendar portu icin kalici
bir defalik hatirlatma ekleme/listeleme/iptal. Work/model yetkisi
vermez; ayri ana menu veya timer yok. Acik yerel tarih/dakika/IANA
bolgesi ve onay; server tarafinda owner, CSRF, tip ve revizyon
kontrolu. Saat dogrulanmadi, arka plan tetik ve ack kapali.
Sentetik sahip gercek React+PG HTTP adayi; normal startup
ve mevcut canli DB'ye eklenmez. Yedek/restore UI ve imzali
saat entegrasyonu, recurrence ve Gozcu ayri sonraki islerdir.

SCHED-04 takvim yedek UI adayi: mevcut kisisel Ayarlar > Veriler
icerisinde ayri takvim JSON indirme, exact SHA-256 ve kayit sayisi,
salt okunur inceleme, bos hedefe acik onayli geri yukleme. Eski
dokuz tablo yedegi ve format degismez. Yalniz ayni owner/admission,
session ve ayrilmis restore portu acik baglandiginda calendar.backup
yetkisi; 128 KiB siniri, Origin/CSRF ve gecerli tek kullanimlik
makbuz body okunmadan kontrol edilir; bayt/digest/hedef son yazmada
yeniden dogrulanir. Testte gercek tarayici indirme ve geri yukleme,
dolu hedef/degismis dosya/tekrar/iptal/yanlis sahip reddi; sentetik
sahipler ayri, canli DB ve normal urun startup kapali. Imzali saat,
recurrence ve arka plan bildirimleri sonraki islerdir.

SCHED-05 imzali takvim saati adayi: mevcut kisisel Ayarlar >
Kisisellestirme > Konum ve zaman baglami ayni native owner ve
oturuma baglanir. PG adayinda profil kalici degil; kullanici/makine
ayri, acik onaysiz ag istegi yok. Sadece mevcut SignedTimeSession
dogrulanmis ve <=300s ornegin conservative lower bound degeri,
salt okunur due ve acik Okudum gecisi icin kullanilir. PC saati,
imzasiz NTP, tarayici timestamp veya client sample yetki vermez.
Ayni owner writer lock altinda tekrar saat ornegi, revizyon ve
durum kontrolu; terminal idempotent. Sentetik sabit signer fixture
gercek PG/React ile; yeni canli imzali ag ve fiziksel PC kabul
edilmedi. Background, recurrence ve otomatik eylem kapali.

SCHED-06 urun rol yapisi adayi: mevcut sahip baglama ve sabit
PostgreSQL host factory ile ayri calendar tablosu; ayni SQL
QA/urun layout icin kullanilir. Yeni tablo icin acik custody,
transaction/advisory lock, exact PostgreSQL 17 catalog+ACL
fingerprint; eksik/degismis sema benimsenmez veya duzeltilmez.
Urun data rolu yalniz planli ekler, state/revision degistirir;
mevcut ayri restore rolu yalniz takvim kolonlarini SELECT/INSERT
eder. Legacy restore ACL envanteri yalniz exact calendar uzantisini
tanir. Gercek ayri A/B synthetic product-layout host HTTP, opt-in
calendar, terminal yedek ve yeniden acilis, legacy dokuz tablo
degismeden. Native foreground komutuna ve gercek DB'ye otomatik
activation yok; acik kurulum/upgrade kabul sonraki adim.

SCHED-07 mevcut native foreground `--postgresql-workspace` adayi:
yerel owner onayi ve her secim sonu kimlik kontrolu ile takvim
olusturma/listeleme ve yedek indirme; ayrica istege bagli bos
takvime geri yukleme. Takvim restore tek basina legacy workspace
restore rol izinlerini genisletmez; takvim yazarlari (data/restore) ayni owner
transaction advisory lock kullanir, legacy settings SELECT/UPDATE
gerektirmez. Iki bagimsiz capability ve
ayri exact ACL durumlari, onceki grant var olsa bile izin kalici
oturuma tasinmaz. Mevcut Data ayarlarinda yalniz export varsa
dosya yukleme/restore kontrolleri gorunmez; dogrudan API reddedilir.
Sema/ACL kurulumunda mevcut native Job/vault/custody ve atomik
rollback; varsayilan kapali, mevcut DDL/owner verileri korunur.
Sentetik product-layout gercek React indirimi ve ayrı owner
native Windows fixture'inda fresh schema/grant/reopen/revoke;
fiziksel owner/attended makine ve normal startup kabul degildir.
Background ve recurrence sonraki adimdir.

SCHED-08 oturum acikken hatirlatma bildirimi: var olan 30 saniyelik
`/api/auth/me` kontrolune yalniz mevcut owner baglaminda imzali,
guncel lower-bound ile hesaplanan sinirli due_count eklenir.
Saat dogrulanmadiysa DB taramasi yok; okuma sonu yeniden tazelik
ve native sahip kontrolu. Yalniz sayi (baslik/ID yok), veritabanina
yazma, ag saati yenilemesi, model, isletim sistemi bildirimi ve
arka plan action yok. Mevcut Gorevler rozetinde ve sohbet akisinda
son kontrol bildirimi; ack/iptal/restore/saat revoke sonrasi var olan
oturum kontrolunu yenile. Gercek tarayicida auto-poll ve stale/owner
reddi test edilir. Recurrence ve arka plan notification ayri adim.

SCHED-09 sonlu tekrar adayi: mevcut takvim formunda gunluk/haftalik
2–30 olusum, yerel dakika ve sabit IANA/tzdata ile her tarih ayri UTC
cozumlenir; herhangi DST gap/fold veya sinir hatasinda tum grup
reddedilir. Oturumda tek kullanimlik 300s onizleme/makbuz, acik toplu
onay ve tek owner writer transaction ile 100 kayit limiti, duplicate
ve revoke rollback. PG/SQLite ayni deterministic server olusum
ID'leri ve tam v1 yedek (her olusum mevcut bir defalik kayit).
Bu asama sonlu tekrar; sonsuz seri, grup pause/resume ve kalici kural
metadata ayri v2 uyumluluk adimidir. Arka plan veya otomatik action yok.

Telemetri önce yerel, ayrı system schema/rol: CPU/RAM/disk/başlangıç,
gecikme, sürüm ve ölçümler, arındırılmış hata kodu ve sayıları; raw
log, sohbet, müşteri, dosya, kullanıcı adı, credentials yok. Bounded
retention, dedup, durum ve owner-only export. İsteğe bağlı merkezi
hedef ancak açık endpoint/alan önizleme/onay ile: HTTPS, yetkili sabit
hedef, yerel secret, retry/backoff ve iptal; default kapalı, maliyet
ve üçüncü taraf gönderimi onaysız değil. Dataset Center ayrı izin
ve lisans/provenance, telemetry ile karışmaz.

## Belge Gelen Kutusu / WhatsApp Business (03:13–03:31)

Kullanıcı mevcut müşteri numarasında WhatsApp Business kullanıyor.
Genel amaçlı sohbet botu değil: araç ruhsatı ve parça listesi
fotoğrafı/PDF/Excel gibi belgeleri alıp yerelde OCR ile VIN/araç/
istenen parçaları çıkarmak; düzenlenebilir kaynaklı ve güven düzeyi
gösterilen önizleme, kullanıcı onayı sonrası yetkili OEM sorgusu.
İlk adım seçili dosyayı yükleme veya izinli ayrı gelen kutusu; tüm
Downloads/mesaj geçmişine erişim yok. Dosya hash/dedup, MIME/boyut/
sayfa limitleri, OCR izolasyonu ve değişmez orijinal. Ruhsatta TC
kimlik ve gereksiz kişisel bilgiler maskelenmeli; müşteri kaydı
telemetri, dataset, training veya harici model aktarımı değildir.

[Meta Business Solution Terms (6 Mart 2026)](https://www.whatsapp.com/legal/business-solution-terms/?_fsi=UlJLhmQh):
genel AI birincil işlev olarak Türkiye numaraları için kısıtlı;
yardımcı işletme belge işleme aday kullanım, yetki/uygunluk ayrıca
doğrulanmalıdır. [Business Messaging Policy](https://business.whatsapp.com/policy):
açıklama/izin/consent, hassas kimlik/ödeme bilgilerinin istenmemesi,
müşteri verilerinin başka müşteriye aktarılmaması; genel eğitim için
Business Solution Data kullanılmaz. [Resmi medya API](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/media):
gelen webhook media ID/URL; 7 gün ID, 5 dakika URL; token ve business
phone ID, MIME/SHA256, JPEG/PNG/WebP 5 MB, PDF/Office/TXT 100 MB üst
sınırları; Nova10 daha dar limit. [Cloud API ve coexistence](https://developers.facebook.com/documentation/business-messaging/whatsapp/overview/):
mevcut Business App + API aynı numara uygunluk şartlı; numara/
hesap/geçmiş değiştirme veya otomatik bağlama yok. Ayrı onaylı
HTTPS webhook gateway, imza, idempotency, scoped media retrieval,
kısa retention, loopback control plane dışarı açılmaz.
İlk aşama inbound-only; resmi API uygun değilse yerel save/upload
işlevi yeter. Unofficial Web scraping/client veya policy bypass yok.

Kullanıcı seçili mesajlara cevap hazırlama ihtimalini de sordu.
Sonraki aday: açık seçilmiş mesaj/recipient için ayrı insan-onaylı
taslak, gerçeğe dayanan OEM/stock bilgisi. Resmi API izinli işletme
cevabı ve 24 saat/şablon kuralı, opt-in/recipient guard, fiyat/secret
ve mesaj gönderimi explicit approval; otomatik müşteri cevaplama
ve genel AI sohbeti kapsam dışı. Mevcut account/app eligibility
henüz doğrulanmadı; gerçek müşteri belgelerine erişim veya gönderim
yapılmadı. Telegram yalnız alternatif fikir, onaylı kapsam değil.

İlk kullanıcı arayüzü adayı: mevcut Dosyalar > Belge gelen kutusu /
Parça talebi. Açık seçilen düz UTF-8 metin veya yapıştırılmış OCR çıktısı
(ayrı ayrı en fazla 64 KiB) tarayıcı belleğinde incelenir; doğrudan
fotoğraf/PDF tarama veya WhatsApp bağlantısı değildir. 17 karakterli şasi
biçimi yalnız aday, araç/uyum kanıtı değil. Parça satırları ve açık adet
ifadeleri ayrılır; bilinmeyen miktar boş, olası kişisel satırlar atlanır,
maskeleme garantisi yoktur. İnsan düzenleyebilir, kendi kaynağında
doğruladığı OEM kodunu açık işaretleyebilir. Yalnız seçili, kontrol edilmiş
parçalar için yerel cevap taslağı, VIN/müşteri kimliği veya uydurma stok/
fiyat içermez; yeniden düzenleme onayı iptal eder. Açık kontrol sonrası
panoya kopyalanabilir; gönderim, model, kayıt, eğitim ve dış aktarım yok.
Seçili native PNG veya metinsiz PDF sayfası OCR köprüsü: mevcut Yönetim Merkezi
önizlemesinden yalnız açık tıklama ve yeniden doğrulanan owner kapsamı ile Dosyalar
alanına geçici aktarım. Ruhsat veya parça hedefi elle seçilir; dolu hedefi değiştirmek
için ayrıca onay gerekir. Orijinal kaynak/metin/motor ve PDF sayfa/revizyon/raster
SHA korunur, elle değiştirme bu bağı kaldırır. Yeni API, sunucu yazımı, otomatik
model, eğitim, dış paylaşım veya gerçek WhatsApp mesajı yok; resmi inbound API ayrı kapı.

03:08 kapsam dondurma: bu mevcut/sonradan açıkça istenen hedefler
dışında yeni özellik eklenmez; önce hata düzeltme, entegrasyon,
kararlılık ve gerçek testler.

### SCHED-10: Kalıcı sonlu seri adayı (izole QA)

Mevcut günlük/haftalık 2–30 tek-seferlik kayıtlar ve v1 yedek olduğu gibi
kalır. Yeni aday açık seri kimliği, sabit yerel ilk tarih/IANA bölge, sıklık,
adet, durum ve revision tutar; üyelik aynı deterministik UUID5 ile
doğrulanır. Önceki kayıtlardan başlık/tarih benzerliği ile seri türetilmez.
Aynı kullanıcı transaction/advisory kilidi altında atomik seri oluşturma,
duraklatma, sürdürme, iptal (tamamlanmış geçmişi korur) ve v2 sahipten
bağımsız kanonik yedek/boş hedefe geri yükleme adayları vardır. Duraklatılan
seri bekleyen anlık oluşumları göstermemelidir; sürdürme önceki tarihleri
değiştirmez veya yeni tarih üretmez. Eski v1 dosyası v2 olarak kabul edilmez.

Bu aşama **yalnız izole PostgreSQL/SQLite QA**; normal host/ürün DDL,
HTTP/React ve bağımsız restore yetkisi bağlanmadan aktif edilmez. Eski API
v1 seri bilgisi taşıyamadığı için seri aktifken eski export/due/ack yolu
kullanılamaz. Ürün entegrasyonunda tam schema/ACL imzası, bütün eski/yeni
yedek ayrımı, aynı oturumda açık izin, stale revision/late revoke ve
Windows native/React kabulü zorunludur. Arka plan işçisi, otomatik eylem,
sonsuz tekrar veya canlı kullanıcı verisi geçişi yoktur.


### SCHED-11a: Ürün rol düzeninde seri şema adayı

Mevcut takvim tablosu ve tüm eski veriler aynen korunur. İzinli bootstrap,
ayrı seri tablosunu aynı transaction ve advisory kilidi ile yalnız önceki
takvim şeması doğrulandığında ekler. PG17 katalog imzası tablo, kısıtlar,
RLS, ACL ve revision trigger'ın tanımı, sahipliği ve fonksiyon izinleri ile
birlikte sabittir; kısmi/oynanmış nesneler reddedilir, onarılmaz. Ayrı seri
restore grant önceki takvim restore ACL olmadan açılmaz; eski çalışma alanı
restore yetkisi ile bağımsız kalır. Geçersizleşen custody transaction'ı
geri alır. Ürün rol düzenine sahip izole QA owner'ları seri oluşturma,
duraklatma, owner ayrımı ve başka disposable owner için exact v2 export/boş restore ile sınanır. Eski v1 host seri şeması
mevcutken takvim yetkisini açamaz; mevcut tek-seferlik kayıtlara dokunulmaz.
Kanonik başlatmada yeni schema aktivasyonu, v2 HTTP/React ve kullanıcı
verisi geçişi henüz yoktur.

### SCHED-11b: Yerel sahip onaylı seri erişimi (geliştirme adayı)

Var olan PostgreSQL çalışma alanı girişinde takvimden ayrı bir açık seri
onayı bulunur; normal başlangıçta etkin değildir. Aynı Job/vault, native
sahip, şema imzası ve transaction kilidi korunur. Gerekli iki şema aynı
transaction içinde ve son custody kontrolüyle hazırlanır. Eski mod seri
şemasını açamaz. Var olan Görevler ve Veri ayarlarında günlük/haftalık
sonlu seri için önizleme, açık onaylı duraklatma/sürdürme/iptal, imzalı
saatli bekleyen kayıt sayısı (duraklatılan seri sayılmaz), tekil geçmiş ve
sürüm 2 yedek görünümü vardır. Kanonik v1 yalnız tekil kayıtlar olarak
açık v1 önizlemesiyle, v2 ise üyelik/durum bilgisi korunarak yalnız boş
hedefe yüklenebilir. Ayarlanmış saat örneği, sahibi ve revision işlemin
sonunda yeniden doğrulanır. Arka plan timer, otomatik eylem, gerçek
kullanıcı verisi taşıma veya normal startup yoktur. Gerçek Windows host,
tarayıcı ve paket kabul kanıtları ayrı zorunludur.

### GÖZCÜ-01: Yerel ölçüm ve salt-okunur sahip raporu adayı

İlk adım mevcut native workspace owner lock ve instance-custody
doğrulamasını kullanan dar rapor portudur. Gerçek yerel OS CPU/RAM/disk
toplamları (süreli kısa CPU örneği), sabit kimlik rolü altında yalnız
`SELECT 1` gecikme ölçümü, izinli motorun salt-okunur durumu, varsa
mevcut health graph sabit durum/kod toplamları. Rapor kimlik, path,
process token, müşteri/sohbet/dosya içeriği, raw hata veya API anahtarı
içermez. Durumlar sabit bulgu kodları, Türkçe deterministik açıklama ve
fingerprint; model henüz çalıştırılmaz, otomatik eylem/harici telemetry
yoktur. Synthetic owner A/B ve gerçek izole PostgreSQL rolüyle kabul
adayı; **ürün admin UI/native instance grant henüz bağlanmadı**.
Sonraki adım: yalnız protected root'un sahibi ve exact Job/vault
custody + mevcut native session gözlemiyle ayrı foreground onay;
ordinary web-admin veya diğer enrolled kullanıcıya otomatik yetki
yok. Mevcut Yönetim Merkezi'nde ayrı Gözcü sekmesi, explicit yenileme,
sonrasında aynı scheduler sınırında owner-only planlama. Harici
raporlama ve Nemotron yorumu ayrı ve default kapalı.

### GÖZCÜ-02: Mevcut Yönetim Merkezi'nde yerel sahip raporu (aday)

Var olan `--postgresql-workspace` foreground akışında, diğer kullanıcı
alanı izinlerinden bağımsız explicit onayla Gözcü açılır. Normal başlangıç,
web yöneticisi, model operatörü veya sıradan kayıtlı başka owner bu yetkiyi
almaz. Gerçek native process SID/aktif konsol, protected root sahibi ve
SYSTEM-only ACL, exact PostgreSQL Job/listener custody ve mevcut durable
owner binding ölçüm öncesi ve sonrasında kontrol edilir. Fixture yolu ayrı
QA bootstrap'a kısıtlıdır; CI gerçek Job/ACL ve sentetik owner ile sınanır.
`GET /api/maintenance/health` yalnız exact aynı origin/CSRF ve sahipli
oturumla, boş body ile mevcut sabit read-only probe'u çalıştırır. Mevcut
auth/me yalnız ayrı boolean scope'u döndürür; ölçüm yapmaz. Yönetim
Merkezi modalında Gözcü sekmesi yalnız bu scope ile görünür ve kullanıcı
butona bastığında sınırlı raporu sunar. Ölçülemeyen alanlar açıkça
belirtilir; tek ölçüm tam sistem güvenliği değildir. Mevcut veriler, rol
şeması, yedekler, otomatik görevler veya ayarlar değiştirilmez. Model
önerisi, yerel periyodik rapor, dış telemetri ve sürüm adayı henüz yoktur.
Native Windows, gerçek React ve paket akışı acceptance zorunludur;
fiziksel kullanıcı kabulü ayrı kalır.

### GÖZCÜ-03a: Yerel model önceliği ve ortak çıkarım kilidi (çekirdek aday)

Model mevcut, doğrulanmış yerel model kimliği ve SHA-256 pininden başka
bir sağlayıcıya yönlenemez. Model yalnız Gözcü'nün iç ürettiği exact
ölçüm raporundan oluşturulan sayısal durumlar ve sabit bulgu kodlarını
alır; sohbet, dosya, kişisel prompt, kimlik, yol, anahtar veya ham hata
gönderilmez. Model çıktısı kapalı JSON birincil bulgu seçimidir; diğer mevcut kodlar
sabit sıralı kalır. Yeni bulgu,
komut, araç çağrısı veya serbest metin kabul edilmez. UI için sabit
Türkçe öneriler modelin öncelik sırasına göre sunulabilir; ölçümde bulgu
yoksa model çağrısı yapılmaz ve model sonucu varmış gibi gösterilmez.
Mevcut yerel HTTP transport'a sadece bu adayın monotonic mutlak deadline
seçeneği eklendi; model digest'i öncesi/sonrası doğrulanır. Mevcut chat
lock'unda kısa opaque bakım lease'i ikinci inference/activation kabulünü
önler; yeni chat kaydı, DB reservation veya model tercihi yazılmaz.
Lease yalnız trusted host'tan çağrılır. Bu çekirdek henüz ürün sahibine
API/UI olarak bağlanmadı. Sonraki aday: gerçek native owner/session opt-in,
aynı runtime ve installed model seçimi, tek istekte fresh rapor/öneri,
session/owner kaybında sonuç reddi ve işlemin sınırlandırılması, gerçek Windows portable model çekirdek kabulü mevcut paket fixture
kapısına eklendi; henüz koşulmadı. Sonra gerçek Yönetim Merkezi tarayıcı kabulü.

### GÖZCÜ-03b: Sahibe bağlı yerel model seçimi ve öneri (aday)

Mevcut foreground kurulum sahibi onayı ve ayrı portable model izni bir
arada varsa Yönetim Merkezi > Gözcü bölümünde yerel model önerisi görünür.
`GET /api/auth/me` sadece ayrı scope boolean'ı döndürür; model veya
ölçüm çağrısı yapmaz. Kullanıcı önce açıkça kurulu modelleri listeler,
sonra bir model seçip yeni ölçüm/öneri ister. Sadece exact yerel
tag/digest kabul edilir; dış model, istemcinin yolladığı rapor, özel
prompt veya otomatik motor/model kurulumu yoktur. İstek başında kısa
sahip kontrolü ve mevcut ortak inference lease alınır. Gerçek ölçüm
ve sabit SELECT 1 tamamlandıktan sonra session ve owner kilidi model
I/O için bırakılır. Her gönderim ve son disclosure'da native
sahip/session/runtime/lease tekrar doğrulanır; iptal veya sürenin
dolması yerel socket'i kapatmayı dener, lease worker bitmeden
bırakılmaz. Yalnız fresh ölçümdeki sabit bulgudan modelin seçtiği
birincil kod ve deterministik diğer öneriler gösterilir. Bulgu yoksa
model çalıştırılmaz. Kullanıcı geçmişi, veritabanı, model seçimi,
sistem ayarı veya harici veri gönderimi değişmez.

Gerçek PG A/B HTTP ve React fixture kabulü ile mevcut Windows
paketinin gerçek, pinli küçük yerel modelinden aynı ürün HTTP yolu
ayrı kapılardır. QA ölçüm girdileri sentetik; kullanıcı bilgisayarı,
gerçek verisi, Nemotron ağırlıkları, otomatik rapor ve version
geçişi bu aşamada kullanılmaz.

### GÖZCÜ-04a: Yerel sistem telemetry kaydı ve ayrı role aday deposu

Önce yalnız sabit kaynak ölçümlerinin yerel tarihçesi hazırlanır. Her
kayıtta opaque işlem ID'si, doğrulanmış signed UTC alt/üst aralığı veya
iki NULL (saat doğrulanmadı), CPU/RAM/disk sayısal alanları, DB sabit
durumu/gecikmesi, motor sabit fazı ve doğrulanmış bulgu fingerprint'i
var. Kullanıcı kimliği, model metni, prompt, müşteri, yol, ham hata
veya sohbet yoktur. PC saatinden tarih üretilmez. Aynı ID'nin birebir
tekrarı idempotent, farklı veri çakışması reddedilir. Ölçümler ayrı
saklanır; yalnız fingerprint değişimi ileride bildirim için kullanılabilir,
otomatik eylem değildir. 256 kayıt sabit limitinde yeni kayıt reddedilir;
eskiler otomatik silinmez. İleride açık retention/rotate seçimi ayrı.
Mevcut kullanıcı yedeğine girmez.

SQLite yalnız ayrı boş ve tam şema eşleşen sistem dosyası adayı.
PostgreSQL aynı instance'ının ayrı `system` semasında dar ve geçici
QA login rolü, SELECT/INSERT alan grant'i, UPDATE/DELETE yok; mevcut
beş login rolü telemetry tablosuna, telemetry rolü hesap/ayar/kişisel
verilere erişemez. Gerçek sahip enrollment guard, işlem öncesi ve
commit öncesi kontrol, sabit ayrı writer advisory lock; eşzamanlı
tekrar ve late revoke rollback kabulü. A/B ve mevcut kullanıcı yedeği
değişmez. QA rolü/tabloları disposable fixture sonunda kaldırılır.

Ürün bootstrap/vault rol genişletmesi, exact SQL katalog/ACL kapısı,
native protected root owner onayı ve Yönetim Merkezi tarihçe/retention
kapsamı henüz yoktur. Bunlar ayrı aşamada, mevcut sistem kimlik rolünü
Gözcü'ye vermeden tamamlanacak. Gerçek scheduler ile owner-only
periyodik sağlık örneği henüz çalışmaz; yeni timer yok, external telemetry
kapalı. Windows gerçek fixture kabulü ayrıca zorunludur.

### GÖZCÜ-04b: Ayrı dar rol ve DPAPI kasa sözleşmesi (fixture adayı)

Mevcut beş login rolü ve beş satırlı DPAPI kasası değiştirilmez.
Ayrı `nova10_maintenance` rolünün tek satırlı domain/version/cluster
UUID + PostgreSQL system identifier bağlı şifreli sidecar kaydı,
system telemetry tablosu ve yalnız gerekli kolon grant'leri ayrı
atomik transaction içinde hazırlanır. Bu aday yalnız açık
`nova10_qa_bootstrap` fixture onayında kullanılır; normal başlangıç,
live cluster/adoption/otomatik repair veya gerçek sahip UI yolu yoktur.
Kısmi obje, eksik/elevated rol, üyelik, şema/ACL/işlev grant'i drift,
değişmiş ciphertext veya kimlik ve son custody kaybı reddedilir.
Sabit SCRAM bağlantı yalnız nova10 veritabanı ve ayrı açık fixture
işaretiyle çalışır. Bu kabul nova10 uygulama ilişkileriyle sınırlıdır;
PostgreSQL'in diğer template/default database PUBLIC ACL'leri
değiştirilmez. Mevcut hesap, ayar, kullanıcı tablosu ve iki kasa
telemetry rolünden okunamaz. Mevcut login rollerinden telemetry/ayrı
kasa okunamaz. Yeni ürün host kabulü sonraki aşamadır.

Gerçek PostgreSQL role/ACL, rollback ve existing backup invariance
testi Linux dahil; Linux yalnız bellekte opaque sentetik seal seam'i
kullanır, Windows gerçek native current-user DPAPI ile mevcut
fixture cluster'ının gerçek aynı-cluster restart kapısında credential
ve tek sentetik kayıt tekrar okunur. Windows gate koşulmadan gerçek
native kabul raporlanmaz. Telemetry scheduler, UI ve harici gönderim
bu aşamada yoktur.

### Gözcü 04c — açık yerel ölçüm geçmişi adayı

PostgreSQL deneme çalışma alanında sağlık raporundan ayrı native kurulum
sahibi onayıyla açılır. İlk açık onay tam yokluk durumda dar sistem rolü
ve ayrı DPAPI kasasını oluşturabilir; kısmi veya değişmiş şema reddedilir.
Normal başlangıç, sıradan web rolü, kullanıcı yedeği ve önceki beş rol
değişmez. Kullanıcıya ait veri veya model çıktısı saklanmaz.

Gözcü panelinde **Yeni ölçüm kaydet** ve **Geçmişi göster** ayrı isteklerdir.
Sunucu tek oturuma bağlı opak kayıt bileti üretir; aynı biletle tekrar
istek aynı ölçümü dönüştürmeden aynı kaydı doğrular. Kimlik, sayı ve rapor
istemciden alınmaz. Son transaction öncesinde yerel sahiplik, kalıcı
enrollment ve oturum süresi tekrar kontrol edilir; eski yazı geri alınmaz.
Her kayıt sınırlı sabit ölçüler ve doğrulanmış imzalı UTC aralığı (yoksa
doğrulanmamış) taşır. 256 kayıt üstünde otomatik silme yoktur.
Otomatik örnekleme, dış telemetry, sürüm değiştirme veya kullanıcı
verisine erişim yok; zamanlanmış görevler ayrı kabul dilimidir.

Kabul: gerçek PostgreSQL A/B HTTP ve yedek eşitliği, Windows gerçek React
ve native aynı küme restart geçidi zorunlu. Fiziksel kullanıcı PC testi
ayrı. Üretim migration/default ve release açılmaz.

### Gözcü 04d — ayrı sistem scheduler planı, atomik ölçüm adayı

Mevcut scheduler repository kontratına ayrı sistem plan portu eklendi.
Kullanıcının hatırlatmaları, kaynak yerleştirme kuyruğu, worker izinleri
ve yedekleri değişmez. Tek aktif/duraklatılmış plan, en çok 16 plan geçmişi;
plan başına 1–30 oluşum; 5 dakika–7 gün sabit UTC aralığı. Bu aralık
kullanıcı yerel takvimi/DST'nin yerine geçmez. UTC ilk tetik imzalı
zaman aralığının üst sınırından sonra olmalı; imzasız/eski/çelişkili
örnekte çalışma yok. Kaçan aralıklar tek tek çalıştırılmaz, eski
aralıklar atlanır; en son geçerli aralık bir kez, tüm plan geçmişse
ölçüm olmadan tamamlanır.

Ayrı QA PostgreSQL rolü ve ayrı sistem tablosu; plan cursor ve ölçüm
aynı telemetry kilidi/transaction içinde atomiktir. Kayıt ID'si
plan+oluşumdan deterministik, aynı operation'ın tekrarında aynı kayıt;
tam ölçüm kapasitesinde veya yetki kaybında cursor ve rapor birlikte
rollback. Plan/ölçüm otomatik silinmez. İstemci hazır rapor, kimlik
veya saat yollamaz. Mevcut native owner+enrollment ve checked session
write sınırıyla tek tick adayı, ikinci timer, servis, worker, ağ
veya otomatik model yok.

Bu aşamada gerçek izole PostgreSQL ve SQLite eşdeğerliği, ayrı rol,
owner A/B, aynı slot eşzamanlı replay, son aşamada veto rollback,
yeniden açma ve kullanıcı export eşitliği kabul edilir. Native ürün
rolü/vault genişletilmemiştir; Windows gerçek fixture kabulü gerekir.
Sonraki aşama: ayrı açık native izin ve doğrulanmış sistem plan rolü/
kasa; mevcut tek host scheduling tick'i üzerinden kayıtlı planları
çalıştırma. PostgreSQL foreground host bugün yalnız HTTP listener'dır;
ayrı HTTP timer eklemek yerine scheduler host lifecycle ile açık
bağlantı tasarla. Standart startup ve OBSERVING worker yetkisi kapalı
kalır. Gerçek ürün host/browser kabulü olmadan otomatik Gözcü hazır
olarak gösterilmez.

### Gözcü: bağımsız zamanlama rolü adayı (04e)
Telemetri geçmişi ve plan yürütme aynı local sistem ölçüm tablosunu kullanır,
ancak ikinci yetki ayrı `nova10_maintenance_scheduler` SCRAM rolü ve DPAPI
kasasıyla sınırlandırılır. Mevcut beş rolün kasası ve geçmiş rolünün kasası
değişmez; yeni rol yalnız ölçüm SELECT/INSERT ve plan SELECT/INSERT ile
durum/kursor sütunlarına UPDATE alır. Kullanıcı konuşmaları, kimlikler,
parolalar, silme ve dış gönderim yetkisi yoktur. Tam şema ve ACL doğrulaması
başarısızsa kısmi kurulum benimsenmez veya onarılmaz. Plan tablosu yalnız
açık yerel sahip izniyle oluşturulabilir; normal açılışta kurulmaz.
Linux izole PostgreSQL testi sentetik DPAPI ile; gerçek Windows aynı
cluster yeniden açılış kabulü ayrıca zorunludur. Bu paket tek başına
üründeki zamanlayıcıyı kendi başına açmaz.

### Gözcü: mevcut yerel sahip oturumunda ölçüm planı (04f)
Takvimdeki açık imzalı UTC izni ve ölçüm geçmişi yetkisiyle, ayrıca
Gözcü planları ayrı yerel konsol onayı gerektirir. Mevcut Yönetim Merkezi
altında plan oluşturma, duraklatma, sürdürme, iptal ve durum listesi bulunur.
Kanonik ön plan yaşam döngüsü 30 saniyede bir kontrol yapar; aktif HTTP
işlemini beklemez, ek timer/işçi yetkisi yoktur. İmzalı saat doğrulanmadığında,
oturum kapalı/sona erdiğinde veya sahiplik kaybedildiğinde ölçüm yapılmaz.
Kayıtlar saklanır; kapanınca çalışma durur. 24/7 bağımsız yönetici onayı,
sürüm hazırlama veya dış gönderim bu adayın kapsamı değildir.

### Gözcü: web oturumundan bağımsız çalışma adayı (04g)
Yalnız mevcut native kurulum sahibinin ayrı açık onayı ve imzalı saat
kaynaklarına ayrı açık ağ izni ile özel bir sistem binding'i hazırlanır.
Bu binding web token, kullanıcı çalışma alanı, hafıza veya sohbet deposuna
verilmez. Mevcut sabit zamanlama rolü ve ölçüm işlemi kullanılır; ayrı
yetkisiz bir döngü oluşturulmaz. Aktif plan yoksa imzalı ağ örneği
başlatılmaz, varsa mevcut tek imzalı zaman örnekleyicisinin hız sınırı
uygulanır. Native kimlik/enrollment değişirse bu oturum izni sona erer,
kapanış ve iptal geç ölçüm kaydını engeller. Bu adayda ürünün normal
açılışı veya taşıma/değiştirme yetkisi yok; native sahip yaşam döngüsü,
opt-in ekranı ve gerçek Windows kabulü sonraki adım.

### Gözcü: bağımsız yerel yaşam döngüsü (04h)
Mevcut native kurulum sahibi iki ayrı onay verirse Gözcü planı açık
uygulama boyunca tarayıcı oturumundan bağımsız çalışır. Onaylardan biri
yoksa bağımsız runner kurulmaz. Kullanıcı/sistem verisi karışmaz; bağımsız
runner ayrı enrollment ve dar zamanlama SQL bağlantılarını kullanır,
private binding HTTP'ye verilmez. İmzalı zaman kaynakları yalnız etkin plan
varken ve ayrı ağ izniyle kullanılır. Yönetim Merkezi çalışma biçimini,
ölçüm durumunu ve yalnız yetkili sahibin terminal durdurma seçeneğini
gösterir. Durdurma sonrası bu uygulama ömründe paired ölçüme geri dönüş
yoktur; planlar silinmez. Otomatik açılış, sürekli yeniden başlatma izni,
model kullanma, telemetri dış gönderimi veya güncelleme yetkisi yoktur.


### Yerel Gözcü ölçüm dosyası adayı

Yönetim Merkezi → Gözcü → Yerel ölçüm geçmişi: JSON ve CSV indirme yalnız
açık tıklamayla, mevcut native-owner yetkili GET rotasından güncel
ve doğrulanmış en çok 256 kayıt alır. JSON v1 dosyası sabit alanları,
ham UTC alt/üst sınırlarını ve kompakt UTF-8 `payload` JSON SHA-256 özetini
içerir; bu özet imza değildir. CSV aynı sabit alanları içerir, boş
ölçümler boş hücrelerdir. Sahip kimliği, kayıt kimliği, sohbet,
dosya yolu, kimlik bilgisi, model önerisi veya dış alıcı içermez.
Yetki kaybı/hatalı veri durumunda görünür eski kayıtlar indirilmez.
Otomatik dış gönderim, yeni API/yazma yetkisi ve production aktivasyonu
yok; Windows native paket ve fiziksel kullanıcı kabulü ayrıca gerekir.
