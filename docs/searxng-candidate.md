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

## Host-admitted workspace integration candidate

Exact prior adapter CI 53044856403 on fcae0074 passed all six jobs;
the three downloaded artifacts retain the tested platform boundaries.
The next candidate connects the existing WorkspaceResearch lifecycle to
the local adapter. A trusted Python host constructor can supply one
pre-admitted numeric loopback port; the existing product composition
does not supply it by default. No web route may set or change the port,
URL, host or management policy. The paired user can only select a
server-advertised provider for the session, then explicitly send one
query. Provider changes, session revocation and trusted host withdrawal
cancel an active request and fence late results; the existing Ollama
credential path remains unchanged. The UI only offers the local option
when the server advertises it and labels potential external search
egress. No chat, selected source, cookie, key or other data is sent to
SearXNG; no settings or results are persisted automatically.

The real local HTTP fixture exercises the current authenticated
controller, CSRF, session reissue, exact Turkish query, old provider
parity and withdrawal/switch/logout during an actual socket request.
A separate browser smoke scenario uses the exact same controller and
fixture. A paired workspace is not web-admin or native owner. Actual
native/admin-host configuration, ownership of a real SearXNG daemon,
portable service management and live provider testing remain separate
acceptance steps. The default product composition and release are
unchanged.

Developer validation: 29 focused Python and registry tests, locked WebUI build,
56 WebUI unit cases, static contracts and both actual paired Chromium browser
scenarios passed against synthetic providers. The browser binary was obtained
from signed Debian security packages in an isolated test directory, no system
installation. First npm attempt lacked a writable cache; clean isolated cache
and unchanged lock resolved it. Real SearXNG upstream and product admin still
NOT_RUN.
