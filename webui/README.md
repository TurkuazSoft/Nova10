<!--
Dosya Yolu: REPO_ROOT/webui/README.md
Amac: Nova9 WebUI kaynak aktarimini ve Nova10 entegrasyon sinirini izlemek
Modul - Markdown
Version: 0.3.0-preview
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
Bu tarihi arayuz kaydinin iki temasi P0.08 ile uc palete ve otomatik
cozumleyiciye genisletildi. Guncel davranis icin asagidaki P0.08 kaydina bak.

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

## Workspace proje/sohbet kayitlari - 2026-12-19

GOAL: Aktarilan sohbet ve proje ekranlarini gercek yerel kayitlarla baglamak;
model gateway, native action, memory disclosure ve ayri hesap yetkisi yok.
Eski WebSession checkpoint tarihsel kayittir. Yeni kontrat:
- Pairing login JSON cevabi bir defa proof (csrf) verir. HttpOnly cookie
  ve React bellegindeki proof tum veri okuma/yazma ve /api/auth/me icin
  zorunlu. Cookie tek basina /me proof veya veri alamaz. Proof storage,
  URL, log veya kalici dosyada tutulmaz. Reload/yeni sekme yeniden esleme
  gerektirir; su an yeni kod icin interaktif runtime yeniden baslatilir.
- Logout, expiry, restart ve yeniden issue deny; veri cagrilari session
  kilidi ile serialize. Yerel portlar arasi cookie paylasimi icin
  cookie-only replay testi var. Local process/browser compromise veya
  TLS/network/multi-user isolation cozumu degildir; loopback opt-in kalir.
- WorkspaceRepository port + SQLiteWorkspace adapter, ayri
  OS Nova10 data/workspace/workspace.sqlite3. PostgreSQL adapter
  **bekliyor**; bu DB memory DB'si veya Nova9 verisi degildir. Windows
  ACL ve symlink/TOCTOU ile tam platform kabul testleri bekliyor.
- Proje create/list/rename/description/summary/pin, onayli silme.
  Proje silme bagli sohbetleri silmez; transaction ile bagini kaldirir.
- Sohbet create/list/title/pin/archive/summary/project move, onayli
  delete, detail/export. Yeni sohbet bos kayit olarak gercek DB'ye
  kaydedilir. Model bagli degil; mesaj yazimi, model yaniti ve devam
  sohbeti aktarimi yok. Search mevcut messages tablosunu gercek SQL
  ile arar; Turkce Unicode case-fold gelistirmesi daha sonra.
- Limitleme: 100 proje, 200 sohbet, 16 KiB bounded request, 256 byte
  login, read/export 200 mesaj ve 256 KiB text; unknown schema reddi.
  Yeni UI session yalniz chat.use/projects.view; settings/admin,
  /api/chat, /api/models, /api/memories ve native /v1 yetkisi yok.
- UI eski tasarim ve contract'lari korur; bos sohbet kaydi acma eylemi
  ve model baglantisi bekleniyor durumu gorunur. Model/permission
  olmadan fake yanit veya automatic memory yok.

Yerel test: 11 WebSession, 6 workspace persistence/HTTP, 10 eski
memory review testleri (27/27); Vite build 54 modul, static contracts ve
2 tarih unit testi. Gercek HTTP/SQLite gecici fixture; native controller
test double. Tam runtime, browser E2E, PostgreSQL, Windows ve production
guvenlik NOT RUN. Mevcut CI'ya workspace test modulu eklendi.
Siradaki: gercek memory servislerine explicit principal/project
membership ve consent eslemesi, PostgreSQL adapter; sonra model
inference ve AURA. Yerel WebUI proje ID'si memory project membership
veya model aktarim izni degildir.

## Real canonical product smoke (2026-12-28)

From a clean checkout on Linux with the pinned Rust toolchain and trusted
Python dependencies, build the existing UI and default CLI; then run the
repeatable, disposable runtime integration test:

```sh
cd webui
npm ci --ignore-scripts --no-audit --no-fund
npm run build
cd ..
cargo build --locked -p nova10-cli
python3 -B tools/verify_product_smoke.py --binary target/debug/nova10
```

The test requires unused loopback port 8766, creates its own temporary
Nova10 data root, and starts the canonical CLI twice through a test PTY.
No actual user data, pairing code or cookie is written to a report.
Real HTML/assets, one-use pairing, cookie-only denial, project/sohbet
persistence across restart, confirmed deletion and logout were verified.
The first run exposed a Linux TIME_WAIT restart issue. The fix permits
Linux address reuse only and rejects simultaneous listeners; Windows
socket behavior remains unchanged. No real browser, model inference,
external effect or production security qualification in this checkpoint.

[Full-checkout verification receipt](../docs/product-smoke.md).

## P0.04: explicitly opt-in test chat

The current local workspace accepts test chat only if the interactive
operator explicitly sets `NOVA10_WEBUI_CHAT_FIXTURE=1` in addition to
`NOVA10_WEBUI_ENABLED=1`. It is not an AI model. Ask/Auto test messages
and response receipts are stored atomically in the existing local
SQLite database; repeat request IDs do not duplicate messages and the
stored conversation is authoritative. Model inventory and result
polling require the existing session proof. The default still does
not enable chat or any external provider. No native tool grants,
automatic memory, Work execution, or PostgreSQL adapter. See the
[actual product/browser verification receipt](../docs/product-smoke.md).

## P0.05: local text model gateway (opt-in)

In an interactive terminal, start a trusted local-only Ollama instance
with cloud disabled and an already installed local model. Nova10 uses
only the explicitly selected tag on `127.0.0.1:11434`; no automatic
model pull or external fallback. Set the following in the terminal
that launches the **existing** canonical Nova10 CLI (replace the
example model tag with the installed local tag):

```powershell
$env:NOVA10_WEBUI_ENABLED = "1"
$env:NOVA10_WEBUI_OLLAMA_MODEL = "<installed-model:tag>"
Remove-Item Env:NOVA10_WEBUI_CHAT_FIXTURE -ErrorAction SilentlyContinue
.\nova10.exe run --app-root "<Nova10 checkout root>" --python "<Python executable>"
```

The model appears as the configured tag; installation is checked before
each request. Use a new conversation rather than mixing fixture
history with a real model. Only Ask/Auto are enabled. The recent seven
complete turns and new question form the bounded context; no tools,
automatic memory capture or Work execution. One job runs at a time;
a completed response and its user message are saved together. A failed
or interrupted response is not marked as saved. Existing SQLite
records survive migration. Default behavior remains disabled unless
the operator sets the model variable explicitly. Never set the
fixture and model variables together.

The provider protocol was exercised end-to-end using an isolated
synthetic HTTP server with real CLI, browser and database. Actual local
LLM inference and Windows acceptance are still outstanding.
[Verification receipt](../docs/product-smoke.md).

## P0.06: accessible authorized memory

Hafıza is now a separate sidebar entry for the existing local
host-approved memory scope, not a general settings or admin permission.
A normal pairing does not show it. List metadata, independently allowed
detail content, named slot creation, correction and forget remain
subject to their existing operation-specific grants, fresh revision
checks and explicit confirmation. If revoked, the menu and page close
after the next permission check (including a denied request).
The selected chat folder does not change the granted memory project.
Stored memories are not automatically shared with the model.

For an already enrolled Windows principal and active memory project
membership, the existing interactive scope selection can be requested
with `NOVA10_WEBUI_MEMORY_GRANT=interactive`, in addition to the
existing WebUI opt-in and explicit memory storage configuration.
The exact scope still requires terminal EVET confirmation. See the
first-use flow below instead of manually inserting records or bypassing the identity gate.
See [memory identity and grant contract](../docs/project-memory-integration.md)
and [actual browser receipt](../docs/product-smoke.md).


## P0.07: first local Windows memory setup

Use the existing **default** Nova10 CLI on the physical Windows console
(not RDP, service, non-interactive invocation or experimental native worker).
Build the WebUI and default CLI with the existing locked commands first.
From the verified checkout, use the trusted absolute Python executable:

```powershell
$env:NOVA10_WEBUI_ENABLED = "1"
$env:NOVA10_WEBUI_MEMORY_STORAGE = "1"
$env:NOVA10_WEBUI_MEMORY_GRANT = "enroll"
Remove-Item Env:NOVA10_WEBUI_CHAT_FIXTURE -ErrorAction SilentlyContinue
Remove-Item Env:NOVA10_WEBUI_OLLAMA_MODEL -ErrorAction SilentlyContinue
.\target\debug\nova10.exe run --app-root "$PWD" --python "<trusted Python executable>"
```

The storage flag is a process-only opt-in to the existing database; the
bundled default remains false and YAML is not modified. No model required.
The first terminal prompt shows the new random memory-only identity and
empty project. Type **EVET** only if you want the durable local registration.
Choose the project number; for the empty project, type a named slot such
as `user/tema` or `project/hedef` (comma-separated if necessary).
Leave semantic search blank if not configured. A second, independent
EVET prompt grants only that displayed browser scope. Pair using the
one-use code in the terminal; choose Hafıza and the approved slot and
create the record. A normal pairing does not have memory access.
The browser never supplies the SID, project membership, or a general
authority grant. New slots can be edited/forgotten after a new explicit
scope includes their existing record IDs.

For later launches use `NOVA10_WEBUI_MEMORY_GRANT=interactive` with the
same storage opt-in; no new identity is created. The enroll mode detects
an existing active account and does not alter it. Revoked/inactive
enrollment or conflicts are not automatically recovered. Selecting an
existing project uses the prior exact membership, not a chat folder.
Cancellation of the second prompt leaves durable enrollment intact but
does not grant memory to the browser. Closing/re-pairing requires fresh
scope. The local Windows account gate also denies remote/other OS use.

After stopping Nova10, remove the process environment opts if no longer
wanted:

```powershell
Remove-Item Env:NOVA10_WEBUI_MEMORY_GRANT, Env:NOVA10_WEBUI_MEMORY_STORAGE -ErrorAction SilentlyContinue
```

Real browser/SQLite and synthetic Windows observation have been tested
on Linux; physical Windows enrollment and actual installed local model
remain separate acceptance gates. No unsupported OS fallback, database
editing instructions, model sharing, admin or Work tool authority.

## P0.08: BURAK-THEME-001 automatic appearance

Open the ordinary local account menu → **Tema ve Görünüm**. Personal
server settings and administrator access remain separately denied; the
same appearance panel is reused from settings if that permission exists.
No new account, route, database or server write is required.

- **Otomatik (Varsayılan):** local device time, 07:00 inclusive through
  19:00 exclusive is Açık; outside is Koyu. Pick a time-based schedule
  including intervals that cross midnight. Invalid/equal times never replace
  the previously saved schedule.
- **Sistem tercihi:** tracks actual browser OS media preference if
  supported. If unavailable, a visible notice explains the fallback to
  the valid time schedule. Resume, local time changes, timezone/DST and
  system appearance changes re-evaluate without reloading the page.
- **Açık, Koyu, Turkuaz:** independent manual choices; automatic events
  do not change them. Existing macOS/Windows 11-inspired neutral and
  Turkuaz color tokens retained. Legacy valid manual preference migrates.
- Appearance cookie stores only the selection, method and two times;
  no chat, model, identity, permission or token fields. The reset button
  resets only appearance. If the browser blocks persistence, a warning
  explains the in-session change.

The dialog uses native keyboard focus and Escape dismissal, restores
focus to the account menu, and preserves draft/selection on automatic
theme changes. No broad account-settings grant is needed. Actual
Chromium UI checks use the real CLI and SQLite/loopback workspace
with controlled browser clock/media fixtures; no native Windows or
actual model acceptance is implied. Run the existing tests:

```sh
cd webui
npm run test:unit
npm run check:contracts
npm run build
cd ..
python -B -m tools.verify_browser_smoke --binary target/debug/nova10 \
  --chromium /trusted/chromium --fixture-chat --theme
```

No new application entry point. Windows portable packaging and real
Windows/model acceptance remain separate.

## P0.11a — Local personal settings

The imported SettingsCenter is now connected to the existing paired workspace
and SQLite repository (workspace schema v4). Ordinary pairing exposes only
`settings.personal` in addition to existing workspace grants. The persisted
display name, UI scale (100/110/125/150) and chat-bubble preference are scoped
to this single local workspace, not an provisioned account or native
principal. The existing browser appearance controls remain browser-local.
GET/PATCH /api/settings require the same cookie + in-memory CSRF proof and
same-origin request boundary as other workspace routes. PATCH accepts exactly
one validated field, and the stored default-model field cannot be set to an
unverified model. Schema v1/v2/v3 upgrades are transactional and preserve
existing projects, conversations and chat receipts. Old binaries reject
schema v4; do not downgrade by editing the database version.

The original Genel, Arayüz, Hesap, Veriler, Kişiselleştirme and Hakkında
sections are visible. Password, recovery, model selection, SMTP/admin and
memory access are explicitly unavailable unless their separate capabilities
are supported; no admin or native grant is created. The default double-click
profile still has no active model. Model inventory/explicit local activation
is the next product milestone, not a fake or preselected model.

Regression: browser viewport-relative sizes are divided by the saved UI zoom
to avoid the scaled workspace/dialog extending beyond the viewport. Existing
theme settings and palette policy are unchanged.

## P0.11b — Choose an already installed local model

Start and pair Nova10 normally. Open **Ayarlar → Genel → Model Merkezi**.
Click **Kurulu modelleri listele**, pick an installed local model and click
**Bu oturum için etkinleştir**. Then return to Sohbetler. This is limited to
Ollama on 127.0.0.1:11434; no installation/download, external model or tool
execution. Empty inventory is distinct from Ollama being unavailable. A
new pairing/restart requires explicit selection again; a changed model
digest requires re-listing, and an active chat must finish before changing
models. Replies persist in the local workspace, not model activation.
