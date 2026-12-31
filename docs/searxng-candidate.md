<!--
Dosya Yolu: REPO_ROOT/docs/searxng-candidate.md
Amac: Yerel Web Search provider aday davranisi
Modul - Markdown | BURAK DEV STANDARD
-->
# Yerel SearXNG adayı

Resmî [SearXNG Search API](https://docs.searxng.org/dev/search_api.html)
(1 Ocak 2027 kontrolü) bir arama sorgusunu `/search` üzerinden form
verisiyle kabul eder. JSON seçeneğinin instance ayarlarında etkin
olması gerekir; aksi durumda HTTP 403 dönebilir. Sorgu, yerel SearXNG
instance'ının seçilmiş dış arama motorlarına iletilebilir: bu nedenle
yerel bağlantı kullanmak arama sorgusunun tamamen çevrimdışı kalacağı
anlamına gelmez.

İlk aday mevcut Ollama sağlayıcısını değiştirmez. Sadece yönetici
tarafından açıkça doğrulanacak, önceden bilinen yerel SearXNG servisi
için `127.0.0.1:<port>` ve sabit `POST /search` yolu. Port bir tamsayıdır;
URL/host/proxy/redirect, başka kullanıcı verileri, otomatik query
oluşturma, API anahtarı, model komutu ve kaynak sayfasına otomatik
erişim yoktur. HTTP gövdesi yalnız sorgu ve JSON format parametresi.
Mevcut revocable arama yaşam döngüsüne (deadline, socket abort)
uyumlu aday fonksiyon; yanıt limiti 64 KiB, en fazla 64 aday satır,
yalnız 3 geçerli benzersiz HTTPS kaynak; başlık ve snippet ayrı
sınırlandırılır. Sonuç metadata alanları yürütülmez veya model talimatı
olarak değerlendirilmez.

Gerçek loopback HTTP sentetik fixture ile Türkçe form, JSON, kaynak
filtreleme, 403/429, yönlendirme reddi, boyut ve malformed body,
iptalde socket kapaması, timeout ve mevcut Ollama regresyonları.
Henüz gerçek SearXNG instance/harici provider testi yok. Mevcut
Yönetim Merkezi'nde ayrı Web Search provider seçimi ve gerçek yönetici
yetkisi, kullanıcının tek sorgu onayı, explicit egress uyarısı, revoke
ve sayfa okuma SSRF sınırları sonradan birlikte bağlanacak. Genel
kullanıcıya yapılandırma yetkisi veya product authority verilmez.
