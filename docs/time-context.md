# Nova10 zaman, konum ve durum bağlamı — P0.47

Sabit prompt davranış kurallarını tanımlar; değişken saat ve konum burada
sabitlenmez. Kullanıcı yalnız kendi oturumu için yer/UTC farkını seçer.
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
Konum/zaman profilinin yeni oturumda yeniden seçilmesi gerekir. 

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
