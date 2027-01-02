<!--
Dosya Yolu: REPO_ROOT/docs/windows-portable-qa.md
Amac: Windows x64 test-only Nova10 portable paket ve kabul kosullari
Modul - Markdown
Version: 0.1.1
Aciklama: Tek kanonik CLI; kaynak, paket ve gercek Windows smoke kaniti
Bagimli Oldugu Katman: Tool | Documentation | Test
-->
# Nova10 Windows x64 — QA portable

**TEST ONLY. Not a production release or signed installer.** This package
is an isolated Windows x64 observation/WebUI candidate, not a native
execution authority grant. No automatic update, model download, live
data migration, credentials, secrets, or production deployment. The
default application entry point is always the same `nova10.exe` observation lifecycle.

## Before launching (Windows 10/11 x64, local console)

Use the ZIP and `SHA256SUMS.txt` from the same verified Actions artifact
and compare the SHA-256 with `qa-receipt.json`. Extract into a new empty
directory. An existing installation is not overwritten. The receipt
binds exact Git source, actual Windows runner, manifest digest, archive
digest and extracted observation smoke; the package manifest lists the
SHA-256 of every payload file. This is integrity, not signing or
production authorization. The package uses the official embedded
CPython 3.14.11, PyYAML 6.0.5 and psutil 7.2.2; no system Python, Node or
Rust toolchain should be needed after successful packaging. Windows OS
UCRT/system components remain required. No dependency download at launch.

**Normal test:** Double-click `nova10.exe` in the extracted folder.
Nova10 registers an icon in the Windows notification area and opens the
local browser automatically; no code entry is required. A console created
exclusively for the launcher and runtime is hidden after tray registration.
An existing PowerShell/cmd window is never hidden. Double-click the tray
icon or choose **Nova10'u Aç** to open/re-pair; choose **Çıkış** to stop
the owned runtime and engine. Refresh or expiry requires opening from the
tray again, not manual code entry. The hidden one-use handoff travels in a
local URL fragment (not a query); React removes it before exchanging the
existing pairing proof. Explicit `nova10.exe --console` retains the old
manual diagnostic mode. Test data persists in the separate
`%LOCALAPPDATA%\Nova10-QA\Nova10` directory (not the normal installation).
No downloaded model, memory grant, native worker permission or execution
permission is inherited.

## İzole Python çalışma alanı (isteğe bağlı kodlama QA paketi)

Yalnız paket manifestinde `coding_runtime` kaydı ve `runtime/coding-wasi`
bulunan, doğrulanmış QA paketinde etkinleşir. Python/Wasmtime konuk çalışma
zamanı ve upstream lisans bildirimleri pakete dahildir; bu test için sistem
Python veya ek kurulum gerekmez. Paket normal EXE ile açılır. Sohbette
kaydedilmiş kod paketini açın, Python giriş dosyasını seçin, önizlemeyi ve
kaynak içeriğini kontrol edin, ardından çalıştırmayı açıkça onaylayın.
Her onay tek kullanımlıktır; kaynak dosyası değişmez. Çıktı ve çıkış kodu
sonuç olarak gösterilir. Konuk salt okunur ve sınırlı WASI ortamındadır;
host komutu, ağ, yönetici veya otomatik model yürütme yetkisi verilmez.
Eksik/değiştirilmiş runtime veya bildirim arşivinde menü etkinleşmez.
Bu özellik test-only kabul kapsamındadır; üretim sürümü değildir.

## İsteğe bağlı yerel hafıza (P0.27)

Normal çift tıklama ve tray kullanımı değişmez. İlk kez hafıza açmak veya
yeni bir kapsam seçmek için Nova10'u tamamen kapatıp paket klasöründe
PowerShell'den çalıştırın:

```powershell
.\nova10.exe --memory
```

Yalnız gerçek yerel Windows konsol hesabı kabul edilir; yönlendirilmiş
girdi, RDP, servis hesabı ve miras alınan izin değişkenleri yetki vermez.
Önce depolamayı, ilk kullanımda boş hafıza hesabı/projesini, ardından
seçilen proje ve kesin kayıt izinlerini ayrı ayrı onaylayın. Örnek boş
proje: proje numarası `1`, yeni yuvalar `user/tema,project/hedef`;
anlamsal arama için boş bırakın (yerel sözcük araması mevcuttur).
Son kapsamı onayladıktan sonra tarayıcı otomatik eşleşir. İzin verilmediyse
normal sohbet erişimi hafızasız açılır; depolama onayı reddedilirse normal
EXE'yi açın. Terminalde Ctrl+C ile çıkın.

Hafıza menüsünde açıkça izin verilen kayıtlar görüntülenir, düzenlenir veya
unutturulur; her yazma işlemi ayrı onay ister. Kişiselleştirme ekranındaki
**Hafıza erişimini kapat** yalnız mevcut oturumun iznini iptal eder, kayıtları
silmez. Oturum kapatma veya runtime kapanışı da kapsamı kaldırır. Normal
tray yeniden açılışında eski izin geri gelmez. Hafıza ayrı yerel SQLite
dosyasında saklanır; çalışma alanı JSON yedeği bu depoyu içermez. Parola,
API anahtarı veya gizli bilgi eklemeyin. Otomatik model kullanımı, yönetici,
SMTP ve gerçek görev yürütme yetkisi verilmez. Fiziksel Windows hesabında
ilk kullanım kabulü ayrıca yapılmalıdır; CI sentetik kimlik ve yerel
varsayılan-ret kanıtlarını ayrı raporlar.

For explicit advanced/manual tests in a separate, disposable state,
enter the verified extracted application directory in PowerShell:

```powershell
$root = (Resolve-Path .).Path
$qaState = Join-Path $env:TEMP ("Nova10-QA-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $qaState -ErrorAction Stop | Out-Null
$env:LOCALAPPDATA = $qaState
$env:NOVA10_WEBUI_ENABLED = "1"
Remove-Item Env:NOVA10_WEBUI_CHAT_FIXTURE,Env:NOVA10_WEBUI_OLLAMA_MODEL,Env:NOVA10_WEBUI_MEMORY_STORAGE,Env:NOVA10_WEBUI_MEMORY_GRANT,Env:NOVA10_NATIVE_WORKER_HOST -ErrorAction SilentlyContinue
& (Join-Path $root "nova10.exe") run --app-root (Join-Path $root "app") --python (Join-Path $root "runtime\python\python.exe")
```

Expected: configuration succeeds, local observation becomes ready, a
single-use pairing code and loopback WebUI address are printed. Open the
displayed local address and enter the code. The QA state is in
`$qaState\Nova10`, isolated from the usual installed account. Use the same
recorded QA state only for a deliberate restart/persistence test. Do not
share the pairing code or raw credentials in logs. Ctrl+C stops the
application. The shell environment override does not change global
Windows settings; close that isolated PowerShell when finished.

For the ordinary portable Windows profile no Docker or global Ollama
installation is required. Open **Ayarlar → Genel → Model Merkezi** and
click **Kurulu modelleri listele**. First use automatically prepares the
official pinned v0.40.26 portable engine (1.69 GiB download, allow at least
approximately 6 GB free during preparation), verifies the archive and
expanded files, starts only the owned loopback service on 11434 and
lists existing local models. Later uses reuse the verified engine. The
UI reports progress and failure; an occupied port is not cleared or
reused silently. No administrator rights, system setting or model
download. Stop Nova10 to stop its owned engine process tree.

The root contains `nova10.exe`, `app/` (internal source, WebUI and licenses),
`runtime/` (private dependencies), the integrity manifest and README.
Python and its third-party packages live in `runtime/python/`; Ollama uses
`runtime/ollama/runtime-v0.40.26` (engine), `runtime/ollama/models`
(model files), and its own home/temp folders. Those
are not part of the small QA ZIP. Existing Nova9/Docker models are not
moved or overwritten. Restarting from a different extracted app folder
uses that folder's own portable engine/model store. For an update from P0.17, close both applications, then copy the old
`ollama` directory into the new package as `runtime/ollama`. Keep the
old folder until the new runtime is verified. Never merge two stores or
overwrite files. A legacy root folder without a relocated store blocks
preparation instead of silently downloading the engine twice. Future
updates preserve `runtime/ollama`. If the engine directory fails verification, leave it
alone and use the diagnostic; no automatic replacement. The first
successful list is empty when no models have been placed in the local
model store. For already-installed models from a separate earlier
Ollama installation, keep the original files and copy the verified
model store into the new portable model folder only when both services
are stopped. Do not remove Docker volumes or delete original models.

For advanced/manual tests using an independently trusted local-only
Ollama service (cloud disabled), manual launch still accepts the explicit
`NOVA10_WEBUI_OLLAMA_MODEL` option. Verify its endpoint by reading
`http://127.0.0.1:11434/api/tags`. Portable mode never auto-attaches
to an unrelated existing service. Model weights are not included or
implicitly selected.
A true generation is a separate acceptance gate from synthetic provider
tests. Windows physical-console memory enrollment is likewise separate:
set `NOVA10_WEBUI_MEMORY_STORAGE=1` and
`NOVA10_WEBUI_MEMORY_GRANT=enroll`, confirm the dedicated memory identity
then the exact browser scope. Normal pairing has no such permission.

## Developer build/verification

Existing Foundation CI runner, additional same-repository draft-only
`windows-portable-qa` job. The job checks out the exact PR head, not a PR
merge commit, validates source identity and clean status, pins Rust
1.85.1 default x86_64-pc-windows-msvc (no experimental-auth), Node
24.24.0 build-only, exact package-lock, and downloads only pinned
official runtime/dependency bytes using the manifest
`scripts/windows-qa-inputs.json`.

- Official CPython 3.14.11 security/maintenance binary:
  https://www.python.org/downloads/release/python-31411/
- Exact official wheel records:
  https://pypi.org/project/PyYAML/6.0.5/ and
  https://pypi.org/project/psutil/7.2.2/.
- Embeddable distribution and vendor isolation:
  https://docs.python.org/3.14/using/windows.html
- Build-only Node source: https://nodejs.org/dist/v24.24.0/SHASUMS256.txt
- Rust standard library license notices pinned to rust-lang/rust
  commit 4eb161250e340c8f48f66e2b929ef4a5bed7c181;
  official CPython license, wheel LICENSE/metadata, React/ReactDOM/
  Scheduler/Vite license notices retained. No Nova10 licensing
  change. Original embedded files are preserved except the explicit
  `python314._pth` relative package path configuration; we do not
  claim the resulting package is signed.

Developer command (actual Windows only, CI uses a new runner temp path):

```powershell
python -B -m tools.windows_qa_package --expected-sha <exact Git commit> --work-root <new absolute isolated directory> --baseline-artifact <absolute exact prior CI artifact ZIP>
```

The package tool verifies size/digest and safe ZIP members, source
files from committed Git objects, locked Rust/Node builds and WebUI
tests. It records x64 PE imports including delay imports and checks
that redistributable dependencies are packaged from official inputs
or OS components. It extracts the finished ZIP again into a separate
path with spaces and Unicode, verifies every manifest hash, then
uses the **packaged** Python to check isolated imports and compiled
WebUI assets, runs the **packaged** canonical CLI `check-config` and
`run --once` against an isolated local state and verifies readiness,
execution disabled, STOPPED and unchanged payload bytes. The additional
native Windows new-console gate runs the extracted EXE with explicit
--console from another working directory, verifies ordinary local HTTP
pairing and QA state, denies redirected headless use and implicit grants.
A separate default EXE tray gate checks the native icon/message window,
owned-console visibility, automatic handoff scope and graceful tray exit.
The browser handoff is separately tested in actual Chromium; a physical
Windows browser, owner PC and Bilge inference are distinct.

The artifact uploads only if this stage passes; failure uploads only
a sanitized receipt. A package produced before a failed smoke is not
delivered as successful. Separate existing Foundation CI, dependency
review, interactive Windows browser/physical-console, genuine model,
full security, clean install/rollback and owner release approval remain
separate gates; this test ZIP is not an installer or a production claim.

## Model catalog and existing models (P0.13)

An empty list after the portable engine is ready means there are no
installed model weights. In **Ayarlar → Model Kataloğu**, select an
official model and confirm **Indirmeyi onayla**. No weights are downloaded
by merely browsing. The displayed approximate download sizes are not GPU
RAM requirements. When a model is verified, return to Genel, list
installed models and explicitly activate one for the current pairing.
The small test model is for checking the connection, not recommended for
quality. Each new pairing requires new model activation.

To reuse existing models without a fresh download, give the old local
Ollama models folder (containing blobs and manifests or manifests-v2) in Model Kataloğu,
click Klasörü kontrol et, then select and confirm copying a model.
The source is read-only and only the verified model files are copied to
the portable store; existing verified shared blobs are reused. No automatic
copy, deletion, overwrite or activation. The original store must not be
changed during copying. Network paths, remote/cloud entries and invalid
manifests are rejected. If disk space is insufficient, the operation stops.

### Bilge catalogue (P0.14)

In Settings → Model Kataloğu, the two official gated Bilge entries
link to their original model cards; Nova10 does not accept their license
or obtain HF credentials on your behalf. The independent Kıvılcım 9B
Instruct GGUF Q4_K_M (approximately 5.5 GB) is an opt-in candidate with
a pinned manifest. The license link is supplied for reference; confirm download
using the normal catalog action, without a separate Nova10 checkbox. It is not an official TÜBİTAK chatbot and
actual real-model acceptance is pending. No model is automatically
downloaded or selected. Built with Bilge — https://bilge.gov.tr/license/.

### Settings layout (P0.15)

Settings opens a focused workspace. Use **Sohbete dön** to return without
discarding the current draft. General shows the local engine, model
inventory and explicit activation; **Arayüz** contains all theme/size
preferences. **Model Kataloğu** has search and Tümü / İndirilebilir /
Kurulu / Bilge filters. Expand **Mevcut modelleri içe aktar** to inspect
a local models folder and explicitly confirm the copy. Permissions and
model download/activation confirmations are unchanged.

## Sürüm yükseltme ve geri alma (P0.28)

1. Mevcut Nova10'u ve sahip olduğu Ollama'yı tepsiden Çıkış ile tamamen kapat.
2. Yeni ZIP'i boş bir dizine çıkar. Var olan program dosyalarının üzerine yazma.
3. Test verisi için `%LOCALAPPDATA%\Nova10-QA\Nova10` klasörünü kapalı uygulamadan ayrı, tarihli bir yedeğe kopyala. İlk kurulumda klasör yoksa yedek gerekmez. Yerel DB şeması yeni sürümde yükseltilebilir.
4. Eski paketteki `runtime\ollama` dizini varsa, yeni paketin boş `runtime` dizinine kopyala (mevcut dolu hedefi silme/birleştirme). Model ve motor bütünlüğünü uygulama doğrular. Eski klasör/yedek korunur. Ardından yeni `nova10.exe`'yi çift tıkla.
5. Eski kayıtları kontrol et; yerel model listesini aç ve kurulu modeli açıkça etkinleştir. Otomatik model indirme yok.
6. Geri dönüş gerekiyorsa yeni uygulamayı kapat, yeni veri klasörünün de yedeğini al, ardından **yükseltme öncesindeki dokunulmamış** veri kopyasını geri yükle ve eski paketi aç. Eski EXE'yi yükseltilmiş veritabanında çalıştırma.

Mantıksal çalışma alanı JSON yedeği ayrı, şifrelenmemiş bir aktarım
seçeneğidir; model dosyaları, ayrı proje hafızası, kimlik bilgileri,
geçici izinler ve tarayıcı teması/saat ayarı dahil değildir. Sadece uygun
boş hedefe geri yüklenir. Yukarıdaki kapalı uygulama klasör yedeğinin
yerine geçmez.

Native CI yükseltme kapısı: P0.22 tam doğrulanmış artifact 18119382463,
run 52461666574, source 063467121dc714aef2cb3705274ad8db33421224, outer
SHA256 c76fdfe6557202c9fb1d54b08f2eaadc1cbf30508b7f176cf600b0fd4af1d699.
İzole eski gerçek EXE ile schema 4 kayıtları ve gerçek küçük model yanıtı,
yeni gerçek EXE ile çalışma alanı SQLite dosyasının bağımsız kopyasında
schema 5 geçişi ve yeniden kullanım, ayrı eski kopyada geri alma test edilir;
asıl çalışma alanı snapshot'ı değişmez. Yerel native motor kimlik bilgileri,
yetki kayıtları ve ayrı hafıza deposu bu testte yeni profile kopyalanmaz;
tam kullanıcı profili yedekleme/geri alma, fiziksel kabulün ayrı parçasıdır. Artifact sağlayıcı
saklama süresi dolarsa güvenilir aynı baytlarla tekrar sağlanmalıdır; başka
bir paket veya sentetik DB bu kapının yerine geçmez. Fiziksel kullanıcı
Windows kabulü, gerçek AURA yürütme, production release ve main merge ayrı.

## Nova10 uygulama kimliği

Paket kökünde `nova10.exe`, `nova10.ico` (16–256 px, dokuz boyut)
ve `nova10.svg` bulunur. Mevcut Nova10 yıldız işaretinden türetilen
tek özgün turkuaz kimlik kullanılır. EXE'deki Windows ikon kaynağı
MSVC/Windows SDK ile gerçek PE kaynağı olarak derlenir; paketleme
sırasında tekrar oluşturulmaz. Sistem tepsisi aynı kanonik yerel ICO dosyasını yükler; gerçek EXE
ikonuyla piksel eşitliği native testte doğrulanır. Varsayılan Windows
ikonuna sessizce düşmez. WebUI favicon,
sidebar ve sohbet avatarı aynı yerel SVG'yi kullanır. Paket ve kaynak
dosyalar hash envanterine dahil edilir. Native Windows kabulünde
PE ikonu, bağımsız ICO dosyası ve tepsi pencere sınıfının ikon
pikselleri karşılaştırılır. Kullanıcının fiziksel PC'sinde Explorer
ikon önbelleği davranışı ayrıca manuel kabul gerektirir.

Windows metin satır sonları kanonik SVG'ye dönüştürülür; içerik
değişikliği reddedilir. Tepsi başlangıcında ayrıca paketlenmiş Python
ile gerçek yerel ikon yükleme ve kayıt ön kontrolü, ardından tam EXE
başlatma ve piksel karşılaştırması yapılır.


### Opsiyonel OCR birlesik aday

Acik build marker ve SHA-dogrulanmis girdiyle uretilen QA paketinin
`runtime/ocr/` ve `runtime/ocr-raster/` dizinleri ayni `nova10.exe`
ile kullanilir. Paketleme mevcut kurulum veya modellere dokunmaz.
Mevcut `--postgresql-workspace` owner oturumu, PDF yonetimi, PNG OCR ve
secili PDF sayfasi OCR icin ayri acik onay ister. Onay yoksa yetki yok;
runtime otomatik indirilmez. Bu bir test adayi, production release degil.
