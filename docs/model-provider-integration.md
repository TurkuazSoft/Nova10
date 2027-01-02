<!--
Dosya Yolu: REPO_ROOT/docs/model-provider-integration.md
Amac: Birlesik model saglayici ayarlari ve guvenli model edinme kontrati
Modul - Markdown Documentation
Version: 0.1.0
Aciklama: P0.71 ve sonrasi, kullanici onayli kapsam; PLAN, henuz uygulanmadi
Bagimli Oldugu Katman: WebUI | Service | Provider Adapter | Portable Runtime
-->

# Model saglayicilari — P0.71+ gelistirme kontrati

Durum: PLAN. Baslangic SHA: `d037345ce70f3045f6468ded8631e72b5e1c49ea`.
30 Aralik 2026 kullanici istegi: resmi Bilge dahil birden fazla model
kaynagi ve bulut API'si, tek Ayarlar > Model Saglayicilari sekmesi.

## GOAL / scope

- CANONICAL_ENTRYPOINT: normal `nova10.exe` ve mevcut WebUI Ayarlar.
- DELIVERABLE: birbirinden bagimsiz eklenebilen/test edilebilen/kaldirilabilen
  saglayici baglantilari; model katalogu, yetkili indirme ve yerel model
  calistirma, istege bagli bulut inference. Mevcut Ollama yolu varsayilan.
- IN_SCOPE: mevcut owner session/CSRF, `services/local_model_catalog.py`,
  `services/local_model_acquisition.py`, `webui/src/ModelDownloads.tsx`,
  ilgili adapter/controller/view ve odakli testler; mevcut portable runtime.
- NON_GOALS: alternatif executable/uygulama, AURA/Work authority, global
  paket kurulumu, otomatik bulut fallback, otomatik ucretli cagrilar, main
  merge/release, model agirliklarini kaynak depoya veya dagitim paketine koyma.
- REPO_BRANCH: TurkuazSoft/Nova10, feat/nova9-revision, taslak PR #4.
  Isleme baslamadan uzak HEAD tekrar dogrulanir; gelistirme sha/kanitla ilerler.
- BLOCKERS: resmi agirliklar gated; yetkili kullanici token'i ve kosul
  kabulunden once gercek Bilge dosya/engine testi NOT_RUN. Canli inference
  uygunlugu saglayicinin model mapping'ine ve hesap yetkilerine bagli.

## Tek menu, ayri yetenekler

| Saglayici | Yerel indirme | Bulut inference | Siralama |
| --- | --- | --- | --- |
| Ollama | Mevcut registry yolu | Bu kapsamda mevcut yerel yol korunur | Regresyon |
| Hugging Face Hub | Yetkili snapshot | Hayir, ayri saglayici | P0.71+ oncelik 1 |
| Hugging Face Inference | Hayir | Kullanici secimli | Oncelik 2 |
| ModelScope Hub | Repo/revizyon indirme | Bu fazda hayir | Oncelik 3 |
| OpenRouter | Hayir | Kullanici secimli | Oncelik 4 |
| NVIDIA API Catalog | Bu fazda hayir | Hosted model API | Oncelik 5 |

Bunlar hedef adapterlar; uygulanmamis adapterlar aktif veya hazir
gosterilmez. Ortak kart/presentation kontrati, kaynak-turu ve model
yetenekleri metadata'dan gelir. Her saglayici bagimsiz durum, maskeli
kimlik bilgisi, baglanti testi, kaldirma/yenileme, lisans ve maliyet
gosterir. HF Hub ve Inference ayri kartlar, tek sekme. Mevcut model
edinme ekranina ikinci paralel akis ekleme.

## Guven sinirlari / veri

- Owner baglantisi ve CSRF zorunlu, secret yalniz uygulama oturumu
  belleginde; kullanici yerel formda girer. DB, backup, export, log,
  hata metni, komut satiri, git veya model promptu icine girmez.
  Kaldirma/oturum kapatma ilgili anahtari gecersiz kilmalidir.
- Baglantiyi test etmek model cagrisi yapmak degildir. HF token scope
  ve model erisimi ayri; 401/403/revoked ayrimi. Harici islem yalniz
  dogrulanmis sabit HTTPS host/path, bounded response, timeout, TLS.
  Redirectlerde Authorization header baska hosta tasinmaz; SSRF,
  credential echo, key karismasi veya bilinmeyen endpoint yok.
- Bulut istegi varsayilan kapali. Yalniz gorunur provider/model secimi,
  hangi verinin gonderilecegi ve kota/ucret bilgisi. Ucretli gecis
  kendiliginden olmaz; chat/project/memory/file context'i sessizce
  aktarilmaz. Bulut modeli AURA veya native authority kazanmaz.
- Yerel edinme: model/revizyon, dosya allowlist, boyut + SHA-256,
  disk/arch on kontrolu, staged atomik yazma, iptal/tekrar ve
  onceki dosyalari koruma. `runtime/` disina yazma yok; model kodu
  otomatiken calistirilmaz. Yeni portable donusturucu ancak pinli, hash
  ve lisans dogrulanmis girdilerden; sistem PATH/global kurulum yok.

## Bilge

Resmi 9B Base = metin tamamlama, Qwen3, ham Safetensors ~18.1 GB.
Resmi Gemma3 27B Translate = TR/EN ceviri; genel sohbet olarak
etiketlenmez. Kivilcim topluluk Instruct modeli ayni kalir.
Kullanim kosullari resmi sayfada kullanici tarafindan kabul edilir;
Nova10 ikinci bir sahte lisans onayi toplamaz. Indirme gercek
calistirma demek degil. Pinned Ollama Safetensors import ve/veya
onceden dogrulanmis yerel GGUF donusum/quantization yolu model bazinda
test edilir. "Built with Bilge" resmi atif linki korunur.
Resmi model adlari ve kaynak revizyonu farkli modelle degistirilmez.

## Kabul kapilari

1. Owner/CSRF, ayri tokenlar, iptal/oturum temizleme, gizli bilgi
   tasinmamasi, eksik auth / gecersiz token / gated / kota.
2. Katalog ve scoped download happy/negative path; boyut, disk,
   digest, iptal, eski modellerin korunmasi; public kucuk analog
   fixture ile gercek Windows/Linux import; resmi gated dosya
   icin ayri yetkili kullanici kabul testi.
3. Ayni modelin bulut ve yerel kimligi ayri; maliyet metadata'si
   bilinmiyorsa ucretli cagriyi otomatik baslatma. Synthetic request
   transport ve gercek izinli public provider denemesi ayri rapor.
4. WebUI gercek paired Chromium: tek sekme, ayri kartlar, masked
   form, durum/hata/iptal, klavye/mobil/tema, Ollama regresyonu.
5. Exact SHA Foundation CI platform testleri ve Windows portable
   paket; manifest/SHA, mevcut veri/model ve update/rollback korunur.
   Owner PC ve resmi gated model kullanimi gercek sonuc gelene kadar
   NOT_RUN. Her fazin kod/test/CI kaniti ayri; plan veya fixture
   production kabul degil.

## Resmi referanslar

- [HF user access tokens](https://huggingface.co/docs/hub/security-tokens)
- [HF gated models](https://huggingface.co/docs/hub/models-gated)
- [HF file download](https://huggingface.co/docs/huggingface_hub/package_reference/file_download)
- [HF inference pricing](https://huggingface.co/docs/inference-providers/pricing)
- [Bilge license](https://bilge.gov.tr/license/)
- [Ollama import](https://docs.ollama.com/import)
- [ModelScope CLI](https://www.modelscope.ai/docs/sdk/cli)
- [OpenRouter API](https://openrouter.ai/docs/api_reference/overview)
- [NVIDIA NIM](https://docs.api.nvidia.com/nim/docs/overview)

## P0.71 — baglanti / erisim on kontrolu (uygulama adayi)

Ayarlar > Model Saglayicilari ekraninda Ollama kataloguna baglanti ve
iki bagimsiz HF karti var. Uygulama sadece owner-paired HTTP + CSRF
ile `/api/model-providers/{status,configure,check,remove,access}`
islemlerini sunar. Anahtar girisi ag istegi yapmaz; "Hesabi dogrula"
sabit TLS `huggingface.co/api/whoami-v2` ile kimligi kontrol eder,
write rolunu reddeder. Hesap dogrulama inference yetkisi degildir.
Model erisim kontrolu sadece sabit repo/revizyonun ilk agirlik
dosyasina HEAD yollar; exact commit, LFS SHA-256 ve byte boyutu
eslesmeden yetkili gostermez. Redirect takip edilmez. HF'nin
`401 GatedRepo` cevabi model erisimi reddi olarak ayrilir.

Public repo metadata'sindan sabitlenen envanter:

| Kaynak | Dosya | Ham bytes |
| --- | ---: | ---: |
| Bilge 9B Base | 9 | 18,074,327,024 |
| Bilge 27B Translate | 28 | 54,899,669,658 |

Bunlar indirilmis agirlik degil; `.gitattributes` haric sabit
agirlik/katalog/dokuman metadata kaydi (LFS SHA-256 ve normal
dosyalarda Git blob SHA-1). Public unauth HEAD her iki dosyada
401 GatedRepo dondu. Gercek kullanici anahtari yok; olumlu canli
erisim, tam dosya indirme, GGUF/import ve inference NOT_RUN.
Sonraki paket: guvenli staged download ve byte-level checks ile
HF Hub indirme; mevcut Ollama Registry pull kontrati degismez.

Yerel: 7 yeni paired HTTP ve transport testi, 61 odakli regresyon
testi, 49 Node testi, TypeScript/Vite build ve static contract PASS.
Gercek browser smoke senaryosu eklendi, bu runner'da Chromium
wrapper binary'si yoktu (exit 127); pinli Playwright browser
indirmesi HTTP 403. Dolayisiyla browser runtime NOT_RUN; native
Windows paket testi CI adayi icin eklenmistir, bu anda NOT_RUN.
Dogru npm cache yolu ile ilk ortam cache hatasi giderildi.

Tam yerel Python kesfi: 874 test, 1 mevcut platform skip, 0 hata.
Paket ve composition odakli 31 test PASS. Dogrulanmis kaynak scope
disinda degisiklik yok. Uzak CI ve gercek Windows kabul sonucu ayrica
exact SHA ile kaydedilecek.

## P0.72 — sabit HF snapshot indirme (uygulama adayi)

Hugging Face Hub kartinda hesap ve ilgili sabit agirlik erisimi
dogrulandiktan sonra kullanici dosya boyutunu gorur ve indirmeyi
ayrica onaylar. UI ilerleme, iptal ve acik tekrar komutu sunar;
Ollama katalogu ve HF Inference baglantisi degismez. Indirme
yalniz portable `runtime/model-providers/huggingface/` icinde
benzersiz yeni klasor olusturur. Mevcut model/snapshot uzerine
yazmaz. Her dosya pinned boyut + SHA-256 veya Git blob SHA-1
ile streaming dogrulanir; son marker ancak tum dosyalar
eslestiginde yazilir. Import katmani dosyalari tekrar dogrulamali;
marker tek basina motor kabul kaniti degildir. 256 MiB disk payi
ve toplam boyut her dosya oncesi kontrol edilir. Iptal/hatada
yalniz bu denemenin klasoru temizlenir; yarim indirme otomatik
tekrar etmez. Onayli uzun indirme UI'nin 15 dakikalik oturum
suresinden bagimsiz olarak yalniz sabit snapshot icin bellekte
calisabilir; logout, yeni oturum, Hub anahtarini degistirme veya
silme halinde iptal edilir. Anahtar kalici olarak kaydedilmez.
Bu fazda tekrar indirme sifirdan; dosya bazli resumable aktarim
ve mevcut dogrulanmis snapshot'i tekrar kullanma sonraki faza
kaldi. Ayni anda Ollama motor kurulumu veya model import/pull
baslatilmaz; yerel sohbet mevcut kurulu modelle devam edebilir.

TLS sabit HF origin; git blob cache redirect yalniz exact
repo/revizyon/dosya ve beklenen etag ile kabul edilir.
CDN hedefleri sabit liste; Authorization asla CDN'ye iletilmez.
HTTPS disi/unknown host, ikinci redirect, degisen boyut ve digest
reddedilir. Signed URL ve kimlik bilgisi rapora/loga yazilmaz.
Ollama import, quantization, sohbet ve bulut cagrisina izin
verilmez. Resmi Bilge dosyalari/anahtari ile canli kabul NOT_RUN.

Public analog: hf-internal-testing/tiny-random-bert
`f171d7baecaf37b5da5a3616d8833b9969753535`, config.json +
model.safetensors toplam 520760 byte. Gercek public metadata ve
HF exact cache redirect gozlemlendi. Ortam dogrudan TLS
baglantisini acamadi (NETWORK_FAILED); ayri kimlik bilgisi
icermeyen bulut HTTP proxy test transportu ile iki dosya
gercekten indirildi, staging byte/hash dogrulamasi PASS.
Urunun dogrudan TLS happy path'i sentetik; Windows/gated
canli test PASS degil. Hicbir resmi gated dosya indirilmedi.
P0.71 Foundation CI 52688009815 basarili.
P0.72 880 testlik tam yerel Python kesfi (1 mevcut skip),
son degisiklikler icin 14 owner paired HTTP + transport/disk/iptal odakli test,
WebUI 49 unit ve TypeScript/Vite/static contract PASS.

## P0.73 — dosya bazinda devam ve source-format on kontrol

- Tamamlanmis her dosya boyut/digest eslesmesinden sonra benzersiz
  gecici dosyadan no-replace olarak yayinlanir. Kesilen mevcut dosya
  temizlenir, onceki dogrulanmis dosyalar kalir. Surec kesilirse
  kalan `.part-*` dosyalari otomatik silinmez veya kullanilmaz.
- Ayni pinned snapshot'in mevcut dosyalari bastan byte-level rehash
  edilir. Marker, dosya boyutu veya UI bilgisi tek basina guven
  kaniti degildir. Hatali yerel dosya uzerine yazilmaz veya otomatik
  yeniden indirilmez; acik uyari verilir. Tam snapshot rehash sonrasi
  ag istegi olmadan yeniden kullanilir. Eksikler icin disk on kontrolu
  kalan boyut + pay ile hesaplanir. OS kilidi eszamanli stage islemini
  engeller; kaza sonrasi kilit otomatik serbest kalir.
- Ayarlar karti oturumlar arasinda diskte bulunan tam/eksik dosya
  boyutunu salt okunur gosterir; olcum **dogrulanmamis** olarak
  etiketlenir. Indirme/tekrar acik kullanici onayi ve yetkili HF
  erisimi gerektirir.
- Resmi public HF API metadata (pinned P0.71 revizyonlar) mimarileri
  `Qwen3ForCausalLM`/qwen3 (9B completion), ve
  `Gemma3ForConditionalGeneration`/gemma3 (27B translation).
  `config.json` exact digest, bounded JSON, Safetensors header
  offsets ve shard index uyumu yerel snapshot sahasinda kontrol
  edilir. Remote code veya model calistirma yok; kaynak on kontrolu
  gecerli olsa dahi motor uyumlulugu test edilmeden import edilmez.
- Sabit Ollama v0.40.26 kaynak commit
  `e26e8ad74e547a85e3c723c7410cee2ffe87cedf` icin
  [import dokumani](https://github.com/ollama/ollama/blob/v0.40.26/docs/import.mdx)
  directory tabanli `ollama create` ve GGUF import yolunu tanimliyor,
  fakat iki resmi modelin exact mimarisi/agirliklarinin basarili
  calismasini garanti etmiyor. Native import, quantization ve model
  kullanim testi sonraki kapidir; burada import yetkisi acilmadi.
- Gercek public analog, pinli tiny-random-bert config + Safetensors:
  ilk denemede config tamamlandi, kontrollu kesinti; tekrar yalniz
  520212-byte agirlik dosyasini indirdi; tam snapshot rehash tekrarinda
  sifir ag istegi. Toplam 520760 byte, iki HTTP dosya istegi.
  Public cloud proxy test transportu; resmi gated / urun direct TLS /
  Windows import ve inference NOT_RUN. Synthetic format preview ve
  51 odakli Python testi, 49 WebUI unit, TypeScript/Vite ve
  static contract PASS. P0.72 Foundation CI 52691640503 PASS.

## P0.74 — owner-onayli yerel Ollama aktarim adayi

Ayarlar > Model Saglayicilari > HF Hub kartinda diskte tum source
dosyalari gorundugunde deneysel yerel aktarim secenegi var.
Yalniz explicit owner/CSRF, sabit repo/revizyon ve hazir owned
Ollama v0.40.26 kabul edilir; HF anahtari bu yerel islemde
kullanilmaz. Aktarim tum source'u tekrar hash'ler, exact config/
header/index kontrolu gecmeden blob gondermez. Sabit loopback
`/api/blobs/<sha256>` HEAD/POST ve `/api/create` (files map)
kullanilir; var olan adresli blobun boyutu ve SHA-256'i da
yerel store'dan kontrol edilir. Yalniz pinned dosyalar kullanilir.
Explicit onay oncesi/sonrasi diske yazan genis cakisan isler
engellenir; source, mevcut modeller ve global PATH degismez.
Ham agirlik aktariminda ilave 3x ham boyut + 256 MiB disk payi
konservatif rezerv edilir (upload, staging, model output).
Quantization otomatik baslatilmaz.

Model kimligi `nova10-bilge-9b-base:<rev>-<nonce>` veya
`nova10-bilge-27b-translate:<rev>-<nonce>`; var olan ayrilmis
model veya aktarim kaydi tekrar yazilmaz. Motor inventory exact
digest gozlenirse source yaninda yeni salt-record JSON yazilir;
kayit tek basina sonraki oturumda motor dogrulamasi degildir.
Genel sohbet, profil ve decision secimi bu iki ayrilmis ismi
kabul etmez. UI motor aktarilmis adayini *inference not tested*
olarak gosterir. 9B completion ve 27B translation icin ayri
kullanim/gercek yanit/quantization sonraki kapidir. Basarisiz
aktarimda user snapshot'i veya var olan motor bloblari silinmez.

Pinned Ollama source: [server/create.go](https://github.com/ollama/ollama/blob/v0.40.26/server/create.go)
`fileType == "safetensors"` yolu `createSafetensorsModel` ile
files map'ini staging'e alarak ortak native create pipeline'a
gonderir; eski GGUF-only fallback'i kullanilmaz.
P0.73 exact Foundation CI 52696416227 PASS.

63 odakli Python testi ve ilave 4 import fixture testi (gercek HTTP loopback sentetik motor,
rehash/tamper, cancel, tag overwrite deny, CSRF ve normal
model seciminden ayirma), 49 WebUI ve TS/Vite/static PASS.
Canli Windows QA icin [hf-import-qa] exact source marker'i,
disposable package engine'in son import acceptance asamasinda
pinli public tiny-random-Qwen3ForCausalLM
`hf-tiny-v2/tiny-random-Qwen3ForCausalLM@83217dfd70960a582c6cbbe3ec35b2d270799a2a`
dosyalarini (50316917 byte, exact byte/hash) indirip ayni
import primitive ile aktarir, mevcut inventory korunumu,
normal secim reddi ve bir gercek raw inference adimi kontrol eder.
Bu test resmi Bilge dosyasini kullanmaz ve gercek onay
sonucu gelene kadar NOT_RUN; Linux native test ayri kaldi.
CI marker yoksa pahali public native test kosulmaz.

Public Qwen3 fixture bulut proxy transportu ile gercekten indirildi: 50316917 byte, tum 6 dosya exact digest PASS ve kaynak format on kontrolu PASS. Ilk denemede HF yeni resmi `us.aws.cdn.hf.co` signed CDN redirect gozlemlendi; sabit allowlist bu exact host ile genisletildi (Authorization yok). Tekrar tam public download PASS. Native Windows engine create/inference halen CI bekliyor.

## P0.75 — raw Safetensors engeli ve GGUF alternatif kaniti

P0.74 exact CI 52697938461: Linux/Windows foundation ve dependency
review PASS (3/4), Windows portable native public Qwen3 import
`QA_DESKTOP_HF_IMPORT_ENGINE_REJECTED` nedeniyle FAIL. Source
download, blob dogrulama ve yerel motorun create kapisina kadar
gelindi; model inference baslamadi. Onceki genel hata metni exact
engine nedenini ayirt etmedigi icin kesin sebep iddia edilmez.
Pinned Ollama v0.40.26 [create/verify.go](https://github.com/ollama/ollama/blob/v0.40.26/create/verify.go)
ve [mlxrunner/client.go](https://github.com/ollama/ollama/blob/v0.40.26/mlxrunner/client.go)
source incelemesi, Safetensors create pipeline'in kayitli MLX
mimarisi ve yuklu MLX runtime kontrolunu zorunlu tuttugunu
dogruladi. Bu kontrolu Force/skip ile gecmedik. Raw aktarim
dugmesi urunde kapali; HF download ve mevcut modeller korunuyor.
Motor hatalari artik yalniz sabit, arindirilmis kategorilere
ayrilir (MLX runtime/mimari, GGUF zorunlulugu, memory/unknown).

GGUF alternatifinin secimi ve gercek kaniti:
- llama.cpp b6000, commit `4762ad7316dcdec20016ab5985fb46a27902204d`;
  [official converter](https://github.com/ggml-org/llama.cpp/blob/4762ad7316dcdec20016ab5985fb46a27902204d/convert_hf_to_gguf.py).
  Exact source archive 25,256,607 bytes, SHA256
  `06b6a3a1c2d12becc05d02c701274ab1f6d033399b4a20a166b919289e19233c`.
  QA Python 3.12 CPU dependency lock'lari Windows/Linux ayri,
  hash-locked ve binary-only; sistem Python/PATH kurulumu yok.
  Converter yalniz disposable public fixture ile offline ortamda
  calisti; gercek kullanici modeline otomatik uygulanmadi.
- Ilk public fixture'in yeni tokenizer formatinda
  `extra_special_tokens` listesi, pinli Transformers 4.57.1 ile
  uyumsuzdu. Source dosyasini degistirmedik. Bunun yerine orijinal
  `onnx-internal-testing/tiny-random-Qwen3ForCausalLM`
  `8da63a21f5e9c57339f8d726b897d1d94eece596` 10 dosya,
  35,383,435 byte exact digest dogrulamasi ve F16 GGUF conversion
  PASS. Son sabit QA isimli Linux output 15,683,552 byte,
  SHA256 `9a24827561b13395b1fca25780e99087ae0ba34dfeb73beca461221377306190`.
  GGUF v3, architecture qwen3, file type F16 ve tensor metadata
  dogrulandi. Pinned official llama.cpp b6000 Ubuntu x64 binary
  ZIP SHA256 `66244356dd242ae3a2510929ec4a840db65a3f9e7ad712918dbf02a266badfa5`
  ile CPU `llama-cli` bir gercek token uretimi PASS.
  Bu Linux llama.cpp, **Ollama native acceptance degil**.
- Windows CI exact `[hf-gguf-qa]` marker'i hash-locked py312
  ortaminda ayni public fixture'i convert eder; disposable
  gercek owned Ollama'da GGUF blob/create + inventory + bir gercek
  inference adimini, mevcut modellerin korunmasini test eder.
  Native Windows sonucu gelmeden product GGUF aktarimi acilmaz.
- Bilge 27B Gemma3 ConditionalGeneration icin b6000 source'da
  tokenizer.model zorunlu; P0.71 pinned resmi envanter yalniz
  tokenizer.json iceriyor. B6000'i 27B icin zorlamiyoruz; yeni
  exact converter pin ve tokenizer.json destege sahip upstream
  yontemi, public Gemma3 analog ile ayri test edilmeli.
  Eski source veya eksik tokenizer yeniden uydurulmaz.
- 66 focused Python testi PASS. P0.74 Windows raw import FAIL
  korunuyor; resmi gated Bilge, 27B converter, gercek Windows
  owner testleri ve product portable converter henüz NOT_RUN.

## P0.76 — tek portable dönüştürücü ve JSON-only Gemma3 kanıtı

P0.75 exact CI 52700897729: Windows portable QA
(job 163099779915) PASS, gerçek public Qwen3 GGUF Ollama import
ve en az bir actual token PASS. Hosted Linux (job 163099779533)
dönüşümden önce Python3.12 komutu yok (127) FAIL; Linux yerel
CPU kanıtı ayrıdır. Exact official actions/setup-python v6
ece7cb06caefa5fff74198d8649806c4678c61a1 ile yalnız QA
marker için Python 3.12.16 provisioning eklendi.

Kullanıcının iki ayrı runtime biriktirmemesi için ilk b6000
ürün hazırlığı **yayınlanmadan** tek yeni model dönüştürücüsüne
geçildi. Official llama.cpp b13043 commit
6606b17dd38199a6320ea788536ab14007ebe60c, source archive
40,458,891 byte SHA256
ab53b854c9eb6a066eef635cc4996708b58f5e189be42943b11396e7a1ea96a3.
[Gemma source](https://github.com/ggml-org/llama.cpp/blob/6606b17dd38199a6320ea788536ab14007ebe60c/conversion/gemma.py)
exact JSON tokenizer fallback içerir; tokenizer.model uydurulmadı.
PyTorch 2.11.0 CPU, Transformers 4.57.6, NumPy 2.2.6
ile hash-locked isolated Linux QA venv (27 wheels).

Gerçek public mekanik proof (resmî Bilge ağırlıkları değil):
- Qwen3 fixture önceki pin, 35,383,435 source byte; yeni converter
  F16 output 15,683,680 byte, SHA256
  63f5d2862d10f81594ca5442cc6ab1cacb174402501be1a963113543458b9027.
- JSON-only Gemma3 ConditionalGeneration fixture
  onnx-internal-testing/tiny-random-Gemma3ForConditionalGeneration@d9b652fa5a39faa97dd62d521ccc65e7db5d9547
  87,951,889 source byte; exact F16 text GGUF 48,357,984 byte,
  SHA256 949dff2b5092f10dfe23db4159c949f00845e3e8fcb45b446fdb3ff6776064db.
- Official llama.cpp Linux CPU b13043 archive 23,819,006 byte,
  SHA256 97afa2b9ca26cbec258f5dccd9f1dc05a0d3ec2b498fef13df67a8ab12a16831;
  iki GGUF ayrı gerçek CPU completion bir token PASS.
  Gemma HF AutoTokenizer vs GGUF llama-tokenize Türkçe diakritik,
  decimal, CRLF/menu placeholder ve chat-control örnekleri: 4/4 exact
  token ID parity. Random ağırlıklar çeviri kalitesini kanıtlamaz.
  Yeni converter Windows Ollama import ve actual token CI bekliyor.

### Portable runtime hazırlığı (owner onaylı, modelden bağımsız)

runtime/model-providers/gguf-converter/b13043-py312/:
Py standalone official Windows amd64 CPython 3.12.16 release 20261215
47,572,318 byte SHA256
b5bd28026facbca690b9bd546d98e638a1fa9351298de0896f0d31073c4e7a81.
27 exact Windows wheel + exact converter archive + Python,
toplam 244,172,301 byte, fixed HTTPS host allowlist ve SHA-256.
config/gguf-converter-win-amd64.json byte pin, bütün 29
asset gerçekten indirildi ve hash doğrulandı; deterministic wheel
extraction (pip ve wheel script execution yok), archive paths/link/
case-collision/limit controls. Windows purelib/platlib placement,
nonimportable wheel data ayrı. Yerel gerçek payload 21,962 files,
737,337,348 byte, SHA256 inventory
7a9f61c50a899d347e429e418b8f2d59d0753152cc654ef12e330c7dc6424daf,
tam rehash PASS. 2 GiB install disk preflight; model dönüşüm alanı
ayrıdır. Existing payload overwritten değil; lock, unique staging,
cancel ve corrupt payload fail closed. No global PATH, no automatic
install, no token forwarded. Hazırlama / cancel owner+CSRF API ve
provider kartında gerçek iş var; model dönüştürme/aktarımı henüz
kullanıcıya açılmadı. Native QA marker
[hf-portable-converter-qa] gerçek paired product prepare route,
exact reuse, extracted portable Python+deps+source ile Qwen/Gemma
public fixture conversion ve owned Windows Ollama import/inference
test eder; CI sonucu henüz NOT_RUN. Mevcut kullanıcı Ollama
modelleri korunur; resmî gated modeller kullanıcı yetkisi olmadan
indirilmez, real owner acceptance NOT_RUN. 71 focused Python,
49 Node ve TypeScript/Vite/static PASS.

HF Inference Providers [official pricing](https://huggingface.co/docs/inference-providers/en/pricing)
30 Aralık: ücretsiz hesapta dahil inference kredisi yok; kredi
satın alma/PRO ayrıdır. İki resmî Bilge için public Hub metadata
expand=inferenceProviderMapping sonucu boş mapping; provider deployment
yok. UI ayrı Hub ve Inference durumunu ve ücret uyarısını gösterir;
hesap doğrulama modeli bulutta çalıştırmaz, billable çağrı yok.

### P0.76b native QA diagnostic correction

Exact P0.76 run 52706361896, Ubuntu/Windows Foundation and dependency
review PASS; Windows portable QA failed in `native-windows-model-acquisition`
with `QA_LOCAL_MODEL_RUNTIME_ERROR`. Previous model pull, owned portable
Ollama, and package-integrity stages passed. Failed receipt artifact
18222501492; no test package published. The sanitized receipt did not
identify the specific converter step, so conversion failure root cause
is not confirmed. Distinguish paired prepare, exact payload rehash, source
verification, converter subprocess, GGUF metadata validation, and actual
Ollama import. Allowlisted failure category and exit code only; no raw
subprocess output or credentials. Fixed a separately confirmed QA bug:
the metadata probe compared every architecture to `qwen3`, including
Gemma3. The selected expected architecture is now passed to the probe;
F16/type and tensor checks remain mandatory. This correction does not
change or enable the product import gate. Rerun same explicit native QA
markers; actual official Bilge and physical owner acceptance remain NOT_RUN.


### P0.76c Windows failure isolated to portable conversion

Exact P0.76b run 52707582315: dependency review and Windows/Linux
Foundation PASS; actual Windows portable QA failed after the paired
prepare, installed payload rehash and exact Qwen source verification.
Native b13043 Qwen conversion exited 1 after about 7 seconds with
`QA_GGUF_CONVERSION_FAILURE architecture qwen3 category MODULE_MISSING`
(12,236 output bytes). This is before new converter GGUF metadata
validation and Ollama import, not an Ollama engine failure. Actual
missing module identity not yet proven. Independent exact upstream
archive and Windows Python/Torch/Transformers/NumPy/setuptools wheels
were downloaded and SHA-256 verified; no missing dependency assumed
from the generic exception.

Added an explicit-marker early Windows preflight of the same product
payload and pinned Qwen fixture, before the package build. Diagnostic
bootstrap reports only bounded module identifiers and pinned
payload-relative traceback frames (no exception text, absolute paths,
or credentials), so the minimal native failing step can be diagnosed
without repeatedly building the full package. Existing end-to-end
Windows package obligations remain unchanged if preflight succeeds.
No product activation or official Bilge acceptance is asserted.


### P0.76d verified Windows getpass/cache failure

P0.76c exact run 52713310323 isolated the same native Qwen failure
before package build: `ModuleNotFoundError pwd`, causal chain from
Transformers auto tokenization through torch/_dynamo/package.py:1173
and torch/_inductor/runtime/cache_dir_utils.py:17,23 to CPython
Lib/getpass.py:168. Verified exact pinned Torch wheel source:
`cache_dir()` calls `default_cache_dir()` when
TORCHINDUCTOR_CACHE_DIR is missing; the default calls getpass.getuser().
The exact standalone CPython source's getuser() tries
LOGNAME/USER/LNAME/USERNAME, then imports Unix-only pwd.
The intentionally scrubbed child environment omitted all four.
This is not missing model data, an Ollama fault, or a need for a
new Python dependency. Set a non-personal fixed child USERNAME and
explicit per-job temp TORCHINDUCTOR_CACHE_DIR, keep all secrets and
real identity out, keep offline and hash/ownership gates. Shared
conversion_environment is fixed for subsequent product work; no
changes to pinned assets or global configuration. Regression proves
getpass.getuser() still works when pwd is deliberately unavailable.
Real isolated Windows preflight and full package test are both
required before reporting the newer converter ready.

### P0.77 explicit local F16 GGUF conversion and owned engine import

P0.76d exact CI 52713924489: 4/4 PASS. Exact artifact 18225452934
(outer SHA256 2f34377c7639d22e3db9b115a613af1caac0695d4793c6815b34046b72f26fc5)
downloaded and verified; receipt confirms paired prepare, 21,962-file
payload rehash/reuse, real Windows b13043 Qwen3 and JSON-only Gemma3
F16 conversion, owned Ollama import and at least one evaluated token
for each, existing model preservation and ordinary chat exclusion.
Qwen output 15,683,680 bytes SHA256
8d65b21fd23ce05cee3309467b17162057919fc48d5b956f2205552513f5b133;
Gemma output 48,357,888 bytes SHA256
74fd10535a1ad9c938de46b7748e8c623cd46e7b623e3b6fdcfab0aa1b14a00a.
The public tiny random fixtures prove format/engine mechanics, not
Bilge weights or translation quality. Native test output bytes can
differ across architectures/build invocations; actual receipt hashes,
not assumed Linux equality, establish exact provenance.

Product development candidate now uses the verified converter only
from the existing paired owner/CSRF import action. Raw Safetensors
engine import remains disabled in the product. A prepared portable
converter is required (no silent setup); source snapshot is restricted
to the exact manifest, complete and rehashed; only pinned files are
copied into owned unique staging. Source preview checks architecture
and tensor layout; copy is checked again. Fixed Python executable,
offline limited child environment (no credentials or remote code),
fixed arguments, no shell/ambient paths; native Windows suspended
process assigned to its own kill-on-close Job Object before resume.
Cancellation and timeout close only that job; no existing process
termination. CPU F16, temp file mode, conservative separate space
checks for conversion and upload, explicit owner confirmation. No
quantization yet. Native metadata probe checks architecture, F16 flag
and tensors; GGUF header/digest independently recorded. Canonical
output path derived from pinned source and converter manifest; existing
candidate must rehash source+output and re-run metadata probe in
temporary copy, never trust a marker or overwrite previous output.
Combined importer requires owned Ollama v0.40.26; verifies actual
content-addressed blob bytes, rejects reserved alias collisions and
inventory changes, does not replace existing models, stores explicit
source and output provenance. Result is imported_inference_not_tested;
base/translation aliases remain excluded from regular chat/decision
settings. No gated data or credentials included. Owner may cancel;
source and completed candidate retained. Specialized task routes and
quantization remain separate phases.

Windows QA marker now tests actual product runner/receipt/import,
both pinned public fixtures, candidate reuse, duplicate rejection,
native process-tree cancellation and actual one-token inference. The
early isolated converter preflight remains mandatory, and all original
Foundation/coding/portable package acceptance gates remain.


### P0.77b CI host dependency isolation

Exact P0.77 run 52718341524: dependency review and isolated direct
converter preflight PASS; Windows/Linux Foundation failed in the
combined import test due to eager import of psutil by
portable_ollama_process on dependency-free CI host Python. Full Windows
package got through paired converter preparation but then stopped
before new converter payload/runner markers (generic ModuleNotFoundError);
no package published, actual new process/receipt/import NOT_RUN.
Moved native process bindings to actual execution and psutil import
to the existing Ollama listener ownership method only; if missing,
ownership fails closed. Native cancellation proof now uses Windows
wait-only process handles for the two known disposable test PIDs,
not host psutil or PID termination. Added the new conversion test
module to Foundation's explicit test list, and a clean Python -S
regression with psutil deliberately unavailable. No acceptance
gates removed, no product dependency changed. Re-run exact native
and Foundation CI.

### P0.78b — specialized model integrity before execution

The P0.78a admin split passed both platforms at run 52724693416 (Linux
retry after pinned upstream archive HTTP 503). Specialized model usage is
not a normal chat selection and does not grant a new role. Added read-only
`verify_specialized_model` for the next explicit user-task worker. Before
use it verifies the pinned source files, verified conversion output and
both receipts, the owned Ollama version and advertised digest, the actual
V2 named manifest (legacy only when V2 is absent), exact single GGUF layer
and SHA-256 of all referenced blobs. It refuses arbitrary aliases, modified
files, corrupt manifests, cancellation, missing sources, other model
layers and mismatches. The final manifest and inventory are rechecked.
Verification is bounded and not called from status polling. This is not a
model signature or quality guarantee; it detects inconsistency among local
records and bytes and verifies the original pinned HF inputs. A successful
receipt alone cannot grant use.

Native Windows QA invokes this verifier with both existing public random
fixtures (Qwen3 and Gemma3), before the existing one-token inference check.
No real Bilge weights, product task route, translation prompt qualification
or UI are asserted by this stage. Next: session-bound worker with model
usage serialization, bounded raw completion and official translation
format, explicit personal task surface, negative authorization, cancellation
and actual native inference QA. Normal chat/decision model exclusion remains.

### P0.78c — specialized local task engine

P0.78b run 52732474433 passed 4/4, including actual native verification of
both public Qwen/Gemma fixtures. The new private task service holds the
same snapshot lock across full verification and one bounded local
`/api/generate` request. A model must be from the fixed registry, and
its alias is derived from the verified import receipt, not supplied by
a caller. No normal chat model selection, fallback, remote inference
or stored chat history. Raw completion preserves the text; translation
uses the official Gemma user/system instruction with Turkish or English
target and pinned template turn structure. Input <=2048 UTF-8 bytes,
control tokens refused, output 1–256 requested tokens, greedy generation,
4096 context, no keep-alive, bounded response and deadline, cancellation
and manifest/inventory rechecks. No content logged or persisted.

Native QA uses public random model fixtures only. It compares both
translation directions to the pinned HF tokenizer's rendered template
and checks the actual engine prompt token count against that reference
(including BOS), then checks one generated token. This tests template
format and counts, not equality of all token IDs or translation quality.
The product does not expose this service until native qualification
and session-bound API/UI worker integration have passed.


### P0.78d — paired user task surface (candidate)

A separate user navigation item **Bilge Görevleri** uses only the
existing paired local desktop capability `bilge.tasks`. It is neither
an AdminPanel tab nor normal chat/decision-model selection. Model
preparation remains in Yönetim Merkezi → Model Sağlayıcıları. The user
chooses completion or Turkish/English translation, enters up to 2048
UTF-8 bytes, and explicitly starts the bounded local task. Presence of
an import receipt is only an unverified availability hint; every task
performs full verification, uses the fixed registered model and returns
plain text (not HTML) plus token counts. No cloud or stored conversation.

The paired session lock serializes start with chat, pulls, imports,
converter and engine preparation and model activation. Cancellation
keeps the engine admission busy until the worker actually exits. Logout,
reissue, expiry and application stop revoke the worker and clear the
transient result; a different session cannot read it. A large model that
cannot be verified within the active session or run on this machine
fails closed. The local official models must still be obtained with
their legitimate access and sufficient memory/storage. Native public
fixture inference and real React/controller/worker tests are distinct
from official model quality or physical owner acceptance.
