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
