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

## P0.50: Windows sabit CPython izolasyon sondası

Test-only gate: gerçek Windows QA paketinden doğrulanmış embeddable
CPython dosyalarını yeni, geçici ve salt okunur dizine kopyalar. Paket
uygulaması, site-packages ve kullanıcı dosyaları kopyalanmaz.
Sabit `windows_coding_probe_payload.py` dışında kaynak kabul etmez.
Yeni sıfır-capability AppContainer kimliği, yaratılış anında Job Object
(tek süreç, kill-on-close, 128 MiB process commit limiti), kapalı handle
inheritance ve sınırlı environment ile başlatılır. Yalnız yeni scratch
klasörüne low-integrity yazma ACL'si verilir; mevcut sistem veya paket
ACL'leri değişmez.

Sabit test kendi scratch dosyasını yazar/okur/değiştirir/siler; sentetik
dış dosya okuma, yazma, silme ve yeni dosya oluşturma reddini; interpreter
salt okunurluğunu; sentetik host ortam değişkeninin aktarılmamasını;
sabit alt süreç çağrısının reddini ve etkin host loopback dinleyicisine
bağlantı reddini dener. Timeout, ağ erişiminin açıkça reddedilmesiyle
eş tutulmaz. Host kesin sonuç baytlarını ve interpreter/sentinel
bütünlüğünü doğrular, sabit test sürecini ve profili temizler. Paket
manifesti ve kaynak tekrar kontrol edilir.

Bu test sonuçlarının gerçek Windows gate'i olmadan PASS bildirilemez.
Sabit sonda, genel dosya sistemi sınırı, dış ağ, inherited handle
negatif kontrolü, kaynak tüketimi/çıktı kotaları, timeout sonlandırma
negatif kontrolü veya kötü niyetli kaynak testi yerine geçmez.
Rust adapteri hâlâ `AdapterUnqualified`; model kodu çalıştırma,
komut satırı, otomatik shell ve üretim yetkisi kapalıdır.
Kaynaklar: [Microsoft Mandatory Integrity Control](https://learn.microsoft.com/en-us/windows/win32/secauthz/mandatory-integrity-control),
[Job Object sınırlamaları](https://learn.microsoft.com/windows/win32/api/winnt/ns-winnt-jobobject_basic_limit_information).

İlk aday `077f3217413b1cd7a2b61234315ef555e66c845e` için
[CI 52581201071](https://github.com/TurkuazSoft/Nova10/actions/runs/52581201071)
paket ön kontrolünde `QA_DESKTOP_CONPTY_PROBE_FAILED` (79 bayt,
process exit 0; kaynak testine ulaşılmadı) ile durdu. Asenkron pipe
okuyucusu process çıkışından sonra henüz marker'ı teslim etmemiş olabilir.
Mevcut kontrolün marker koşulu korunarak yalnızca en fazla 1 saniye
son okuma payı eklendi; marker olmadan process exit 0 başarı değildir.
İlk yerel testte yeni runner kaydı eksikti; ayrı kalıcı test kimliği
eklendi ve ilgili registry/marker negatif regresyonları geçirildi.

İkinci aday e390d17842951b16ae29da0d1a6af794fdb98554,
[CI 52581551471](https://github.com/TurkuazSoft/Nova10/actions/runs/52581551471)
ConPTY ön kontrolünü geçti, üç diğer CI işi başarılı. Sabit Python
gerçekten başlatıldı (AppContainer job üyeliği doğrulandı); ilk
`denied.txt` okuması Windows CPython CRT'de PermissionError errno 13
olarak döndü, winerror 5 bekleyen test sondası bunu tanımadı. Sadece
belirli EACCES PermissionError (native winerror yoksa) ve native 5
kabul edilir, diğer hatalar hâlâ reddedilir. Bu düzeltme gerçek sandbox
kabulü değildir; yeni native çalışma gerekli.

P0.51 `e36e01473296c2c1a55a7b5c86a665b2524c89c6`,
[CI 52583498740](https://github.com/TurkuazSoft/Nova10/actions/runs/52583498740):
gerçek sabit CPython sonda PASS (host pozitif loopback kontrolü ve
AppContainer job üyeliği dahil), ancak mevcut Windows tray kabulü
`QA_DESKTOP_TRAY_NOT_READY` ile durdu (window var, process canlı).
Windows Console belgesi AttachConsole istemcisinin process listesine
katıldığını doğrular. QA okuyucusu çok erken bağlanıp yalnız Nova10'un
iki süreci bağlı olduğunda konsolu gizleyen sahiplik korumasıyla
yarışabilir. Tray başlangıcının tamamlanması için sır bilgisi içermeyen
window property kullanılır, icon kaydından hemen sonra ve tarayıcı
açılmadan önce gizleme yapılır, QA bu sıraya ulaşana kadar console'a
bağlanmaz. Property tek başına başarı değildir: gerçek console görünürlüğü,
readiness, child PID, HTTP handoff ve çıkış/port temizliği kontrolleri korunur.
[Microsoft AttachConsole](https://learn.microsoft.com/en-us/windows/console/attachconsole),
[GetConsoleProcessList](https://learn.microsoft.com/en-us/windows/console/getconsoleprocesslist),
[SetPropW](https://learn.microsoft.com/en-us/windows/desktop/api/winuser/nf-winuser-setpropw).

## P0.52: Sabit native kaynak sınırı testleri

Aynı test-only AppContainer sonda iki sınırlı native denetim ekler.
Host, isimsiz ve yalnız sentetik bir devralınabilir event oluşturur.
Normal **askıda** sabit sistem sürecine yalnız bu event'i içeren açık
handle listesiyle pozitif kontrol yapılır, süreç çalıştırılmaz.
Sabit AppContainer sürecinde handle devralımı kapalıdır; host aynı
sayısal handle'ı duplicate edip kernel obje kimliğini karşılaştırır.
Geçersiz handle veya farklı obje, devralınan birebir event değildir.
Bu işlem gerçek kullanıcı veya uygulama tutamaçlarını incelemez.

Host 160 MiB sanal commit'i (sayfalara yazmadan) pozitif kontrol olarak
ayırıp hemen serbest bırakır. 128 MiB creation-time process-commit
limiti olan sabit Python süreci 4 MiB olumlu kontrolü ayırıp bırakır,
160 MiB isteğinin yalnız belirli memory denial koduyla reddini sınar.
Başarısız kontrol veya fazla allocation başarılı olursa gate başarısızdır.

Ayrı sıfır-capability profil ve ayrı job, yalnız sabit timeout kodunu
çalıştırır: scratch dosyasında kesin başlangıç işareti, 500 ms beklemede
gerçek timeout; job termination code 78, özgün process handle signaled,
job accounting bir süreç ve 0 aktif süreç, scratch ve profil silme.
Sabit test olmayan hiçbir girdi çalıştırılmaz. Disk ve çıktı kotaları,
genel dosya sistemi sınırı ve dış ağ kabulü henüz yok; loopback timeout
açık erişim reddi sayılmaz. Rust `AdapterUnqualified`, otomatik model
kodu ve genel yürütme kapalı kalır.

Kaynaklar: [Handle inheritance](https://learn.microsoft.com/en-us/windows/win32/procthread/inheritance),
[CompareObjectHandles](https://learn.microsoft.com/en-us/windows/win32/api/handleapi/nf-handleapi-compareobjecthandles),
[Job accounting](https://learn.microsoft.com/en-us/windows/desktop/api/winnt/ns-winnt-jobobject_basic_accounting_information),
[Job memory limits](https://learn.microsoft.com/windows/win32/api/winnt/ns-winnt-jobobject_extended_limit_information).

İlk P0.52 adayında `70140b247bdf1c83adf0439e65224ac79bf7fbb9`,
[CI 52586757884](https://github.com/TurkuazSoft/Nova10/actions/runs/52586757884),
host sanal bellek olumlu kontrolü geçti; handle sondasında AttributeError
oluştu (henüz child oluşturulmadı). Microsoft API gereksinimi
CompareObjectHandles export'unu KernelBase.dll olarak tanımlar, Kernel32
değil. Doğrudan belgelenmiş DLL binding'i kullanılır; export eksikse
kesin hata, yanlış obje karşılaştırması yalnız ERROR_NOT_SAME_OBJECT
(1656), beklenmedik API hatası başarı değildir. Kabul kapısı korunur.


## P0.56: Sabit WASI test katmanı (ürün yetkisi yok)

Native Windows AppContainer testleri sınırlı bir Python deneyini doğruladı;
genel dosya/ağ yalıtımı ve model kaynak kodunu çalıştırma henüz açılmadı.
İkinci aday, süreç üzerinde herhangi bir host shell yetkisi vermeden
WebAssembly/WASI Preview 1 sınırlarını ölçmektir.

- Üretici tarafından yayınlanan, güvenlik düzeltmeleri içeren **Wasmtime
  52.0.1** C API resmi Linux/Windows x64 arşivleri SHA-256 ile pinlidir.
  [Resmî arşivler ve hash'ler](https://github.com/bytecodealliance/wasmtime/releases/expanded_assets/v52.0.1).
  [v52.0.1 WASI C API başlığı](https://github.com/bytecodealliance/wasmtime/blob/v52.0.1/crates/c-api/include/wasi.h)
  ve [store sınırları](https://github.com/bytecodealliance/wasmtime/blob/v52.0.1/crates/c-api/include/wasmtime/store.h).
- Test yalnız depoya sabit gömülü beş WAT modülünü derler; serbest WAT,
  modelden gelen komut, dış kaynak dosya yolu veya uygulama çalışma
  alanı kabul eden bir yürütme API'si yoktur. SDK geçici, izole test
  klasörüne doğrulanmış arşivden alınır. Ürüne eklenmez, sistem kurulumu
  yapılmaz. Cranelift açıkça seçilir; host özel fonksiyonu, WASI HTTP,
  ortam/ağ/argv mirası ve stdin verilmez.
- Gerçek pozitif ve negatif testler: yazılabilir `/scratch` ile tam
  çıktı, mevcut yapay kardeş dosyaya yukarı ve mutlak yol denemeleri
  reddi, ayrı salt okunur `/assets` okuma ve yazma/oluşturma reddi.
  Ev dizinleri, kullanıcı dosyaları, gizli bilgiler veya gerçek çalışma
  alanı test edilmez. Var olan yapay dış dosyanın ve salt okunur içeriğin
  hostta değişmediği ayrıca doğrulanır.
- Store limitleri 128 KiB doğrusal bellek, tek bellek/örnek/tablo,
  200.000 fuel; bir pozitif ve bir negatif bellek büyümesi, kesin
  fuel trap kodu, 32 bayt stdout sınırı ve geçici klasör temizliği.
  WASI Preview 1 `sock_open` bağlantısının bulunmaması ve dizin
  tanıtıcısında `sock_accept` reddi ayrı test edilir. Bu, gerçek ağ
  denemesi veya her WASI sürümünün ağ yalıtımına dair kanıt değildir.
- `python -B -m tools.verify_fixed_wasi` yalnız test ortamındaki
  pinli SDK ile sabit testleri çalıştırır. `[fixed-wasi-qa]` commit
  işareti yalnız mevcut geliştirme dalının Windows/Linux CI'ında bu
  deneyi tetikler. Rapor gerçek platform / NOT_RUN ayrımını korur.
- **Henüz açılmayan:** CPython WASI runtime, kullanıcı/model kaynak kodu,
  subtree/symlink/reparse ve dış ağın geniş negatif matrisi, disk
  kotası ve genel host kaynak sınırı. Bu aşama genel yürütme yetkisi
  verilmesi anlamına gelmez. Çalışma alanı ürün seviyesinde runtime'dan
  ayrı tutulmaya devam eder.


## P0.57: Gerçek CPython WASI sabit konuk testi

P0.56b sabit WASI testleri gerçek Linux ve Windows x64 CI'da
doğrulandı ([6fef4cd](https://github.com/TurkuazSoft/Nova10/commit/6fef4cd9ff79af8580c29ba380349d3be5ce70ef),
[CI 52607169281](https://github.com/TurkuazSoft/Nova10/actions/runs/52607169281));
bu aşama hâlâ ürün veya genel kod yürütme yetkisi değildir.

- CPython **3.14.11** resmi kaynak arşivi yayıncının SHA-256 değeriyle,
  Wasmtime 52.0.1 resmi CLI/C API arşivleri pinleriyle doğrulanır.
  [Python yayın sayfası](https://www.python.org/downloads/release/python-31411/),
  [PEP 11](https://peps.python.org/pep-0011/) ve
  [WASI SDK 24 resmi arşivi](https://github.com/WebAssembly/wasi-sdk/releases/expanded_assets/wasi-sdk-24).
  CPython 3.14 için SDK 24/Preview 1 kullanılır; SDK'nın eski sürüm
  arşivinin ilk resmi HTTPS indirmesinden ölçülen SHA-256 sabitlenmiştir
  (yayıncı tarafından ayrıca verilmiş hash gibi sunulmaz).
- Yalnız Linux'ta, geçici klasör ve temiz ortam ile upstream
  `Tools/wasm/wasi build` işlemi güvenilir kaynak üzerine çalışır.
  Resmi derleme sırasında yalnız atıl kaynak kopyası eşlenir; bu eşleme
  ürün veya kullanıcı kodu için kullanılmaz. Derleme çıktısının
  `python.wasm` ve standart kütüphane kaynağı, CPython lisansı dahil,
  sınırlı ve hash manifestli QA arşivine alınır. Arşiv üretim için
  dağıtım değildir; bağlı SDK/libc lisans incelemesi ve güncel güvenlik
  değerlendirmesi ayrı bir ürün kapısı olarak kalır.
- `[python-wasi-qa]` işareti yalnız aynı depo ve mevcut geliştirme
  dalında özel push iş akışını çalıştırır. Linux gerçek sabit konuk
  testini yapar; Windows **aynı CI çalışmasından aynı SHA-256 arşivini**
  indirip yeniden hashler. Kaynak commit, girdi pinleri, her dosyanın
  hash'i ve boyutu doğrulanmadan konuk kodu yüklenmez.
- Sabit C host hiçbir kullanıcı argümanı, modül yolu, kod, ortam
  değişkeni veya host dizini kabul etmez. Yalnız QA'nın yeni geçici
  `fixture/runtime` (salt okunur) ve `fixture/scratch` (yazılabilir)
  dizinleri eşlenir. Python 3.14.11/WASI doğrulaması, hesaplama,
  scratch yazma, yapay dış dosya ve salt okunur runtime değişiklik
  reddi, sadece sabit PYTHONHOME ortamı, tüm runtime hash'lerinin
  korunması sınanır. 128 MiB doğrusal bellek; 500M fuel; 4 KiB stdout
  ve stderr sınırı; sabit 30 saniye host bekleme sınırı.
- Yerel araştırma gerçek Linux CPython WASI derlemesi ve sabit
  konukta başarılı oldu; gerçek Windows konuk kabulü yalnız ayrı
  workflow receipt'i ile başarılı sayılır. Gerçek ağ denemesi,
  disk kotası, modelden üretilen kod ve genel yürütme yetkisi henüz
  NOT_RUN. Ürün paketi değişmez.


## P0.58: Salt okunur çalışma alanı ve onaylı çıktı önerisi

P0.57 gerçek CPython konuk testinde aynı kaynak ve arşiv ile Linux
ve Windows native receipt'leri PASS:
[CI 52609198860](https://github.com/TurkuazSoft/Nova10/actions/runs/52609198860),
[3913673](https://github.com/TurkuazSoft/Nova10/commit/39136732918f3b5000c457d0ad8cb9d4fe5e4def).
QA artefaktı 18182976244, 771 payload, `guest.zip` SHA-256
`95eca89b12118b6fbc95642b8a012fdd122b31bf152080614d165b5480e340e6`.
Bu arşiv yalnız test amaçlıdır; süresi dolarsa yeniden güvenilir kaynak
derlemesi ve tam platform kanıtı gerekir, başka arşive sessiz geçiş yok.

Bu yeni sabit deney doğrudan yazılabilir bir guest disk eşlemesi
yapmaz. Böylece test kodu çıktı dosyası önerebilir, ama doğrudan
disk doldurma veya mevcut kullanıcı kaynak dosyalarını değiştirme
yetkisi **verilmez**.

- Gerçek yeni, yapay SQLite sohbeti ve mevcut çalışma alanı servisi ile
  açık test onayından sonra sabit `source.py` revizyonu oluşturulur.
  Tam UTF-8 dosyası özel geçici input dizinine kopyalanır; konuk yalnız
  `/input` ve `/runtime` salt okunur preopen alır, yazılabilir scratch
  eşlemesi yoktur. Sabit konuk, yalnız önceden bilinen kaynak
  baytlarını doğrulayıp hesaplama yapar (285).
- Konuk mevcut kaynağa yazmayı/silmeyi/yeniden adlandırmayı,
  runtime'a yazmayı, klasör oluşturmayı ve eşleme dışındaki yapay
  dosyayı okumayı dener: tümü reddedilmelidir. Host kaynak, runtime
  payload'ları ve yapay kardeş dosyanın birebir değişmediğini doğrular.
- Konuk 4 KiB ile sınırlı JSON çıktı önerisi sunar. Var olan
  `coding_bundle` doğrulayıcısı dosya yolu, boyut, UTF-8 içerik,
  mükerrer/büyük-küçük harf benzerliği ve traversal kontrolü yapar;
  konuk silme/host komut yetkisi veremez. Önizleme yazmaz.
  Onaysız kaydetme ve değişmiş önizleme özeti reddedilir; ayrı,
  açık **yapay QA onayı** ile `result.txt` yeni revizyona yazılır,
  önceki revizyon korunur. Bu test gerçek kullanıcı onayı yerine
  geçmez; ürün kapısı değildir.
- Host yalnız sentetik dinleyiciye yerel loopback pozitif kontrolü
  yapar. Konuk `socket` açma dener; modül yoksa veya socket oluşturma
  reddedilirse gerçek bağlantı denemesi ayrı NOT_RUN yazılır.
  Socket oluşturulabilirse yalnız kontrol edilen loopback porta
  bağlantı dener; erişirse test FAIL. Dış ağ probe NOT_RUN.
- Gerçek Python import/derleme/hesaplama daha yüksek fuel gerektirir:
  bu sabit deneyde 1,5 milyar fuel; 128 MiB doğrusal bellek; 4 KiB
  çıktı; 30 saniye host bekleme sınırı. Önceki P0.57 500M sınırı
  değiştirilmez. İlk yerel deney 500M ile doğru OUT_OF_FUEL (11)
  trap verdi; ayrı kapsam için sonlu yeni limit ölçüldü.
- `[readonly-python-wasi-qa]` işareti aynı repo/dalda P0.57'nin
  tam QA arşivini (run/artefakt kimliği, iç hash ve kaynak commit)
  salt okunur indirip gerçek Windows ve Linux sabit testini yapar.
  Her yeni başlık ürün runner'ı değildir; disk kotası, geniş dış ağ
  yalıtımı ve model kodu deneyi NOT_RUN. Genel ürün yürütme yetkisi
  kapalı, çalışma alanı root `workspace/` olarak kalır.


## P0.59: Linux native + WASI savunma katmanı (sabit QA)

P0.58 hem Windows hem Linux gerçek salt okunur Python, onaylı
çıktı ve değişmeyen kaynak/revizyon testlerini geçti
([QA 52610565770](https://github.com/TurkuazSoft/Nova10/actions/runs/52610565770),
[Foundation 52610574520](https://github.com/TurkuazSoft/Nova10/actions/runs/52610574520)).
P0.59 yalnız aynı pinli QA runtime ile Linux native katmanını sınar.

- Host dışarıdan yalnız yeni sentetik geçici klasör ve kontrol
  edilen loopback portu alır. Parent'ın gerçekten açık, miras
  alınabilir sentetik FD'si child içinde EBADF olmalıdır. Etkin,
  izinli ve miras capability set'leri boş; root kullanıcı reddedilir,
  no-new-privileges ve dump kapalı, CPU sınırı ayarlanır.
- Derlenen **sabit güvenilir Wasm** modülünün guest çalıştırılması
  öncesinde x86_64 native seccomp TSYNC politikası gerçek child'a
  eklenir. Pozitif native socket önce açılır; sonrasında aynı
  syscall EPERM, fork ve execve EPERM. Socket, connect,
  bind/send/receive ve io_uring girişleri filtrelenir. Bu,
  tam syscall allowlist veya tüm dış ağ protokolleri deneyi değildir.
- Wasmtime/Tokio normal worker thread ister; tüm clone çağrılarını
  reddeden ilk yerel deney gerçek OS thread yaratma hatası verdi.
  Yalnız açık pthread thread bit maskesi (CLONE_THREAD/VM/SIGHAND
  zorunlu, diğer flag'ler reddedilir); clone3 pointer yapısı
  incelenemediğinden ENOSYS ile legacy clone fallback. Gerçek
  thread oluşturulup onun socket reddi de ölçülür. Process fork
  ve execve engeli korunur. İlk RLIMIT_FSIZE=0 denemesi JIT'in
  kendisine SIGXFSZ verdi; combined test disk kotası diye
  sunulmaz, WASI writable preopen hâlâ yoktur.
- Landlock ABI >=4 varsa, kernel ruleset'i engine yaratılmadan
  önce yalnız iki sentetik salt okunur ağacın okumasına izin verir;
  doğrudan native dış dosya okumayı ve kaynak yazmayı reddetmesi
  gerekir. Yerel geliştirme ortamında ABI sorgusu ENOSYS döndü;
  bu durumda Linux seccomp+WASI kanıtı ayrı yürür, Landlock
  açıkça NOT_RUN. Hosted CI'da gerçek destek varsa ayrı Landlock
  kapısı çalışır; hatada sessiz fallback yok. Tam host metadata
  yalıtımı veya bütün Linux kernel saldırı yüzeyi iddiası yoktur.
- Kaynaklar [Linux Landlock](https://docs.kernel.org/userspace-api/landlock.html),
  [Linux seccomp filtreleri](https://docs.kernel.org/userspace-api/seccomp_filter.html),
  [Wasmtime güvenlik tasarımı](https://docs.wasmtime.dev/security.html).
  `[linux-wasi-cage-qa]` mevcut dalda yalnız geçmişte doğrulanmış
  tam QA artefaktı ile sabit test workflow'udur. Model kodu,
  Windows outer AppContainer+WASI bileşimi, disk kotası ve tam OS
  sandbox yetkisi henüz NOT_RUN; ürün adapter'i kapalı kalır.

## P0.60: Windows native + WASI savunma katmanı (sabit QA)

Linux P0.59 hosted native kanıtı Landlock ABI 8 ve seccomp
([QA 52612057396](https://github.com/TurkuazSoft/Nova10/actions/runs/52612057396),
[Foundation 52612065834](https://github.com/TurkuazSoft/Nova10/actions/runs/52612065834)).
Windows adayı aynı doğrulanmış P0.57 guest arşivi, yalnız sabit
C fixture ve sentetik kaynak üzerinden birleşik AppContainer/Job
testidir. Ayrı SID ve boş capability set, askıdayken gerçek job
üyeliği, handle mirası negatif/pozitif kontrolü; mevcut 128 MiB
native Python test sınırı değişmez. WASI JIT fixture için ayrı
512 MiB job sınırı vardır, pozitif host alloc, küçük child alloc ve
limit üstü child alloc ret kontrolü, ölçülen peak dahil. Yeni sentetik
ağaçta runtime ve input salt okunur, dış kontrol dosyası host'a açık
child'a kapalı; host-only düşük integrity receipt dizini guest'e
preopen edilmez. Sabit kendi executable'ının askıda alt işlem
deneyi, loopback pozitif host ve child native denial/timeout ayrımı,
guest socket ve bounded proposal; job sıfır active process ile
kapanır. Gerçek CI kanıtı olmadan PASS verilmez. Full filesystem,
external network, arbitrary code, disk quota, gerçek kullanıcı PC
ve WASI native timeout provası ayrı NOT_RUN. Ürün adapter yetkisi
kapalıdır; workflow yalnız mevcut dalda [windows-wasi-cage-qa].

P0.60 ilk hosted MSVC deneyi (8f21224, run 52613709148,
job 162810206209): artefakt edinildi; native derleme C2059/C2143
ile durdu, AppContainer çalıştırılmadı. Windows SDK `small` makrosuyla
çakışabilen yerel değişken adı kaldırıldı; MSVC kaynak dosyası basename,
satır ve kod teşhisi eklendi. Tekrar yalnız yeni adayda yapılır;
izolasyon kapıları ve önceki fixture sınırları değiştirilmedi.

İkinci aday e79a3de / 52613884422 (job 162810817692): MSVC
geçti, native askıdaki token, job, handle reddi ve host loopback
kontrolleri geçti. Gerçek child içinde Python WASI guest exit
başarısız oldu; eski diagnostic yalnız hata kategorisi adını
kaydediyordu. Sonraki tanı adayı sabit script traceback satır
numaralarını ve izin/encoding/IO kategori indekslerini ekler;
ham stderr, host yolları veya rastgele veri kaydetmez. Native
ve guest koruma koşulları azaltılmaz.

Üçüncü aday ed5c26a / 52614238927, job 162812041212:
native kontroller tamamlandı; direct native loopback zaman aşımı
(TIMEOUT_OBSERVED, explicit policy denial değil); Python başlangıcı
ModuleNotFoundError/Fatal Python error ile exit 1. Sabit scriptin
çalışma adımları başlamadan başarısız. Dördüncü aday ön koşulu
doğrudan native encodings dosyasını okuyup path normalizasyonu
sonucunu sayısal olarak ölçer; aynı dosyada en küçük sabit WAT
path_filestat_get/path_open errno değerini karşılaştırır. Bu yeni
ayrıştırıcı tanı, aynı başarısız guest çağrısının kör tekrarı değildir.

Dördüncü aday 9a046c2 / 52614641952, job 162813421808:
native encodings read başarılı; GetFinalPathNameByHandle
FILE_NAME_NORMALIZED hata 5; aynı WASI file stat ve open 0/0,
ancak Python başlangıcı No module named 'encodings'. Bu,
yalnız dosya açmanın import dizini erişimini kanıtlamadığını
gösterir. Sonraki aday, yeni test AppContainer SID'inin resmi
GetAppContainerFolderPath API'siyle dönen kendi lokal depolama
dizini altında sentetik ağacı oluşturur. Paylaşılan üst klasör
ACL'i değiştirilmez; mevcut readonly dosya ve dış sibling
retleri aynen tutulur. Sabit WAT directory open/readdir ayrı
errno olarak ölçülür. Kaynak:
https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer
ve https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getfinalpathnamebyhandlew .

Beşinci aday fb446cc / 52614969302, job 162814553459:
yeni AppContainer özel storage kullanımı path normalization
hata 5'i değiştirmedi. Native file stat/open ve directory
open 0, yalnız WASI fd_readdir errno 2 (access denied).
Kök neden import'un dizin listelemesine bağlı olması; DLL
ve ACL genişletilmez, normalizasyon veya OS sınırı bypass
edilmez. Sonraki aday doğrulanmış CPython stdlib dosyalarını
birebir hash kontrollü, deterministik ZIP_STORED
`runtime/lib/python314.zip` olarak ekler. Sabit guest
hem encodings hem json modüllerinin gerçekten ZIP içinden
import edildiğini doğrular. Orijinal 771 payload korunur,
türetilmiş ZIP ayrıca hash doğrulanır. Dizinin listeleme
sonucu 2 ise ACCESS_DENIED olarak açık raporlanır;
çok dosyalı import/dizin gezme desteği bu QA ile kabul
edilmiş değildir. Önceki profil yolu deneyi kaldırıldı.

P0.60 altıncı aday 46f384b64ccc9b03f4541653a61bee00f3e4d358
([Windows gerçek QA 52615292656](https://github.com/TurkuazSoft/Nova10/actions/runs/52615292656))
başarılı: AppContainer token/Job, kaynak/sibling/descendant/handle
denial, memory cap, gerçek CPython ZIP import, 1.193.602.093 fuel
(1,5 milyar limit), 302.477.312 byte peak (512 MiB job cap),
salt-okunur guest ve onaylı yeni revision. Directory enumeration
ACCESS_DENIED, native loopback TIMEOUT_OBSERVED; guest socket creation
DENIED. 128 MiB Wasm memory, 4 KiB guest output. ZIP SHA-256
cc697c6881c444ddf36f5275af3ccbe316f34ae99f34e0e0eacdc130d1b9fc06.
Gerçek sabit source testi, bütünlük ve temizleme PASS; dış ağ,
tam Windows filesystem, arbitrary code, native timeout probe ve
disk quota NOT_RUN. Ürün yürütme yetkisi verilmedi.

## P0.61: Rust çalışma isteği kimliği

Rust tarafında bağımsız olarak doğrulanmış revizyon snapshot'ı,
conversation/revision, manifest SHA, seçilen Python giriş dosyası,
runtime ve adapter hash'leri ve sabit kaynak sınırı politikası
bir alan-uzunluklu SHA-256 ile bağlanır. Kaynak dosya sırasından
bağımsız, bayt içeriği/hedef/kimlik değişirse yeni onay gerekir.
En fazla 8 dosya, 64 KiB toplam, 16 KiB/dosya; traversal, Windows
aygıt adı/alias, büyük veri, yanlış entrypoint ve case collision ret.
Rust modülü dosya veya süreç açmaz; hash gerçek kullanıcı onayı,
yetki, güvenli snapshot kaynağı veya native sandbox kanıtı değildir.
Sıradaki ürün katmanı doğrulanmış runtime/adapter paket kimliği,
tek kullanımlık gerçek sahip onayı ve aynı snapshot'tan native
sabit runner; rastgele host executable, shell, host path veya
modelin kendine izin vermesi yok. Windows import için ZIP stdlib
gerekir, directory enumeration kabulü hâlâ açık. Kullanıcıya
çalışmayan bir menü eklenmez; mevcut Rust AdapterUnqualified
ve ürün yürütme kapalı kalır.

Python yerel workspace adapteri aynı uzunluk-önekli kimliği
bağımsız hesaplar; gerçek kayıtlı revizyonun canonical manifest
hash'i ve kaynak baytları tekrar doğrulanır. Rust ve Python
aynı sabit golden vektörü (f6a374e43f1dd94c933c58bb32cdce1dee18e10c1fe4b2bca5150eb6d9614486)
üzerinde uyuşur. Son kullanıcıya false PASS verilmez:
`execution=NOT_RUN`, `product_authority=false`. Yerel Rust
1.85.1 tam workspace testi ve experimental-auth Clippy geçmiştir;
native Windows için exact CI ayrı izlenir.

## P0.62: Rust sahipli sabit native guest adayı

P0.61 exact commit 12f99fa41125a8a921bf2f1414631dadcde81960
([Foundation CI](https://github.com/TurkuazSoft/Nova10/actions/runs/52616561645))
4/4 başarılı; Linux native 52616551892, Windows native
52616551883 ve iki platformda sabit WAT aynı exact kaynakta geçti.
847 Python + 140 Rust workspace testi.

Yeni test adayı yalnız pinli sentetik kaynak; Python hazırlayıcı
exact fixture, C adapter ve Wasmtime DLL/SO baytlarını taze
staging dizinine kopyalar. Linux dynamic loader bu testte
`$ORIGIN` ile aynı hash doğrulanmış SO'yu kullanır. Rust stage
envanterini ve planı bağımsız tekrar hesaplar; değiştirilmiş
kaynak digest'i reddedilir. Rust safe owned-child ve bounded
wait/kill, Windows safe win-custody creation-time Job + AppContainer;
sabit C child engine öncesi kendi primary token AppContainer SID
ve sıfır capability sayısını doğrular. Protected DACL yalnız yeni
sentetik stage'e uygulanır, sibling host-only. Rust explicit
standart dosya handle'larını sağlar, guest'e writable preopen yok.
Output native guest cap 4 KiB, host fixed receipt cap 4608 bayt
ve 45 saniye wait sınırı (dosya kontrolü polling; disk kotası değildir).
Linux host FD CLOEXEC flag'ine positive control, child EBADF;
önceki inheritable sentinel proof'u bu yeni yol için PASS sayılmaz.
Windows native peak, zero-active accounting ve exemption sorguları
yeni Rust yolunda henüz ölçülmez; eski P0.60 test korunur.
Bu test yalnız ignored exact CI, ürün API/CLI veya onay değildir.
Gerçek Windows/Linux job sonucu olmadan başarılı ilan edilmez.

P0.62 exact 366f51a91d5a2a47f8b8f2d0c45f2072b68a2fac
([Rust-native CI 52618910204](https://github.com/TurkuazSoft/Nova10/actions/runs/52618910204))
Windows ve Linux gerçek sabit Python işlemi Rust tarafından
başlatıldı, bekletildi ve kapatıldı. Linux ABI8 ve seccomp;
Windows creation-time Job/boş capability/exact SID doğrulaması
engine öncesinde gerçekleşti, doğrudan inherited stdout/stderr
handle listesi, 512 MiB job ve fazla bellek ret. Exact plan
hash'i, tam staging envanteri, değişmiş kaynak ret, immutable
revizyon ve öneri kaydı PASS. Windows native readdir access denied,
loopback timeout; peak ve job accounting bu yeni yolda NOT_RUN,
önceki ayrı P0.60 ölçümleri saklı. Rust local fmt/Clippy, Windows
target cross-check ve Linux Rust140/Python850 geçti.

## P0.63: Onaylı değişik kaynak ve gerçek Python çıktısı

Rust confirmation bağı yalnız güvenilir sahip onayından gelecek
exact digest'i kabul eder; 120 saniye monotonic expiry, değişmiş
snapshot/expired/başarılı deneme sonrasında permit tüketilir.
Hash tek başına sahip kimlik doğrulama veya OS yetkisi değildir.
İki güvenilir sentetik kaynak (alpha ve beta) ayrı canonical
immutable çalışma revizyonları ve ayrı planlar olarak kaydedilir.
Rust actual kaynak baytlarını tekrar hash eder ve trusted C
adapter'a sadece hash'i verir; guest Python gerçekten açtığı
source.py baytlarının SHA-256 değerini kontrol eder, sonra WASI
içinde çalıştırır. Guest stdout/stderr 1 KiB ayrı kayıt, host
4 KiB cap, actual sonuç önerisi ve ayrı onaylı yeni revision.
Eski sabit QA korunur; yalnız bu iki derlenmiş test vakası ve
sentetik confirmation, genel ürün yürütme aktif değil. Yeni
`approved-wasi-source-qa` workflow'u gerçek Windows/Linux
gate olmadan PASS sayılmaz.

P0.63 exact 55a36adf75552bf13bbbb6f7c3920e056c498c65
([approved source QA](https://github.com/TurkuazSoft/Nova10/actions/runs/52620027481))
iki platformda gerçek iki distinct immutable revizyon yürüttü.
Alpha çıktı `alpha 285`, beta `beta 501`; kaynak SHA
f0f1e39491f3b628c9fd2f6f7ad37859ec23ffde487e1d8673f7782909809935
ve 130dd12b0e608394c0fb223fe225d3cceb6a634a6dbc917af67864f931f2aa15.
Linux yaklaşık 1,202B, Windows yaklaşık 1,272B fuel <1,5B.
One-shot sentetik confirmation, stale ret, immutable source ve
ayrı sonuç kaydı PASS; eski Rust custody regression
52620027471 iki platformda PASS. Ürün yürütme kapalı.

## P0.64: Gerçek çalıştırma sonucu ve güvenilir native çerçeve

Ürün arayüzü için hazırlanacak result formatı, guest'in kendi
JSON metni yerine trusted native host tarafından exit kind,
exit code, consumed fuel, stdout byte count, stderr byte count
olarak çerçevelenir. Guest stdout/stderr host komutu veya
onay değildir; raw byte alanları kesin uzunluk ile Rust ve
Python katmanında bağımsız parse edilir, toplam 4 KiB cap.
Benzersiz sentetik vakalar: normal print, Python exception
(exit 1), doğrudan guest dosya/soket reddi, büyük çıktı
OUTPUT_LIMIT (guest OSError yakalasa bile), gerçek sonsuz
döngü FUEL_LIMIT (native Wasmtime trap). Native Rust süreç
sahipliği ve exact source hash korunur. Çalıştırma raporu
kaynak dosyalarının veya kayıtlı revizyonun değiştirilmesine
izin vermez. Ürün API/owner authentication henüz açılmaz.

P0.64 ilk exact aday f3f78ac9820e525b0a1599a1baeef9da91525ab5,
Linux 52621164776 job162835776009: actual normal EXIT case geçti,
istisna vakasında trusted Rust result doğrulaması reddetti;
native Landlock ve seccomp marker'ları var, ham native stderr
boş. Önceki tanı fixed host frame header'ını göstermiyordu.
Yeni tanı yalnız kind/exit/fuel/output length header'ını ve
beklenen sabit exception kategorisinin indekslerini raporlar,
guest raw text veya host yolu vermez. Güvenlik kapıları değişmez.

Tanı adayı 1d7f9a6 / 52621507251 Linux job162836931988:
normal çıktı EXIT, istisna gerçek native frame
`kind=FUEL_LIMIT exit=-1 fuel=1500000000 stdout=0 stderr=0`.
CPython unhandled exception formatter, sınırlı WASI fuel içinde
ilk traceback'i çıkarmadan bütçeyi tüketiyor. Mevcut 1,5B yakıt
sınırı yükseltilmez. Trusted bootstrap normal Python
`SystemExit` davranışını korur; diğer Python istisnalarını
tam traceback formatter/import yerine gerçek exception type,
message ve son virtual source satırını kısa stderr olarak
yazar, gerçek Python exit 1 ile çıkar. Wasm fuel trap ve 4 KiB
ortak native output cap C host tarafından ayrı kalır. Gerçek
CI kanıtı olmadan istisna sonucu PASS değildir.

P0.64 final exact 0ab4b29de8ab28900974adafcbfaed8f83eb866f
([5-case native CI](https://github.com/TurkuazSoft/Nova10/actions/runs/52621794635))
Linux 162837907216 ve Windows 162837906844 actual all 5 PASS.
Normal exit 0, exception exit 1 (37 bayt gerçek stderr),
guest dosya/socket reddi, OUTPUT_LIMIT tam 4096 bayt,
FUEL_LIMIT 1.500.000.000 yakıt. Native result frame ve Rust
snapshot doğrulaması geçti. Exception kısa raporu ile Linux
158.698.042 ve Windows 220.843.759 fuel; limit yükseltilmedi.
851 sonrası 857 Python keşif/856 PASS, 143 Rust workspace PASS.
Ürün yetkisi hâlâ kapalı.

## P0.65: Portable çalışma motoru adayı

`tools/build_coding_runtime.py` exact P0.57 guest QA archive ve
resmi Wasmtime SDK digest'lerini doğrular; aynı native framed
adapter'ı derler. Yeni bağımsız candidate root, runtime Wasm,
stdlib (Windows ZIP dahil), adapter ve platform Wasmtime
dinamik library; lisans dosyaları ve exact canonical manifest.
Manifest SHA ve her file hash yeniden doğrulanır, extra veya
değişmiş payload ret. Linux local actual 777 payload
manifest hash 4acf8072d499e845d15de9b8e78d5a980d06531dff107863c0065c64f6de7142.
Bu candidate ürün paketine veya kullanıcıya dağıtılmaz:
`qa_only=true`, `distribution_ready=false`, `product_authority=false`.
Official SDK LICENSE ve CPython LICENSE korunur; linked
third-party notices, Windows build ve Rust-owned packaged
runtime verification/owner confirmation gerçek entegrasyonu
sonraki kabul aşaması. Kullanıcı için çalışmayan menü yok.

P0.64 final Foundation 52621801419 4/4 PASS.
P0.65 ikinci local adayda manifest'e Rust için canonical
`runtime-inventory.tsv` ve exact hash eklendi. 778 payload,
manifest SHA fd3fb1f5a20564bb9f80dc8c5962fc54ac924986a8632db5e135be9efcfedca7,
envanter SHA 910e7fd38cca3d319eb7aae2daf2c1b6ca8766eb915879153276e6701954fef5.
`coding-runtime-package-qa` iki platformda sadece build ve
bütünlük ölçer. Lisans/ürün izinleri tamamlanana kadar binary
artifact dışarı yüklenmez, release edilmez.

### P0.66 — kanonik EXE ve runtime bütünlüğü (QA adayı)

`coding-wasi` özelliği mevcut Windows tray girişini değiştirmez ve
`experimental-auth` açmaz. Paketleme adımında adayın manifest ve TSV
SHA-256 değeri Rust derlemesine sabitlenir. `nova10 --coding-runtime-status`
yalnız kendi yanındaki `runtime/coding-wasi/` dizinini okur; başka komut,
PATH, kullanıcı/model tarafından verilen hash veya alternatif dosya
konumu kabul etmez. Tam byte envanteri kontrol edilir; eksik, fazla,
değişen ve bağlantı/reparse girdileri reddedilir. Sonraki izole aşamaya
yalnız doğrulanmış, sahip olunan byte kopyaları taşınabilir.

CI iki platformda gerçek native adayı üretir, kanonik CLI'yi paket
pinleriyle derler, bütünlüğü sınar ve değiştirilen lisans dosyasını
reddettiğini doğrular. Bu iç tanılama **çalıştırma izni değildir**.
Lisans/bildirim envanteri, sahibi onaylı uygulama rotası ve gerçek
paket kabulü tamamlanana kadar dağıtım ve ürün çalıştırma kapalıdır.

### P0.67 — kurulu adaydan gerçek native yürütme

Rust sahibi doğrulanmış byte kopyalarından benzersiz geçici çalışma
ağacı oluşturur, sadece seçilen kaynak dosyasını salt okunur konuk
alanına ekler. Kaydedilen revizyon değişmez; envanter hem konuk
başlamadan önce hem kapanınca tekrar eşleştirilir. Win32 başlangıç
Job + sıfır yetkili AppContainer, Linux Landlock + seccomp kullanır;
kısıt başarısızsa normal Python veya kabuk geri dönüşü yoktur.
Gerçek sonuç çerçevesi, zaman/süre sınırı ve tek kullanımlık plan
bağlamı korunur.

`coding-wasi-qa` ayrı geliştirme bayrağıdır. Kanonik EXE'nin
`--coding-runtime-fixed-qa` yolu sadece sabit sentetik kaynağı
çalıştırır; kullanıcı, model ve rastgele komut girişi alamaz.
Normal `coding-wasi` bayrağı bu QA komutunu açmaz. P0.66 gerçek
pozitif ve negatif CLI testleri her iki platformda doğru davranmış,
ancak Actions pwsh son beklenen negatif exit kodunu adımın sonucu
olarak taşımıştır. P0.67 açık negatif kontrolün ardından exit 0
verir; farklı negatif durum başarısız kalır.

### P0.68 — kaydedilmiş kaynak için yerel kullanıcı onaylı test

Gerçek WebUI adayı, kaydedilmiş değişmez revizyonu ve Python
giriş dosyasını seçtirir, çalışacak kaynak ve SHA-256 değerini gösterir.
Yerel operatörün CSRF doğrulanmış oturumu, önizlemenin tek kullanımlık
120 saniyelik belirteci ve tam revizyon/çalışma planı özetiyle bağlanır.
Onaydan sonra dosya yeniden okunup eşleştirilir; Rust köprüsü yalnız
stdin içinden sınırlandırılmış kaynak snapshot'ını alır, tekrar
bağlayıp doğrulanmış native runner'a verir. Doğrudan host komutları,
ağ erişimi, dış dosyalar ve otomatik dosya kaydetme yoktur. Kaynak
değişmez; çıktı ve gerçek çıkış kodu kullanıcıya görünür.

Ayrı `coding-wasi-app-qa` adayında gerçek HTTP ve React yolu
kullanılır. Normal kurulum kompozisyonu bu kontrollü aday hizmetini
henüz açmaz; üretim yetkisi, dağıtım ve lisans bildirimi tamamlanmadan
çalıştırma düğmesi normal pakette görünmez. Testler gerçek native
çıktıyı ve oturum/CSRF/onay/replay sınırını doğrular; kullanıcı
bilgisayarındaki fiziksel Windows kabulü ayrıca gereklidir.

### P0.69 — pinli upstream bildirim envanteri

Wasmtime v52.0.1 resmi release C API kaynak commit'i
f2806c6e85233af950703a0b7df4a804458563ed ve her iki yayımlanmış SDK
SHA-256 değeri eşleştirildi. Upstream CMake full-feature release
ayarlarıyla cargo tree --locked --edges normal,build: Linux 232,
Windows 236, birleşik 239 paket (200 registry arşivi). Her registry
arşivi Cargo.lock checksum ile doğrulanır; eksik crate lisansları
tam upstream source commit'ten sabit Git blob + SHA-256 ile alınır.
ITTAPI'nin çift lisans seçeneklerinden BSD-3-Clause kullanılır;
MPL option-ext için tam kaynak crate arşivi de bildirim paketindedir.
CPython 3.14.11 kaynak lisansı, Doc/license.rst, HACL MIT başlıkları,
WASI SDK24 ve pinli wasi-libc/musl/LLVM bildirimleri korunur.
Bağlanıp bağlanmadığı belirsiz build/target bağımlılıklarının
bildirimleri muhafazakâr olarak dahil edilir.

tools.collect_coding_notices gerçek upstream girişlerden tekrar
üretilebilir dosya envanteri oluşturur. build_coding_runtime,
ayrı SHA-256 pinli bildirimi adayın licenses/THIRD-PARTY-NOTICES.zip
dosyasında taşır ve runtime bütünlük envanterine dahil eder. Adayın
QA/dağıtım bayrakları değişmez; bu bildirim envanteri hukuki onay ya
da production release değildir. Doğrulanmış normal paketleme ve
kullanıcı kabulüne kadar ürün çalıştırma kapısı ayrı kalır.

Nova10'un Windows/Linux coding-wasi-app-qa feature dalındaki birleşik
14 harici Rust host crate'i de ayrı Cargo.lock ve target closure
kaydına alınmıştır; bunların metinleri aynı bildirime eklenir.


### Windows ConPTY yönlendirilmiş standart akışlar (31 Aralık 2026)

CI 52912663743, 7e2c4ea: sabit sonda işareti CI stdout üzerinde göründü,
ConPTY transkripti 79 bayt ve süreç çıkışı 0 olmasına rağmen işareti içermedi.
Böylece önceki post-exit bekleme tek başına yeterli değildir. Microsoft
Terminal [#11276](https://github.com/microsoft/terminal/issues/11276)
aynı yönlendirilmiş stdio davranışını ve STARTF_USESTDHANDLES + null
standart handle çözümünü belgeliyor. QA başlatıcısı şimdi bu bayrağı
açıkça kullanır; handle inheritance hâlâ kapalıdır. Ayrı sabit Windows
sondası üç ebeveyn akışını da yönlendirir; yalnız bağımsız ConPTY içinden
okunan işaret sonucu tam PASS satırı kabul edilir. Dış logda görülen
işaret veya başarılı process exit yeterli değildir. Native yeni koşu
gereklidir; ürün koduna ve yetkilendirmeye dokunulmadı.
