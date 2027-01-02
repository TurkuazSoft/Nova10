// Dosya Yolu: REPO_ROOT/webui/src/ModelDownloads.tsx
// Amac: Ayarlar model katalogu, kullanici onayi ve gercek Ollama indirme
// Modul - View TypeScript React
// Version: 0.1.0-portable-preview
// Aciklama: Kurulu model kontrolu, tek indirme, ilerleme ve hata durumu
// Bagimli Oldugu Katman: Paired local model acquisition

import { useEffect, useState } from "react";
import { installedIdentity, readInstalledInventory } from "./installedModelInventory";

type Entry = { id: string; title: string; family: string; kind: string;
  note: string; size_gb: number | null; recommended: boolean;
  availability: "download" | "gated"; source_url: string | null;
  license_url: string | null; qualification: string | null };
type Pull = { job_id: string; model: string; status: "running" | "completed" | "failed";
  phase: string; completed_bytes: number; total_bytes: number; error: string | null; operation?: "pull" | "import" };
const JOB_ID = /^[A-Za-z0-9_-]{32}$/;
function objectOf(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown> : null;
}
function asPull(value: unknown): Pull | null {
  const v = objectOf(value);
  if (!v || typeof v.job_id !== "string" || !JOB_ID.test(v.job_id) ||
    typeof v.model !== "string" || typeof v.phase !== "string" ||
    !["running", "completed", "failed"].includes(String(v.status)) ||
    typeof v.completed_bytes !== "number" || typeof v.total_bytes !== "number" ||
    !(v.error === null || typeof v.error === "string")) return null;
  return v as unknown as Pull;
}
const BILGE_SOURCE_URLS = new Set([
  "https://huggingface.co/BILGEM-AI/Bilge-9B-base",
  "https://huggingface.co/BILGEM-AI/Bilge-gemma3-27b-translate",
  "https://huggingface.co/merterbak/Kivilcim-Bilge-9B-Instruct-TR-GGUF",
]);
const BILGE_LICENSE = "https://bilge.gov.tr/license/";
const NEMOTRON_SOURCE = "https://ollama.com/library/nemotron-3-nano:4b";
const NEMOTRON_LICENSE = "https://ollama.com/library/nemotron-3-nano:4b/blobs/355e036064fa";
function trustedModelLinks(v: Record<string, unknown>): boolean {
  if (v.source_url === null) return v.license_url === null;
  if (typeof v.source_url !== "string") return false;
  return (BILGE_SOURCE_URLS.has(v.source_url) && v.license_url === BILGE_LICENSE) ||
    (v.id === "nemotron-3-nano:4b" && v.source_url === NEMOTRON_SOURCE &&
      v.license_url === NEMOTRON_LICENSE);
}
function isEntry(value: unknown): value is Entry {
  const v = objectOf(value);
  return !!v && typeof v.id === "string" && typeof v.title === "string" &&
    typeof v.family === "string" && typeof v.kind === "string" &&
    typeof v.note === "string" && typeof v.recommended === "boolean" &&
    ((v.availability === "download" && typeof v.size_gb === "number" &&
      Number.isFinite(v.size_gb) && v.size_gb > 0) ||
      (v.availability === "gated" && v.size_gb === null && typeof v.source_url === "string")) &&
    trustedModelLinks(v) &&
    (v.qualification === null || typeof v.qualification === "string");
}
function sizeText(bytes: number) { return (bytes / 1073741824).toFixed(2) + " GiB"; }

export function ModelDownloads({ onInstalled, csrf, onOpenEngine, onOpenSelection, allowImport = true }: { onInstalled: () => void; csrf: string; onOpenEngine?: () => void; onOpenSelection?: () => void; allowImport?: boolean }) {
  const [engineReady, setEngineReady] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [sourcePath, setSourcePath] = useState("");
  const [inspection, setInspection] = useState<{id: string; models: {id:string;size_bytes:number}[]}|null>(null);
  const [importModel, setImportModel] = useState("");
  const [importConfirm, setImportConfirm] = useState(false);
  const [catalog, setCatalog] = useState<Entry[]>([]);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<"all" | "download" | "installed" | "bilge">("all");
  const [installedNames, setInstalledNames] = useState<string[]>([]);
  const installed = new Set(installedNames.map(installedIdentity).filter(id => id !== null));
  const isInstalled = (id: string) => { const identity = installedIdentity(id); return identity !== null && installed.has(identity); };
  const [loading, setLoading] = useState(true);
  const [problem, setProblem] = useState("");
  const [confirmId, setConfirmId] = useState("");
  const [job, setJob] = useState<Pull | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const deadline = window.setTimeout(() => controller.abort(), 10000);
    const load = async () => {
      setLoading(true);
      try {
        const [c, m, a] = await Promise.all([
          fetch("/api/models/catalog", { credentials: "same-origin", cache: "no-store", headers: {"X-Nova10-CSRF": csrf}, signal: controller.signal }),
          fetch("/api/models/local/installed", { credentials: "same-origin", cache: "no-store", headers: {"X-Nova10-CSRF": csrf}, signal: controller.signal }),
          fetch("/api/models/pulls/active", { credentials: "same-origin", cache: "no-store", headers: {"X-Nova10-CSRF": csrf}, signal: controller.signal }),
        ]);
        if (!c.ok || !m.ok || !a.ok) throw new Error("NETWORK");
        const catalogData = objectOf(await c.json() as unknown);
        const modelsData = objectOf(await m.json() as unknown);
        const activeData = objectOf(await a.json() as unknown);
        if (!catalogData || catalogData.ok !== true ||
          !Array.isArray(catalogData.models) || catalogData.models.length > 16 ||
          !catalogData.models.every(isEntry) || !activeData || activeData.ok !== true)
          throw new Error("INVALID_DATA");
        const inventory = readInstalledInventory(modelsData);
        if (active) {
          setCatalog(catalogData.models);
          setInstalledNames(inventory.names);
          setEngineReady(inventory.engineReady);
          setJob(asPull(activeData.job));
          setProblem("");
        }
      } catch {
        if (active) {
          setInstalledNames([]); setEngineReady(false);
          setProblem("Model kataloğu alınamadı. Yerel oturum bağlantısını kontrol et.");
        }
      } finally {
        window.clearTimeout(deadline);
        if (active) setLoading(false);
      }
    };
    void load();
    return () => { active = false; controller.abort(); window.clearTimeout(deadline); };
  }, [version, csrf]);

  useEffect(() => {
    if (!job || job.status !== "running") return;
    const currentId = job.job_id;
    const controller = new AbortController();
    let active = true;
    let timer: number | undefined;
    let failures = 0;
    const poll = async () => {
      try {
        const response = await fetch("/api/models/pulls/" + currentId, {
          credentials: "same-origin", cache: "no-store", headers: {"X-Nova10-CSRF": csrf}, signal: controller.signal,
        });
        if (!response.ok) throw new Error("STATUS_UNAVAILABLE");
        const update = asPull(await response.json() as unknown);
        if (!update || update.job_id !== currentId) throw new Error("INVALID_STATUS");
        if (!active) return;
        failures = 0;
        setJob(update);
        if (update.status === "completed") {
          setConfirmId("");
          setVersion((v) => v + 1);
          onInstalled();
          return;
        }
        if (update.status === "failed") {
          setProblem(update.error === "MODEL_PULL_DIGEST_MISMATCH" || update.error === "MODEL_IMPORT_DIGEST_MISMATCH" ? "İndirilen model katalogdaki sürümle eşleşmedi. Doğrulanmış olarak işaretlenmedi." : update.error === "MODEL_PULL_CANCELLED" || update.error === "MODEL_IMPORT_CANCELLED" ? "İndirme durduruldu; mevcut dosyalar silinmedi." : "Model indirilemedi. İnternet bağlantısını ve disk alanını kontrol edin.");
          return;
        }
      } catch {
        if (!active) return;
        failures += 1;
        if (failures >= 5) {
          setProblem("İndirme durumu okunamıyor. İndirme devam ediyor olabilir; listeyi yenileyin.");
          return;
        }
      }
      if (active) timer = window.setTimeout(() => { void poll(); }, 2200);
    };
    void poll();
    return () => { active = false; controller.abort(); window.clearTimeout(timer); };
  }, [job?.job_id, job?.status, csrf]);

  const begin = async (model: Entry) => {
    if (model.availability !== "download" || loading || submitting || !engineReady ||
      job?.status === "running" || isInstalled(model.id)) return;
    if (confirmId !== model.id) {
      setConfirmId(model.id);
      setProblem("");
      return;
    }
    setConfirmId("");
    setProblem("");
    setSubmitting(true);
    try {
      const response = await fetch("/api/models/pulls", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify({ model: model.id, confirm: true }),
      });
      if (response.status === 409) { setVersion((v) => v + 1); return; }
      if (!response.ok) {
        const result = objectOf(await response.json() as unknown);
        setProblem(response.status === 429
          ? "Bir sohbet veya model işlemi sürüyor; tamamlandığında yeniden dene."
          : result?.error === "MODEL_PULL_DISK_SPACE" ? "Bu model için yeterli boş disk alanı yok."
          : result?.error === "PORTABLE_OLLAMA_NOT_READY" ? "Önce Yönetim Merkezi → Motor bölümünde portable Ollama'yı hazırla."
          : "Model indirme başlatılamadı.");
        return;
      }
      const result = objectOf(await response.json() as unknown);
      if (response.status !== 202 || !result || result.ok !== true ||
        typeof result.job_id !== "string" || !JOB_ID.test(result.job_id))
        throw new Error("INVALID_JOB");
      setJob({ job_id: result.job_id, model: model.id, status: "running",
        phase: "İndirme hazırlanıyor", completed_bytes: 0, total_bytes: 0, error: null, operation:"pull" });
    } catch {
      setProblem("İndirme servisine ulaşılamıyor.");
    } finally { setSubmitting(false); }
  };

  const inspectModels = async () => {
    if (submitting || !engineReady || job?.status === "running" || !sourcePath.trim()) return;
    setSubmitting(true); setInspection(null); setImportModel(""); setImportConfirm(false); setProblem("");
    try {
      const response=await fetch("/api/models/import/inspect", {
        method:"POST",credentials:"same-origin",cache:"no-store",
        headers:{"Content-Type":"application/json","X-Nova10-CSRF":csrf},
        body:JSON.stringify({path:sourcePath.trim(),confirm:true}),
      });
      if (!response.ok) throw new Error("Seçtiğin yerel models klasörü okunamadı veya geçerli bir Ollama deposu değil.");
      const raw=objectOf(await response.json() as unknown);
      if (!raw || raw.ok!==true || typeof raw.inspection_id!=="string" || !JOB_ID.test(raw.inspection_id) ||
          !Array.isArray(raw.models) || raw.models.length>256 ||
          !raw.models.every(m => typeof m==="object" && m!==null && typeof m.id==="string" &&
            typeof m.size_bytes==="number" && m.size_bytes>0)) throw new Error("Kaynak model listesi geçersiz.");
      setInspection({id:raw.inspection_id,models:raw.models});
      if (!raw.models.length) setProblem("Bu klasörde doğrulanabilir yerel model bulunamadı.");
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Mevcut model klasörü okunamadı.");
    } finally { setSubmitting(false); }
  };

  const beginImport = async () => {
    if (submitting || !engineReady || job?.status==="running" || !inspection ||
        !inspection.models.some(m=>m.id===importModel)) return;
    if (!importConfirm) { setImportConfirm(true); return; }
    setSubmitting(true);setProblem("");setImportConfirm(false);
    try {
      const response=await fetch("/api/models/import", {
        method:"POST",credentials:"same-origin",cache:"no-store",
        headers:{"Content-Type":"application/json","X-Nova10-CSRF":csrf},
        body:JSON.stringify({inspection_id:inspection.id,model:importModel,confirm:true}),
      });
      if (!response.ok) {
        if (response.status===409) throw new Error("Bu model zaten kurulu veya başka bir model işlemi sürüyor.");
        throw new Error("Model kopyalanamadı. Kaynak klasörü tekrar kontrol et.");
      }
      const result=asPull(await response.json() as unknown);
      if (!result || response.status!==202) throw new Error("İçe aktarma işi doğrulanamadı.");
      setJob(result);setInspection(null);setImportModel("");
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Model içe aktarımı başlatılamadı.");
    } finally { setSubmitting(false); }
  };

  const cancel = async () => {
    if (!job || job.status !== "running") return;
    try {
      const response = await fetch("/api/models/pulls/" + job.job_id + "/cancel", {
        method:"POST",credentials:"same-origin",cache:"no-store",
        headers:{"Content-Type":"application/json","X-Nova10-CSRF":csrf},
        body:JSON.stringify({confirm:true}),
      });
      if (!response.ok) throw new Error("CANCEL_UNAVAILABLE");
      const update=asPull(await response.json() as unknown);
      if (!update) throw new Error("INVALID_STATUS");
      setJob(update);
    } catch { setProblem("Durdurma isteği doğrulanamadı."); }
  };

  const folded = (value: string) => value.toLocaleLowerCase("tr-TR");
  const visible = catalog.filter(model => {
    const done = isInstalled(model.id);
    const matchFilter = filter === "all" || (filter === "download" && model.availability === "download" && !done) ||
      (filter === "bilge" && model.license_url === BILGE_LICENSE);
    return matchFilter && folded([model.title, model.id, model.family, model.kind].join(" ")).includes(folded(query.trim()));
  });
  const visibleInstalled = installedNames.filter(name => name.toLowerCase().includes(query.trim().toLowerCase()));
  const filterChoices = [{id:"all",label:"Tümü"}, {id:"download",label:"İndirilebilir"}, {id:"installed",label:"Kurulu"}, {id:"bilge",label:"Bilge"}] as const;
  return (
    <section className="downloads-page" aria-label="Model indirme ayarları">
      <div className="model-center-head">
        <div>
          <h2>Model Kataloğu</h2>
          <p>Yerel modelleri keşfet, indir veya mevcut bilgisayarındaki modelleri kullan.</p>
        </div>
        <button type="button" className="model-refresh" disabled={loading}
          onClick={() => { setConfirmId(""); setVersion((v) => v + 1); }}>Yenile</button>
      </div>
      <div className="catalog-summary" aria-label="Model özeti">
        <span><strong>{catalog.length}</strong> Katalog</span>
        <span><strong>{engineReady && !loading ? installedNames.length : "—"}</strong> Kurulu</span>
        <span><strong>{catalog.filter(m=>m.availability==="gated").length}</strong> Takipte</span>
      </div>
      <p className="downloads-disclaimer">Yalnızca onayladığın model indirilir. Dosyalar taşınabilir Ollama klasöründe kalır.
        Boyutlar disk alanını gösterir; GPU bellek ihtiyacı farklı olabilir.</p>
      {!engineReady && !loading && <div className="model-feedback" role="status">Önce Yönetim Merkezi → Motor bölümünde portable motoru hazırla; sonra kataloğu yenile. {onOpenEngine && <button type="button" className="model-refresh" onClick={onOpenEngine}>Motor ayarlarını aç</button>}</div>}
      {job?.status === "completed" && <p className="model-feedback" role="status">{job.model} doğrulandı. Kullanıcı Ayarları → Genel bölümünden listeleyip etkinleştirebilirsin. {onOpenSelection && <button type="button" className="model-refresh" onClick={onOpenSelection}>Modeli etkinleştirmeye git</button>}</p>}
      {problem && <p className="model-feedback model-feedback-warning" role="alert">{problem}</p>}
      {job?.status === "running" && <div className="download-progress" role="status">
        <strong>{job.operation === "import" ? "İçe aktarılıyor:" : "İndiriliyor:"} {job.model}</strong>
        <p>{job.phase}</p>
        {job.total_bytes > 0 ? <>
          <progress max={job.total_bytes} value={Math.min(job.completed_bytes, job.total_bytes)} />
          <small>{sizeText(job.completed_bytes)} / {sizeText(job.total_bytes)}
            {" — %" + Math.round(100 * job.completed_bytes / job.total_bytes)}</small>
        </> : <small>Model deposuna bağlanılıyor…</small>}
        <small>Bu sayfadan ayrılsan bile Nova10 açıkken işlem devam eder.</small>
        <button type="button" onClick={() => { void cancel(); }}>İşlemi durdur</button>
      </div>}
      {allowImport && <details className="catalog-import">
        <summary>Mevcut modelleri içe aktar <small>Yeniden indirmeden kullan</small></summary>
        <div className="nova-settings-field">
        <label htmlFor="nova-model-import-source">Eski Ollama models klasörü</label>
        <span>Manifests veya manifests-v2 ile blobs klasörlerini içeren yerel models klasörünü seç. Kaynaklar silinmez; seçtiğin model doğrulanıp portable depoya kopyalanır.</span>
        <input id="nova-model-import-source" value={sourcePath} placeholder="D:\Ollama\models" maxLength={1024}
          disabled={submitting || job?.status==="running"} onChange={event=>{setSourcePath(event.target.value);setInspection(null);setImportModel("");setImportConfirm(false);}}/>
        <button type="button" className="model-refresh" disabled={submitting || !engineReady || job?.status==="running" || !sourcePath.trim()}
          onClick={()=>{void inspectModels();}}>Klasörü kontrol et</button>
        {inspection && inspection.models.length>0 && <>
          <label htmlFor="nova-model-import-choice">Kopyalanacak model</label>
          <select id="nova-model-import-choice" value={importModel} disabled={submitting || job?.status==="running"}
            onChange={e=>{setImportModel(e.target.value);setImportConfirm(false);}}>
            <option value="">Model seç</option>
            {inspection.models.map(m=><option key={m.id} value={m.id}>{m.id} ({sizeText(m.size_bytes)})</option>)}
          </select>
          <button type="button" className="model-refresh" disabled={submitting || !importModel || job?.status==="running"}
            onClick={()=>{void beginImport();}}>{importConfirm ? "Kopyalamayı onayla" : "Modeli kopyala"}</button>
          {importConfirm && <span>Mevcut kaynak korunacak. Eksik olan dosyalar portable models klasörüne kopyalanacak.</span>}
        </>}
        </div>
      </details>}
      <div className="catalog-toolbar">
        <label className="catalog-search"><span aria-hidden="true">⌕</span><input type="search" aria-label="Model ara" placeholder="Model veya aile ara…" value={query}
          onChange={event=>{setQuery(event.target.value);setConfirmId("");}}/></label>
        <div className="catalog-filter" role="group" aria-label="Model filtresi">
          {filterChoices.map(f=><button key={f.id} type="button" aria-pressed={filter===f.id} onClick={()=>{setFilter(f.id);setConfirmId("");}}>{f.label}</button>)}
        </div>
        <span className="catalog-results" role="status">{filter === "installed" ? (engineReady && !loading ? visibleInstalled.length : "—") : visible.length} model</span>
      </div>
      {loading ? <p className="model-feedback" role="status">Katalog yükleniyor…</p>
        : filter === "installed" ? (
          !engineReady ? <p className="model-feedback" role="status">Kurulu model sayısı bilinmiyor; motor hazır değil.</p>
          : installedNames.length === 0 ? <p className="model-feedback">Motor hazır, kurulu model yok.</p>
          : visibleInstalled.length === 0 ? <p className="model-feedback">Aramana uygun kurulu model yok.</p>
          : <div className="download-catalog" aria-label="Gerçek kurulu modeller">{visibleInstalled.map(name =>
            <article className="download-entry" key={name}><div className="download-entry-main">
              <h3><code>{name}</code></h3><p>Yerel Ollama deposunda bulundu.</p>
            </div><span className="download-installed">Kurulu ✓</span></article>)}
            <p className="model-feedback">Bir modeli etkinleştirmek için Kullanıcı Ayarları → Genel bölümünde seç. {onOpenSelection && <button type="button" className="model-refresh" onClick={onOpenSelection}>Kullanıcı Ayarlarına git</button>}</p>
          </div>
        )
        : visible.length === 0 ? <p className="model-feedback">Bu filtreye uygun model bulunamadı.</p>
        : <div className="download-catalog">{visible.map((model) => {
          const done = model.availability === "download" && isInstalled(model.id);
          const busy = submitting || job?.status === "running";
          return <article className="download-entry" key={model.id}>
            <div className="download-entry-main">
            <div className="download-entry-heading">
              <div><span className="model-overline">{model.family} · {model.kind}</span>
                <h3>{model.title}</h3><code>{model.id}</code></div>
              {model.recommended && <span className="model-local-tag">ÖNERİLEN</span>}
            </div>
            <p>{model.note}</p>
            {model.qualification && <p className="model-feedback">{model.qualification}</p>}
            {model.source_url && <p><a href={model.source_url} target="_blank" rel="noopener noreferrer">Model kaynağı</a>
              {model.license_url && <> · <a href={model.license_url} target="_blank" rel="noopener noreferrer">{model.license_url === BILGE_LICENSE ? "Built with Bilge · Lisans" : "NVIDIA · Lisans"}</a></>}</p>}
            </div>
            <div className="download-bottom">
              <span>{model.size_gb === null ? "Kaynaktan erişim" : `Yaklaşık ${model.size_gb.toLocaleString("tr-TR")} GB`}</span>
              {model.availability === "gated" ? <span className="model-local-tag">RESMÎ KAYNAK · TAKİPTE</span>
                : done ? <span className="download-installed">Kurulu ✓</span> :
                <button type="button" className="model-refresh" disabled={busy || !engineReady}
                  onClick={() => { void begin(model); }}>
                  {busy ? "İndirme sürüyor" : confirmId === model.id ? "İndirmeyi onayla" : "İndir"}
                </button>}
            </div>
            {confirmId === model.id && !done && !busy && <div className="download-confirm">
              <span>İnternetten indirilecek ve disk alanı kullanacak.</span>
              <button type="button" onClick={() => {setConfirmId("");}}>Vazgeç</button>
            </div>}
          </article>;
        })}</div>}
      <p className="model-restriction">Yalnızca indirmeye açık, kimliği doğrulanmış katalog kayıtları indirilebilir. Resmî takip kayıtları kaynak sayfasına yönlendirir; Nova10 ayrı bir lisans onayı istemez.
        OWNER, Work ve Goal izinleri bu sayfadan açılmaz.</p>
    </section>
  );
}
