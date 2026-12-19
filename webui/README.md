<!--
Dosya Yolu: REPO_ROOT/webui/README.md
Amac: Nova9 WebUI kaynak aktarimini ve Nova10 entegrasyon sinirini izlemek
Modul - Markdown
Version: 0.2.0-preview
Aciklama: Taslak kaynak aktarimi; production veya runtime kabul kaniti degildir
Bagimli Oldugu Katman: View | Controller | Service
-->
# NOVA10 WebUI - kaynak revizyonu

## Kapsam ve kaynak (ilk aktarim kaydi)
GOAL: Mevcut Nova9 web deneyimini Nova10 urunune yeniden yazmadan aktarmak.
CANONICAL_ENTRYPOINT: nova10; bu dizin bagimsiz production uygulama degildir.
BRANCH: feat/nova9-revision, PR #4. Onceki Nova10 cekirdegi korunur.

Kullanici onayli Nova9 web uygulama kaynak snapshot'i:
`14e5150930f68533e0553b7b583265bca65776eb` (integration/docker-only-20261026).
36 UTF-8 kaynak, config, lockfile ve test dosyasi aktarim oncesi Git blob SHA
ile karsilastirildi (36/36). Eski Docker deployment, nginx config, preview
HTML, eski paketleme script'i, README, ozel backend/veri/kimlik bilgileri
aktarilmadi. Nova9 salt okunur kaldi. Bu port mevcut Python/Rust
runtime, memory, authority, IPC ve mevcut loopback review endpoint'ini degistirmez.

React/TypeScript/Vite, mevcut bileşen yapisi, sohbet/proje, model merkezi,
hafiza yonetimi, admin, hesap ayarlari ve mevcut CSS tasarimi korunur.
NOVA10 marka/tema cookie adi, CSRF header adi ve bagimsiz gelistirme portlari
(5174 ve 4174, loopback, strictPort) uyarlanmistir. Eski Nova9 kurulum ve
yedekleme komutlari arayuzden cikarildi. Oturum sorgusu gecici UI kontratinda
`product: "nova10"` bekler; eslesme yoksa arayuz yetkili duruma gecmez.
Recovery formu ancak bu urun oturum cevabi dogrulanirsa acilir. Bu istemci
kontrolu sunucu auth/authz veya guvenli session kaniti degildir.
API istekleri same-origin; Vite proxy veya production server eklenmedi.

Eski Nova9 API kontratlari bir sonraki entegrasyon fazinin referansidir:
- /api/auth/*: Nova10 oturumu, kimlik, CSRF ve recovery.
- /api/conversations*, /api/chat*, /api/projects*: sohbet ve proje.
- /api/memories*: Nova10 memory repository, consent ve forget.
- /api/models*, /api/discovery*: model adapterleri ve katalog.
- /api/settings, /api/admin/*: yonetim ve kullanici tercihleri.

Bu endpoint'lerin Nova10 backend'inde uygulanmis oldugu iddia edilmez.
Mevcut uygulama cekirdegi veya Nova9 server'ina dogrudan proxy eklenmeyecek.
Gercek parola veya kullanici verisiyle denemeyin. Eski Nova9 DB, cookie,
token ve oturumlar aktarilmayacak. Yetkili model/worker eylemleri ayri
Rust authority ve yerel operator onayini gerektirir.

## Odakli dogrulama (2026-12-19)
Node v24.24.0, npm 11.21.3, Linux. Kaynak taramasinda sinirli secret/path
kaliplari ve lockfile kontrol edildi; kapsamli guvenlik denetimi degildir.
Vite 7.3.7 icin npm audit kritik GHSA-p4f5-76q4-ffq7 bulgusu raporladi.
Ayni major yamali 7.3.8 tam surumune gecildi; lock npm ile yeniden uretildi.
71 lock kaydi npm registry ve SHA-512 integrity degeri icerir.

- `npm ci --ignore-scripts --no-audit --no-fund`: PASS.
- `npm run check:contracts`: PASS (statik kontrat).
- `npm run test:unit`: 2/2 PASS (tarih gruplama).
- `npm run typecheck`: PASS.
- `npm run build`: PASS (54 modul).
- `npm audit`: 0 raporlanan vulnerability, tarama anindaki veri.
- Browser E2E, session negatif testleri, auth/backend, PostgreSQL, kalici
  hafiza, model ve runtime esdegerligi: NOT RUN.
- Tam CI, dependency lisans/SBOM, production guvenlik ve paketleme: NOT RUN.

Derlenen dist/node_modules dosyalari commit veya release edilmez.
Mevcut iki tema korunmustur; guncel merkezi tema/erisebilirlik ve
surum metadata kontrati urun entegrasyonunda ayrica tamamlanacak.

## Sonraki sira
1. Kanonik nova10 runtime ile ayni-origin, sunucu kontrollu WebSession;
   Host/Origin/CSRF/ayri kimlik ve yetki negatif testleri.
2. Sohbet/proje API adapteri; sahte kayit veya onaysiz model eylemi yok.
3. MemoryManager -> mevcut Nova10 memory servisleri; Repository Pattern,
   PostgreSQL adapteri ve SQLite uyumlulugu; veri tasima ayri kabul.
4. Model merkezi, AURA ve Goal/Action Ledger entegrasyonu.
5. Gercek browser ve Windows/Linux runtime dogrulamasi, toplu CI,
   guvenlik/licensing; kullanici onayli merge/release.

Ana urun plani: [Nova9 revision](../docs/nova9-revision.md).


## WebSession checkpoint - 2026-12-19

GOAL: Kanonik nova10 run uzerinde ayni Control Plane listener'inda
yalnizca yerel WebUI oturumunu acmak. Workspace data API'leri henuz kapali.
Kapsam: /, exact /assets/* allowlist, /api/auth/me, /api/auth/login ve
/api/auth/logout. Eski Nova9 parola/recovery API'si yok; ustteki kaynak
aktarimi notlari tarihsel kayittir. Mevcut /v1 bearer ve /memory/review
onay akislari ayridir; browser cookie'si native authority degildir.

Gelistirme opt-in: webui dizininde kilitli npm kurulumu ve build yapildiktan
sonra normal kanonik nova10 run icin `NOVA10_WEBUI_ENABLED=1` ortam ayarini
yerel operator belirler. Interaktif stdin/stderr ve paket config'i gerekir.
`run --once`, native-owned stdin pipe / experimental-auth ve headless
calistirmada acilmaz. Bu modlar icin pairing henuz baglanmadi. Varsayilan
runtime davranisi degismez. Ayri port, proxy, ikinci CLI veya Docker yok.
Gercek CLI/runtime baslatmasi bu checkpoint'te NOT RUN.

Readiness ardindan terminalde 5 dakika gecerli bir kod ve secret-free
URL gosterilir. Kod URL, JSON stdout, dosya ve uygulama loguna yazilmaz.
Terminal kaydinin da operator tarafindan korunmasi gerekir. Sekiz yanlis
deneme, tek kullanim, 15 dakikalik oturum, clock rollback ve stop/restart
iptali. Kodun ve cookie'nin depolamasi hash; CSRF yalniz bellek ve
same-origin response. Cookie HttpOnly/SameSite=Strict, /api/ kapsaminda.
Numeric loopback HTTP taslagi oldugundan Secure flag/TLS yoktur.
Cookie port izolasyonu saglamaz: yerel kotu niyetli uygulama veya ayni
host portundaki kotu niyetli servis threat model disinda degil,
production kabulunde ayri cozum gerekir. Bu taslak session'a hicbir
workspace read/write, admin, memory, model veya native grant verilmez.
Uzak ag erisimi, reverse proxy ve cok kullanicili login desteklenmez.
Exact Host/Origin, Fetch-Site, bounded body, duplicate header/cookie,
no-store ve CSP kontrolleri vardir; browser security audit yerine gecmez.
WebUI yalnızca `workspace_ready: true` sunucu kontrati geldiginde eski
Workspace'i acar; bu asamada backend false ve permissions [] dondurur.

Yerel kanit: Python unittest WebWorkspace 11 test, mevcut memory review
10 test; React static contract, Vite build, 2 tarih unit testi. Gercek
loopback HTTP kullanildi, native controller test double idi. Browser E2E,
tam Python composition, Rust CLI feature, Windows ve toplu CI NOT RUN.
Security owner: proje operatoru. Data: sentetik test, terminal kodu/oturum
credential; private runtime ve production veri testte kullanilmaz.
Siradaki: oturum kapsaminda sohbet/proje API adapter ve veri yetkilendirme;
memory ve model/native authority ayrimi korunacak.
