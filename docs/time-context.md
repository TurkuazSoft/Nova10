# Nova10 zaman, konum ve durum bağlamı — P0.47

Sabit prompt davranış kurallarını tanımlar; değişken saat ve konum burada
sabitlenmez. P0.47’de kullanıcı yalnız kendi oturumu için yer/UTC farkını seçiyordu.
Gerçek konum tespiti yapılmaz; IP, GPS, dosya, geçmiş veya kimlik verisi
zaman kaynaklarına gönderilmez. Konum etiketi sadece yerel model içindir.
Sabit UTC farkı yaz/kış saati değişimlerinde elle güncellenir; Windows
IANA timezone verisinin portable kurulumu ve kalıcı kullanıcı profili
ayrı aşamadır.

Ağ saati, ancak kullanıcı **Ağ saatini bu oturumda aç** dediğinde iki
sabit NTP kaynağına (time.cloudflare.com ve time.nist.gov) sorgu atar.
Sorgu nonce'u, kaynak modu/stratum/leap, süre ve 2 saniye tutarlılık
kontrolü yapılır. Sistem duvar saati kullanılmaz; iki UTC zamanının
ortak monotonic anda tahmini alınır, sonraki mesajlarda monotonic geçen
süre eklenir. Minimum 300 saniye yenileme, 600 saniye geçerlilik.
Yenileme bu oturumda yeni sohbet sorusu sırasında ve yalnız açık izinle
olur; başarısızsa bilinmiyor. NTP kimlik doğrulamalı değildir; iki
kaynağın uyumu gerçek kriptografik kanıt değildir. Ağ veya kaynak
manipülasyonu tehdidine karşı NTS ayrı uygulama/gerçek platform kabulü
gerektirir. UTC tahmini yaklaşık saniye düzeyindedir; hassas zaman
ölçümü veya güvenlik kararında kullanılmaz.

Sohbet sistem promptu anlık veriyi ayrı alır; kullanıcı metni ve
işletim yetkileri değişmez. Tam eşleşen "Saat kaç?" ve benzeri
sorularda uygulama kaynak değerini deterministik biçimde yanıt olarak
kullanır; ağ saati yoksa PC saatine düşmez. Model çağrısının mevcut
durable job sözleşmesi korunur. Work plan ve native authority etkilenmez.
P0.47’de konum/zaman profilinin yeni oturumda yeniden seçilmesi gerekiyordu. P0.48’de açık hatırlama seçeneği eklenmiştir.

Kaynaklar: [Cloudflare NTP](https://developers.cloudflare.com/time-services/ntp/usage/),
[NIST ITS ve sorgu aralıkları](https://www.nist.gov/pml/time-and-frequency-division/time-distribution/internet-time-service-its),
[NTS](https://developers.cloudflare.com/time-services/nts/),
[Python zoneinfo Windows bağımlılık notu](https://docs.python.org/tr/3.11/library/zoneinfo.html).

## Kabul durumu

Sabit sahte UTC ve monotonic saat ile çift kaynak uyumu, kaynak ayrılığı,
nonce ve era kontrolleri, gerçek tarayıcı/yerel model HTTP akışı ve
doğrudan saat cevabı test edilir. Bulut geliştirme ortamında gerçek
iki alan adı DNS çözümlemesi başarısız olduğundan canlı NTP kabulü
NOT_RUN; bu durum saat doğrulaması olarak gösterilmez. Kullanıcının
fiziksel Windows bilgisayarındaki ağ kabulü ve kimliği doğrulanmış
NTS ayrı kalır. DNS dâhil tek örnekleme işinde sekiz saniyelik bekleme
sınırı uygulanır; bloklanan örnekleme yeni iş üretmez.

## P0.48: Ayrı kullanıcı / makine profilleri

- İki konum etiketi ve iki saat dilimi birbirinden bağımsızdır. Konum
  etiketi gerçek GPS değildir. Kullanıcı saati ve makine saati aynı
  harici UTC örneğinden ayrı çevrilir; kullanıcının bölgesi bilinmezse
  makinenin bölgesi kullanıcı yerine kullanılmaz.
- IANA kuralları `tzdata==2026.6` paketinin yayınlanmış, sabit hash'li
  verilerinden doğrudan okunur; örneğin Europe/Istanbul ve Europe/Berlin
  arasında kış/yaz saati farkı otomatik uygulanır. Windows portable
  paketi bu wheel'i taşır. Sabit UTC farkı ve bilinmiyor seçenekleri
  korunur. Kullanıcı isterse tarayıcının bildirdiği bölgeyi seçebilir;
  bu GPS veya cihaz saati değildir. Makineye özel işletim sistemi saat dilimi seçimi yalnız OS
  metadata dönüşümüdür; fiziksel konumu ve duvar saatini doğrulamaz.
- Konum ve saat dilimleri varsayılan olarak oturuma özeldir.
  Açık "hatırla" seçimi kullanıcıya ait Nova10 veri klasöründeki
  `workspace/time-profile.json` dosyasına iki profili kaydeder.
  Geçici dosya + atomik yer değiştirme; boyut ve yol denetimi uygulanır.
  Ağ izni ve NTP örneği kaydedilmez; sonraki oturumda yeniden ağ saati
  açılmalıdır. "Bağlamı kapat ve unut" kaydı ve oturum iznini kaldırır.
  Bu küçük ayrı tercih dosyası mevcut sohbet DB yedeğine dahil değildir;
  aynı cihazda uygulama yeniden açıldığında kullanılır. Kullanıcı
  konumunu değiştirirse kendisi güncellemelidir.
- "Saat kaç?" ve "Sunucuda saat kaç?" ayrı deterministik yanıtlar;
  güncel olmayan veya doğrulanamayan saat/dilim bilinmiyor olarak
  gösterilir. İki NTP kaynağının kimliği hâlâ kriptografik doğrulanmış
  değildir. IANA verisi saat doğrulamasının yerine geçmez.

Portable zaman dilimi girdi kaynağı:
[PyPI tzdata 2026.6](https://pypi.org/project/tzdata/2026.6/).

## İmzalı saat araştırması (P0.49)

NTS (RFC 8915 §8.5) ilk TLS sertifika doğrulaması için yaklaşık doğru
zaman gerektirebilir. RFC 10049 Roughtime deneysel protokolünde önceden
güvenilen Ed25519 anahtarı, taze nonce, yetkilendirilmiş imza ve belirtilen
hata yarıçapı PC duvar saatinden bağımsız saat tahmini sağlayabilir.
Bir kaynak tek başına doğruluğu garanti etmez; imzalı kimlik ve saat
doğruluğu farklıdır. Resmi kaynaklar:
[RFC 10049](https://www.rfc-editor.org/rfc/rfc10049.html),
[time.txryan.com](https://time.txryan.com/),
[Cloudflare Roughtime](https://developers.cloudflare.com/time-services/roughtime/usage/).
Cloudflare betadadır; eski taslak varyantları RFC 10049 v1 ile aynı değildir.

Geliştirme bilgisayarında bu hizmetlerin alan adları DNS -3, ayrıca
yayıncının açıkladığı IPv4 adresine TCP 5319 erişimi ağ ulaşılamıyor
(errno 101) sonucunu verdi. Canlı imzalı ölçüm NOT_RUN; P0.48'deki
açıkça yaklaşık NTP ve bilinmiyor davranışı değişmedi. İmzalı kaynağın
uygulama/Windows kabulü gerçek ağ erişimi olan izole ortam gerektirir;
sertifika doğrulamasını gevşetme veya imzasız DNS anahtarıyla güven
kurma yok. Girdi doğrulaması ve canlı kabul farklı kapılardır.

## P0.53: Çevrimdışı imzalı yanıt doğrulama deneyi

- `tools/verify_roughtime.py` yalnız QA aracıdır. Ürün promptuna veya
  ayarlara bağlı değildir, kendiliğinden ağ isteği atmaz, kullanıcı/cihaz
  bilgisi veya saat dosyası okumaz. RFC 10049 v1 istek çerçevesi, rastgele
  nonce ve sabit 32 bayt kök anahtar seçicisiyle oluşturulur. Yanıtın
  sınırlandırılmış etiketleri, yetki ve yanıt Ed25519 imzaları, zaman
  aralığı ve tam istek paketinin Merkle kanıtı kontrol edilir.
- İmzalar, el yapımı kriptografi yerine QA ortamındaki `cryptography`
  kütüphanesinin Ed25519 uygulamasına verilir. Bu deneyde gerçek
  imzalar sentetik bağımsız anahtarlarla test edilir. Monotonic geçen
  süre ve belirsizlik sınırı vardır; duvar saati kullanılmaz. 60 saniye
  azami kaynak yarıçapı ve 8 saniye azami RTT uygulama deney sınırlarıdır;
  600 saniye sonrası örnek geçersizdir. Saat doğruluğu tek imzadan
  çıkarılmaz. Bu sınırlar deneysel, güvenlik kararına uygun değildir.
- İki yayıncıdan doğrudan duyurulmuş RFC v1 aday kökleri:
  [time.txryan.com](https://time.txryan.com/) ve
  [SIDN Labs rough.time.nl](https://nts.time.nl/). DNS'den öğrenilen
  anahtarlar güven kökü yapılmaz. RFC 10049 bölüm 8'in tam ölçüm
  yöntemi en az üç bağımsız çalışan sunucuyla iki turlu zincirlenmiş
  sorgu gerektirir. İki bağımsız geçerli imza bile tam ölçüm değildir.
- Odaklı deney: `python -B -m unittest -v tools.test_roughtime`.
  Kripto kütüphanesi yoksa imza testlerinin atlanması NOT_RUN olarak
  değerlendirilir. Veri üretimi ve imza doğrulaması ayrı tutulur.
  Bu aşamada ürün bağımlılığı, portable paketi, ağ izni veya sistem
  saati değişmez. Canlı ağ/Windows kabulü henüz yapılmadı. Ürüne
  eklemeden önce exact, hash-pinned kripto ve bağımlılıkları, gerçek
  kaynak erişimini, imza kanıtlarını ve çoklu kaynak politikasını
  ayrı doğrulamak zorunludur.

Windows deney altyapısı: yalnız `[signed-time-qa]` işaretli adayda,
paketin orijinal interpreter dosyaları fiziksel ürün klasöründen
ayrı geçici bir klasöre kopyalanır. PyPI'den doğrulanmış hash ile
`cryptography==51.0.1`, `cffi==2.1.1`, `pycparser==3.12` Windows
x64 wheel'leri çekilir; kaynak dağıtım, dependency çözümleme veya
global kurulum yoktur. Envanter, wheel ABI, hash, metadata ve gerçek
sentetik imza testleri doğrulanır. İki sabit yayıncıya birer TCP
denemesi yapılır; DNS dahil işlem süresi sınırlandırılır, özel
IP'lere bağlanılmaz. Sadece durum, hata kodu, belirsizlik ve gidiş
dönüş süresi raporlanır. Geçerli tekil imza dahi tam RFC ölçümü veya
ürün kurulumu değildir. Test bitince geçici çalışma klasörü silinir.

## P0.54: Üç bağımsız kaynağın iki turlu ölçüm deneyi

Üçüncü aday: [Sturdy Statistics](https://roughtime.sturdystatistics.com/)
RFC 10049 v1, UDP 5319, sağlayıcının kendi yayımladığı Ed25519 kök anahtarı.
Diğer iki kaynak TCP 5319; üçü ayrı işletmeci ve ayrı sabit kök anahtar.
DNS anahtar doğrulama kaynağı değildir.

- Üç kaynak rastgele sıralanır, ikinci turda aynı sıra kullanılır.
  Birinci nonce rastgele 32 bayt; diğer beş nonce tam önceki yanıt
  paketi (başlık dahil) ve yeni rastgele 32 baytın SHA-512 özetinin
  ilk 32 baytıdır. Her imza/sertifika/Merkle ispatı doğrulanmadan
  sonraki sorgu gönderilmez.
- Altı imzalı yanıt için önceki alt sınırın sonraki üst sınırı
  aşmadığı 15 çiftin tamamında denetlenir. İmzalar geçerli olsa
  bile nedensel çelişki ayrı hata durumudur. Eksik kaynak, süre
  aşımı ve geçersiz imza ayrı raporlanır. Tekil başarılı imzalar
  tamamlanmış ölçüm olarak gösterilmez.
- Monotonic ölçümle DNS, çocuk süreç, TCP/UDP gidiş dönüş dahil
  her sorguya en çok 8 saniye; altı sorgu ve doğrulama için 50
  saniye sınır uygulanır. UDP yalnız bağlı public adrese tek
  datagram ve tek doğrulanmış çerçeve; taşan/eksik paket reddedilir.
- Aynı monotonic ana taşınan aralıklar için ortak kesişim yalnız
  tanısal kontroldür: kötü niyetli bir kaynak bunu daraltabilir.
  Belirsizlik raporu en geniş zarfı kullanır (en az bir dürüst
  kaynağa bağlı varsayım); kesişim yoksa üründe kullanılacak
  tahmin değildir. Hiçbiri sistem saati veya güvenlik otoritesi
  değildir.
- Ham nonce, imzalı paket, UTC örneği veya kullanıcı/cihaz verisi
  loglanmaz; sağlayıcılar olağan ağ bağlantısının kaynak IP adresini
  doğal olarak görebilir. Çocuk süreçle ham paket yalnız özel
  stdin/stdout borusunda iletilir. Çelişki raporu kendiliğinden hiçbir yere
  gönderilmez. Ağda başarısızlık varsa otomatik tekrar/fallback yok.
- `python -B -m unittest -v tools.test_roughtime tools.test_roughtime_chain`
  çevrimdışı testlerdir; gerçek Windows zincir deneyi yalnız
  `[signed-time-chain-qa]` işaretli aday içindir, eski tekil kaynak
  modu korunur. Ürün entegrasyonu, ağ izni ve taşınabilir bağımlılıklar
  halen ayrı bir aşamadır. Gerçek zincir sonucu CI'dan alınmadan
  canlı kabul yapılmış sayılmaz.

### P0.54a: İmza ve saat politikası hata ayrımı

İlk gerçek Windows zincir deneyi, ilk TXRyan yanıtında belirsiz
`TIME_POLICY` koduyla durmuştu; 6/6 ölçüm değildi. RFC 10049 §7
hatalı zamanla birlikte geçersiz imzalı deneme yanıtları (grease)
gönderilmesini öngörür. Önceki sıra, bu durumu doğrulanmış kaynak
politikasından ayıramıyordu. Bu yüzden imza, tam paket Merkle ispatı
ve yetki aralığı önce doğrulanır. Sıfır yarıçap protokol hatası;
kriptografik olarak doğrulanmış ama sınırı aşan tarih/yarıçap
`SIGNED_POLICY_DENIED` olur. İkisi de ölçümü durdurur; sınırlar
gevşetilmez. Yeni aday değişen tanıyla tek yeni zincir denemesi
yapar; önceki hatayı otomatik tekrarlama veya imza atlama yoktur.

## P0.55: İmzalı ağ saati ürün bağlantısı

P0.54a Windows testinde üç bağımsız kaynak iki turda 6/6 imza,
5/5 nonce zinciri ve 15/15 nedensellik kontrolüyle geçti; tanısal
kesişim vardı, güven paylı toplam zarf genişliği 21 saniyeydi.
Ürün aynı doğrulayıcıyı ve transportu `services/` altından kullanır;
eski QA girişleri aynı uygulamayı çağırır.

Ayarlar > Kişiselleştirme > Konum ve zaman bağlamında **İmzalı ağ
saatini bu oturumda aç** ayrı bir seçimdir. Eski imzasız NTP yalnız
kullanıcının ayrı seçimiyle etkinleşir; birini seçmek diğerine
otomatik düşmez. İmzalı ölçüm arka planda sınırlı çalışır ve ayar
durumu ölçüm tamamlanırken okunabilir. İzin kapatılırsa sabit ağ
işçisi iptal edilir; yeni sorgu veya eski sonuç uygulaması yoktur.
Konum/zon profili isteğe bağlı yerel kaydedilir; ağ izni veya zaman
örneği saklanmaz. Kaynak IP ağ sağlayıcısınca doğal olarak görülür;
konum etiketi ve sohbet verisi gönderilmez.

Sohbet ve doğrudan saat cevabı, üç bağımsız imzalı kaynak ve
yukarı yuvarlanmış belirsizlik bilgisini taşır. Saat dilimi
ayrı çevrilir; imzalı aralık yerel gece yarısını geçerse kesin
tarih uydurulmaz. PC duvar saati veya sistem/güvenlik saati otoritesi
değildir. Bağımlılıklar portable Windows manifestinde resmi
PyPI wheel URL, SHA-256, ABI, boyut ve lisanslarıyla pinlenir.
Linux ortamında aynı sürümler yoksa özellik güvenli biçimde
kullanılamaz; kendiliğinden kurulum yapılmaz. Canlı paket kabulü
`[signed-time-product-qa]` işaretli tam kaynak adayında yapılır;
başarısız canlı ölçüm geçerli paket kabulü olarak raporlanmaz.


## P0.55b: Modelden bağımsız saat ve konum sohbeti

- Açıkça tanımlı Türkçe/İngilizce saat, tarih ve konum soruları
  (ör. “Saat kaç?”, “Sunucuda saat kaç?”, “Neredeyim?”) Otomatik/Sohbet
  modunda doğrudan yerel bağlam hizmetine gider. Ollama kurulu veya etkin
  olmak zorunda değildir; model yükleme, model listesi ya da çıkarım yapılmaz.
- Bu özel yol yalnız geçerli eşleştirilmiş oturum ve sohbet yetkisiyle,
  tam eşleşen sorular için kullanılabilir. Dosya/not ekli, özel üretim
  ayarlı, Reason veya Çalışma talepleri normal model kapısından geçer.
  Zaman ölçüm izni veya kullanıcı/makine profili yoksa doğru değer
  uydurulmaz. Önceden açıkça verilmiş, oturuma özel ağ izni dışında ağ
  ölçümü başlatılmaz.
- Kullanıcı ve makine dönüşümleri ayrı; geçerli imzalı tahmin yanıtında
  belirsizlik belirtilir. Yerel yanıt normal sohbet geçmişinde atomik
  saklanır, aynı istek kimliği yeniden çalışmaz. Şema 12, kaynak
  bilgisini (`local-time-context` veya `ollama-local`) ekler; şema 11
  ve önceki mantıksal yedekler eski kayıtları koruyarak okunur.
- Logo: Nova10 simgesi gerçek Windows PE kaynağı, yerel ICO/SVG ve
  sistem tepsisi ile web arayüzünde ortak; 16–256 piksel dokuz
  ICO çerçevesi, gerçek native piksel karşılaştırması ve dosya hash'i.
  Önceki ayrı logo adayı native CI 4/4 doğrulanmıştır; fiziksel kullanıcı
  bilgisayarı kabulü ayrı kalır.
