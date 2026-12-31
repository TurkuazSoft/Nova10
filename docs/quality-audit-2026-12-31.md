<!--
Dosya Yolu: REPO_ROOT/docs/quality-audit-2026-12-31.md
Amac: Nova10 tekrar uretilebilir kalite bulgulari ve oncelik sirasi
Modul - Markdown | Version: 0.1.0
Bagimli Oldugu Katman: Test | Workspace | Knowledge | Runtime
-->
# Nova10 — 31 Aralık hata taraması ve düzeltme sırası

Kaynak: [0e431f2](https://github.com/TurkuazSoft/Nova10/commit/0e431f2c3858abff305d5eb2ce5cc84b588f0344),
tree `de4e165d5487b0be0632479f7b02f16968c723c3`. BURAK DEV STANDARD:
AGENTS.md exact pinleri ve test envanteri korunur. Sıra kullanıcı
talebi doğrultusunda güncellenir: bir bulgu için tekrar üretim, odaklı
regresyon, gerçek kullanıcı giriş noktası ve platform kabulü ayrıdır.

[CI 52853924406](https://github.com/TurkuazSoft/Nova10/actions/runs/52853924406):
5/5 başarılı, [Windows test paketi](https://github.com/TurkuazSoft/Nova10/actions/runs/52853924406/artifacts/18282674076)
ve [sabit OCR aday kanıtı](https://github.com/TurkuazSoft/Nova10/actions/runs/52853924406/artifacts/18283906691)
SHA-256, ZIP CRC, kaynak commit/tree ve receipt doğrulandı.
Tesseract 5.5.6 Windows sabit Türkçe/İngilizce PNG ve raster PDF testi
başarılı; gerçek ürün OCR izolasyonu/menüsü NOT_RUN. Burak'ın kendi
Windows makinesindeki kabul, canlı web sağlayıcısı ve PostgreSQL ürün
geçişi bu kanıtla tamamlanmış sayılmaz.

## Sıra

| ID | Öncelik | Kanıt ve durum | Kabul |
| --- | --- | --- | --- |
| A1 | Yüksek | Gerçek loopback HTTP, sentetik yavaş web sağlayıcısı. Önceki sürümde arama oturum kilidini tutuyor; eşzamanlı çıkış 350ms tamamlanamıyor, sağlayıcı serbest kalınca arama ve çıkış 200. `controllers/web_workspace_controller.py:323,500–512`, `services/web_workspace_session.py:139–151`, `services/web_workspace_research.py:85–97`. | Kısa admission/disclosure; revoke/logout/reissue ağ beklemez, geç yanıt reddedilir; DNS+TLS dahil süre sınırı, tek işçi karantinası, kontrollü yeniden deneme. Canlı API ayrı. |
| A2 | Yüksek | Gerçek LocalOllamaProvider, stubbed transport/installed model: 16384 UTF-8 bayt kabul ediliyor, zorunlu PDF kaynak etiketi eklenince KNOWLEDGE_CONTEXT_INVALID. `services/web_workspace_ollama.py:245`, `services/knowledge_chat_context.py:61–69`, `services/web_workspace_chat.py:235,262`. | Tutarlı cevap bütçesi ve yapısal kaynak verisi; kaynak bilgisi kaybolmayacak, geri açma, UTF-8 sınır ve native model testleri. |
| A3 | Orta | Stub yanıt `done_reason=length` normal Ask için tamamlanma bilgisi olmadan gösteriliyor. `services/web_workspace_ollama.py:239–252`. | Kısa/yarım yanıt bilgisi, devam/yeniden deneme; Reason/Work kapıları korunacak. |
| A4 | Yüksek | Kaynakta tek paired operator: bütün-db yedekleme `repositories/sqlite_workspace.py:128–190`, tek ayar kaydı ve running index; `services/workspace_backup.py:253–283` bütün JSON/base64 oluşturuyor. Tasarım/ölçek açığı, kanıtlanmış çok kullanıcılı ihlal veya OOM değil. | PostgreSQL system/data roller, owner bazlı FK/RLS, per-user export/import, stream limit, eski format uyumu, iki sahibi kapsayan gerçek PostgreSQL izolasyon/restore. |
| A5 | Orta | `services/workspace_backup.py:32–33`, `repositories/sqlite_workspace.py:696–697`: chat_jobs kaynak sütunları dosya/not/answer_source; knowledge citation sadece metin. Tasarım açığı. | A2 ile uyumlu typed source receipt, owner kapsamı, export/reopen ve eski tarihçeyi değiştirmeme. |
| A6 | Düşük | [Dependency job](https://github.com/TurkuazSoft/Nova10/actions/runs/52853924406/job/163618218307) audit aracı kurulumunda yanked pin-project-lite 0.2.17 ve serde ailesi 1.0.229; eski checkout Node20 uyarısı. Uygulama Cargo.lock 24 bağımlılık audit başarılı. | Araç zinciri pinlerini resmi sürümlerle değerlendir; ürün CVE olarak raporlama, kilitli gerçek build ve audit korunacak. |

A1 ilk düzeltme: araştırma kuyruğu tek süreç içi ephemeral worker,
kimlik ve anahtar nesli, request iptali ve tek worker sınırı.
İnternet çağrısı auth lock dışında. Kapatma işlemi socket shutdown
ve bekleyen HTTP yanıtını uyandırır; kesilemeyen OS DNS çağrısı
bitmeden yeni işçi üretilmez. Geç DNS/TLS connect sonrası key/query
gönderilmez. Süre aşımı ve revoked sonuçları ayrıdır. Kullanıcı
arayüzünden arama sürerken araştırma kapatılabilir, geç yanıt
ekrana dönmez. Varsayılan kapalı, mevcut fixed HTTPS sağlayıcı ve
açık kullanıcı sorgusu, kaynak URL fetch'i yok, anahtar saklama yok.
Bu çalışma yeni sağlayıcı, headless sayfa okuma, ürün OCR veya gerçek
PostgreSQL migration değildir. Gerçek sağlayıcı anahtarı olmadan
canlı arama NOT_RUN.

### A1 yerel doğrulama

- 63 Python/loopback HTTP testi (research, workspace, backup, knowledge
  HTTP) ve 8 test envanteri kontrolü başarılı.
- WebUI TypeScript/derleme, 53 UI birim testi ve statik kontrat başarılı.
- Gerçek izole Chrome for Testing 151.0.7922.34 + React/HTTP,
  `tools/verify_research_browser_smoke.py`: normal kullanıcı sorgusu,
  kaynak taslağı, yavaş sentetik sağlayıcı çalışırken kapatma, geç sonuç
  gösterilmemesi, taslak korunması ve yeniden deneme başarılı.
  Gerçek sağlayıcı anahtarı kullanılmadı. Tarayıcı test aracı ürün
  paketine eklenmez.
- Eski geniş portable browser smoke ilk denemede artık ürünün izin
  vermediği kişisel model listeleme → otomatik motor hazırlığı
  beklentisinde kaldı. Yeni yönetim ayrımı bilerek yapıldığı için bu
  ürün hatası değil, eski test beklentisidir (A7). Test, kişisel listeleme
  sonrası motorun kurulmadığını ve Yönetim Merkezi üzerinden açık hazırlık
  gerektiğini doğrulayacak şekilde güncellendi. Ardından tüm geniş
  portable browser smoke tekrar çalıştırıldı ve başarılı oldu; gerçek
  kullanıcı Windows kabulü ve canlı sağlayıcı ayrı.

## A2 / A5: Kaynaklı cevap ve kalıcı kaynak kimliği

Aday: workspace schema 13. Schema 1–12 yerel geçişi ve 5–12 mantıksal
yedek formatları korunur. Eski mesaj metinleri (eski düz metin kaynak
etiketleri dahil) değiştirilmez; yeni alan varsayılan boş olur.
Yeni cevapta model metni en fazla mevcut 16384 UTF-8 bayt sınırında,
kaynak kimliği ayrı `messages.knowledge_citation_json` alanında,
aynı tamamlanma transaction'ında saklanır. Exact collection, OEM
query, kaynak/sayfa/metin SHA-256, sayfa/offset/revizyon içerir.
Seçilen kaynağın bağlamı ve oturum yetkisi model çağrısından önce
ve kayıt anında tekrar doğrulanır. Alıntı metni, izin ve oturum epoch'u
yedeğe girmez; eski kaynak seçimi otomatik olarak yeni sohbete açılmaz.

API, sohbet geçmişi ve JSON export ham cevabı değiştirmeden
`knowledge_citation` alanıyla deterministik kaynak görünümü sunar.
WebUI kaynak kimliğini ayrı açılır detayda gösterir ve kopyalamada
ekler. Modelin sonraki bağlamı kaynak etiketini tekrar beslemez;
sınırlar genişletilmedi. Dallandırmada taşınan kaynak kimliği aynı
kayıtla beraber kopyalanır. Yedek validation canonical JSON, assistant
rolü, gerçek tamamlanmış Ollama işi veya korunmuş dal prefix'i,
kaynak ve raw answer sınırı ve mevcut source/branch eşleşmesini
denetler. İçe aktarılan metadata yalnızca tarihsel kayıt verisidir;
kanıt imzası veya canlı koleksiyon erişim yetkisi değildir. Geçmişteki
düz metin kaynak etiketleri yapay olarak güvenilir receipt'e çevrilmez.

Kabul: sentetik gerçek loopback Ollama 8192 adet 'ş' = 16384 UTF-8
bayt yanıtı eksiksiz, ayrı kaynak kimliğiyle kaydeder; sonraki mesaj
yalnız raw içeriği model bağlamına alır. Kaynak düzeltme ve revoke
yarışları, backup/restore, fork, schema12 upgrade, legacy5–12 import,
malformed/forged role and lineage metadata, actual browser display.
Native Windows model gate, yeni typed source receipt'in exact
collection/query/hash/page/revision ve history eşitliğini denetler;
geçiş/rollback için mevcut eski gerçek schema4 paket kapısı korunur,
yeni hedef schema13. Kullanıcının gerçek dosyası ve Windows PC ayrı.

Yerel aday doğrulaması: tüm keşfedilen 1000 Python testi çalıştırıldı
(999 başarılı, 1 mevcut skip); 55 UI birim testi, TypeScript/Vite,
statik kontrat ve gerçek izole Chromium PDF bilgi tabanı smoke
başarılı. Gerçek loopback 16 KiB UTF-8 sınır testi başarılı.
Önceki CI 52858717208'de A1 dahil 5/5 başarılı; eski aday OCR ve
Windows QA artefact hash/CRC doğrulandı. Bu schema13 adayının yeni
Windows gerçek model, migration ve portable CI kapıları ayrı.

### A3 — açık model kesilme bilgisi (03:30 aday)

Ollama /api/chat `done_reason=length` yalnız Ask/Auto için ayrı,
typed `completion_status="length"` olarak saklanır (schema14,
schema13 ve önceki yedek/DB içerikleri kayıpsız, eski yanıta
cutoff bilgisi uydurulmaz). Raw UTF-8 cevap ve typed PDF citation
ayrı kalır. Aynı transaction/job receipt; API poll/history/export,
fork/backup ve subsequent model raw history. Unknown/absent provider
reason hiçbir ek durum uydurmaz. Reason/Work length halen başarısız;
başka provider/fixture/user rolü metadata ekleyemez. UI açık uyarı,
yarım kod gösterimine otomatik kaydetme aksiyonu yok; son yanıttan
devam etme isteği yalnız composer taslağı, mevcut taslak korunur,
kullanıcı göndermeden inference yapılmaz. Gerçek browser ve
bound raw-text/source receipt testleri; native Windows actual
smollm2 cutoff gate ve schema4->14 migration ayrı.

#### 04:00 Windows native cutoff follow-up

CI 52871824043: Linux/Windows verification, dependency review and
actual fixed-image OCR succeeded. Windows portable acceptance failed at
`QA_DESKTOP_COMPLETION_LENGTH_NOT_OBSERVED`: the small model did not
provide the required explicit length receipt in the single numeric
sequence probe. The complete Windows package was not accepted. This
is not proof of a product regression or of a natural stop, since the
earlier probe did not log a bounded engine reason/eval count.

Rather than weakening the gate or fabricating the provider's reason,
use three fixed distinct long-form synthetic prompts through the
authenticated real application, each at the same 128-token bound.
Normal outputs must still match poll/history/export; only a real
explicit cutoff can PASS. Non-cutoff attempts record byte count and
a separate synthetic-only diagnostic on the QA-owned loopback engine
(reason allowlist, eval count, byte count, done; no raw text or user
data). No PASS on a diagnostic alone, no retry of timed-out POST,
no product limit/permission change. If every prompt fails to produce
an explicit cutoff, native acceptance remains FAIL. Mock tests cover
early natural completion, later explicit length, all non-cutoffs
and malformed export; real Windows run separately required.
