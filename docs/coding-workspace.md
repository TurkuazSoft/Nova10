# Nova10 kod çalışma alanı — P0.46

Kullanıcı talebi: yapay zekânın kendi çalışma klasöründe kod ve dosya oluşturup test etmesi.

## İlk adım: dosya oluşturma ve kontrol

- Gerçek yerel Ollama sohbetindeki kod bloğunda **Çalışma klasörüne kaydet** açılır.
- Dosya adı girilir; **Yeni dosya oluştur ve kontrol et** tıklanır. Model çıktısı yalnızca bu kullanıcı işlemiyle dosyaya yazılır; sohbet tek başına yan etki yapmaz.
- Nova10 portable paketinin kökünde, `runtime/` ve `app/` dışında ayrı `workspace/coding/<conversation-id>/<artifact-id>/` oluşturulur. Her kaydetme yeni benzersiz dizindir; aynı adlı dosya öncekinin üzerine yazılmaz. Gerçek UTF-8 baytları ve SHA-256 doğrulanır; ekranda Nova10 köküne göre yol gösterilir.
- Python için yalnızca sözdizimi/derleme, JSON için sözdizimi doğrulaması yapılır. Başka dillerde çalışma testi NOT_RUN. Hatalı kaynak da inceleme ve düzeltilmiş kopya oluşturmak için saklanır. Bir PASS programın doğru çalıştığı anlamına gelmez.
- 16 KiB/dosya, 64 dosya/sohbet, 128 sohbet klasörü; düz dosya adı ve sınırlı uzantı. Mutlak yol, traversal, Windows aygıt adları, link/reparse yönlendirmesi, yetkisiz HTTP ve bilinmeyen sohbet reddedilir. Uygulamanın kendi runtime kökü dışında kullanıcı veya model tarafından yol seçilmez.
- Otomatik yükleme, import, işleyici çalıştırma, shell, dış ağ, sistem dosyaları ve AURA yetkisi yok. Kullanıcı dosyaları taşımadan/silmeden yeni pakete geçebilir; SQLite yedeği bu ayrı fiziksel çalışma klasörünü içermez, ayrıca yedeklenmelidir. Silinen sohbetin dosyaları otomatik kaldırılmaz. Önceki deneysel `runtime/workspace/` varsa dokunulmaz; yeni kayıtlar yalnız kökteki `workspace/` altında oluşturulur.

## Sonraki aşamalar

1. Çok dosyalı görev çalışma alanı; modelin yapılandırılmış dosya önerisi, açık kullanıcı kapsamı, revizyon/diff ve hash'li manifest. 
2. Rust denetiminde ayrı çalışma işlemi; Windows/Linux gerçek OS izolasyonu, ağ kapalı, yalnız görev dizini, izinli runtime, süre/çıktı/kaynak sınırları ve işlem ağacı kapanışı. Python model çıktısı yetki kaynağı değildir. 
3. Otomatik test ve düzeltme çevrimi: kullanıcı görevi üzerine ayrı yetkili adım, gerçek exit code ve log, dosya değişikliği/önceki sürüm korunumu. Gerçek Windows/Linux izolasyon kabulü olmadan model kodu çalıştırma etkinleştirilmez.

Mevcut çalışma alanı dosya oluşturma ve statik kontrol sunar, native kod çalıştırma sandbox'ı değildir.

## P0.49: Çok dosyalı paket ve revizyon

Birden fazla dosya isteyen sohbet için model, `nova10-files` etiketli JSON
kod bloğunda `{"files":[{"path":"src/main.py","source":"print(1)"}]}`
önerisi sunabilir. **Dosya paketini hazırla → Dosya değişikliklerini önizle**
yalnız doğrulama yapar; **Yeni revizyonu kaydet** tam önizleme özetini
onaylar. Her yeni revizyon aynı sohbetin bağımsız kimliğine kaydolur:

`workspace/coding/<conversation-id>/<revision-id>/files/`
ve `manifest.json`.

Önceki revizyon seçilmişse değişmeyen dosyalar korunur. Yalnız öneride
ayrıca belirtilen `remove` listesindeki var olan dosyalar yeni revizyondan
çıkarılır; eski revizyon asla değiştirilmez. Farklar ve sözdizimi sonuçları
önizlemede görülür. Önizlemeden sonra değişen öneri veya önceki kayıt
özeti yeniden onay ister. Manifest, her dosyanın yolu, bayt sayısı, SHA-256,
sözdizimi sonucu, önceki manifest ve önizleme özetini içerir. Kısmi kayıt
hatasında yalnız yeni geçici klasör kaldırılır.

Kapsam: en fazla 8 dosya/revizyon, 16 KiB/dosya, 64 KiB toplam,
en fazla dört yol bileşeni, aynı konuşmaya ait önceki revizyon; büyük/kötü
JSON, yinelenen anahtar, Windows aygıt adı, link, yol geçişi, case çakışması
ve bütünlük bozulması reddedilir. Önceki tek dosyalı çıktı korunur; SQLite
yedekleme ve runtime klasörü değişmez. Model sohbet yanıtı mevcut 16 KiB
sınırını korur; büyük projeler ayrı revizyonlarla ilerler.

Bu aşama hâlâ pasif kaynak kayıt/önizleme işlemidir. Model çıktısı
çalıştırılmaz. Gerçek native, ağsız, izole kod yürütme ve tekrar/düzeltme
döngüsü ayrı kabul kapısına tabidir.
