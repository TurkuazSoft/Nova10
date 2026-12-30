<!--
Dosya Yolu: REPO_ROOT/docs/admin-knowledge-roadmap.md
Amac: Kullanici ile yonetim ayrimi, belge ve bilgi tabani kabul plani
Modul - Markdown | Version: 0.1.0
Bagimli Oldugu Katman: WebUI | Workspace | Authorization | Document
-->
# Nova10 — Yönetim Merkezi ve Bilgi Tabanı

30 Aralık 2026, kullanıcı talebi. Referans: [BURAK-ADMIN-001 aday
standardı, PR #47](https://github.com/TurkuazSoft/DevStandards/pull/47),
pin `26e7ffb4a3cd1286cb49416ed83232fe3724a6f4`; merkezi aktif
v3.6.0 değişmedi. Open WebUI [admin/user settings](https://docs.openwebui.com/getting-started/quick-start/settings/),
[document settings](https://docs.openwebui.com/features/knowledge/document-settings/),
[knowledge bases](https://docs.openwebui.com/features/knowledge/knowledge-bases/)
bilgi mimarisi referans; kod, marka ve üçüncü taraf ürün tasarımı
kopyalanmaz.

## Gerçek mevcut kaynak ve yetki matrisi

- `AdminPanel.tsx`: gerçek web-admin Genel/Kullanıcılar/Model Merkezi,
  parola onaylı hesap açma/onay/bekletme; native OWNER değildir.
- `SettingsCenter.tsx`: kişisel tercih, local model seçimi, model
  kataloğu/sağlayıcı, SMTP, zaman/konum, hafıza ve workspace yedeklemesi.
- `WebWorkspaceController` masaüstü paired grant: models.select,
  models.portable, models.acquire, models.providers ayrı ayrı.
  Web-admin `admin.panel.view` DEVREDİLMEZ; gerçek Windows kabul
  testinde paired oturum bu izne sahip değildir.
- `ProjectFiles.tsx`, WorkspaceData ve SQLite mevcut kapsamlı
  metin dosyası depolaması (TXT/MD/CSV/JSON/LOG); P0.41'de per-turn
  sınırlı metin eklentisi. PDF/Office parse, OCR ve vektör indeks
  hazır değil.

## P0.78a — ilk gerçek ayrım (mevcut bileşenler)

Kullanıcı Ayarları: Genel (kişisel model etkinleştirme), Arayüz, Hesap,
Veriler (kendi workspace yedeği), Kişiselleştirme, Hakkında.
Yönetim Merkezi: capability bazlı Motor, Model Kataloğu ve Model
Sağlayıcıları; gerçek web-admin için mevcut Kullanıcılar, Model
Merkezi ve SMTP. Tek AdminPanel, ortak kod, değişmeyen endpoint ve
depolama; listeleme artık gizlice motor kurulumu başlatmaz, açık
motor hazırlama düğmesi yönetim yüzeyindedir. Katalogdan model
etkinleştirme kişisel ayara döner. User/admin/native OWNER
birbirine dönüştürülmez. Menü görünürlüğü izin yerine geçmez.

P0.78a kabul: gerçek Chromium + mevcut paired loopback fixture ile
kullanıcı/masaüstü yönetim yüzeyi ayrımı, Users/SMTP yokluğu, motor
hazırlama explicit, sağlayıcı anahtarları bağımsız, tema ve model
katalog işlemi korunur. Eski gerçek web-admin hesabının server
guard'ları aynen korunur; native Windows paket ve son kullanıcı
makinesi ayrı. Zaman bağlamı mevcut atomik kullanıcı+makine profil
API'sini kullanır: bu fazda yeni yetki veya state migration yok;
bir sonraki ayrımda mevcut kayıtları koruyan kapsamlı machine/user
state ve API migration tasarlanır. Kişisel workspace yedeği genel
sistem yedeği olarak gösterilmez.

## Sonraki aşamalar

1. Sistem Genel ve kullanıcı/makine zaman-bağlam ayrımı: mevcut
   capability ve auth modeli ile ayrı veri kapsamı, geri dönüş;
   gerçek işlev yoksa menü gösterme.
2. Belgeler: kullanıcı seçimiyle PDF metin çıkarımı; sayfa numarası,
   dosya hash, boyut/sayfa/timeout sınırı, güvenli ayrı portable
   parser; PDF aktif içerik veya gömülü kod çalıştırılmaz.
   Scanned PDF ayrı OCR seçeneği ve gerçek test; görüntüden metin
   yoksa başarılı denmez. DOCX/XLSX ayrı doğrulama.
3. Bilgi Tabanı: yalnız izinli yerel içerik, tekrar önleme (hash),
   belge/sayfa-parça kimlikleri, indeksleme ve yeniden indeksleme,
   SQLite exact OEM araması + seçilebilir embedding/RAG, kaynak
   gösterimi ve düzeltme sürümleri. RAG yeniden model eğitimi değildir.
4. Kişisel görev ekranı: bağlı bilgi tabanı/dosyadan kaynaklı soru,
   ayrı Bilge tamamlama/çeviri kullanım modu; hiçbir belge veya prompt
   tool, OS, web-admin ya da native OWNER izni vermez.
5. Araç ve sistem yönetimi: yalnız gerçek çalışan backend özellikleri,
   yerel model varsayımı, cloud erişim ayrı yetki/veri/ücret onayı,
   owner-native işlemler mevcut güvenli kapılarda, geri alma ve
   sürüm/CI kanıtı. Workspace ve portable bağımlılıklar ayrıdır.

Üretim yayını, ana dal birleştirme, kullanıcı makinesinde gerçek
kurulum veya PDF okuma/indeksleme bu plan ile tamamlandı sayılmaz.

### P0.78a yerel kabul kanıtı

P0.77b exact CI 52720183594 4/4 ve artifact 18228607291
SHA256 579479e6fa9be08d93754130f62b515cf040774d33535139e927f70e20938a3f
doğrulandı. Gerçek Windows Qwen3/Gemma3 ürün conversion runner,
candidate reuse, duplicate denial, local Ollama inference, owned
parent/child cancellation, mevcut modellerin korunması PASS. Resmî
gated ağırlık NOT_RUN.

İlk yönetim ayrımı: 52 WebUI unit, TypeScript/Vite ve static contract
PASS. Resmî Chrome for Testing 151.0.7922.34 ile gerçek rebuilt React
+ paired loopback synthetic model/HTTP smoke iki modda (normal
eşleştirme ve desktop otomatik handoff) PASS. Ayrı admin/user
navigasyonu, paired kullanıcıda kullanıcı/SMTP admin seçeneklerinin
yokluğu, bağımsız sağlayıcılar, explicit motor hazırlama, Kıvılcım/
Nemotron katalog ve mevcut indirme/yerel kopya/kişisel aktivasyon
kontrolleri, mobil taşma ve temalar geçti. 82 odaklı Python testi,
eklenen doğrudan admin API negatif testiyle son 19 kontrol PASS.
Test Windows native ve gerçek kullanıcı hesabı kabulü yerine geçmez.
DevStandards #47 yerelde 114 dosya + 9 unit PASS; dört merkezi hosted
Windows job adımı/logu başlamadan FAIL (kök neden doğrulanamadı);
merkezi main ve release değişmedi.
