// Dosya Yolu: REPO_ROOT/webui/src/ModelDownloads.tsx
// Amac: Ayarlar model katalogu, kullanici onayi ve gercek Ollama indirme
// Modul - View TypeScript React
// Version: 0.1.0-docker-only-preview
// Aciklama: Kurulu model kontrolu, tek indirme, ilerleme ve hata durumu
// Bagimli Oldugu Katman: Docker model-gateway

import { useEffect, useState } from "react";

type Entry = { id: string; title: string; family: string; kind: string;
  note: string; size_gb: number; recommended: boolean };
type Pull = { job_id: string; model: string; status: "running" | "completed" | "failed";
  phase: string; completed_bytes: number; total_bytes: number; error: string | null };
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
function isEntry(value: unknown): value is Entry {
  const v = objectOf(value);
  return !!v && typeof v.id === "string" && typeof v.title === "string" &&
    typeof v.family === "string" && typeof v.kind === "string" &&
    typeof v.note === "string" && typeof v.size_gb === "number" &&
    v.size_gb > 0 && typeof v.recommended === "boolean";
}
function sizeText(bytes: number) { return (bytes / 1073741824).toFixed(2) + " GiB"; }

export function ModelDownloads({ onInstalled, csrf }: { onInstalled: () => void; csrf: string }) {
  const [catalog, setCatalog] = useState<Entry[]>([]);
  const [installed, setInstalled] = useState<Set<string>>(new Set());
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
          fetch("/api/models/catalog", { credentials: "omit", cache: "no-store", signal: controller.signal }),
          fetch("/api/models", { credentials: "omit", cache: "no-store", signal: controller.signal }),
          fetch("/api/models/pulls/active", { credentials: "same-origin", cache: "no-store", signal: controller.signal }),
        ]);
        if (!c.ok || !m.ok || !a.ok) throw new Error("NETWORK");
        const catalogData = objectOf(await c.json() as unknown);
        const modelsData = objectOf(await m.json() as unknown);
        const activeData = objectOf(await a.json() as unknown);
        if (!catalogData || catalogData.ok !== true ||
          !Array.isArray(catalogData.models) || catalogData.models.length > 16 ||
          !catalogData.models.every(isEntry) || !modelsData || modelsData.ok !== true ||
          !Array.isArray(modelsData.models) || !activeData || activeData.ok !== true)
          throw new Error("INVALID_DATA");
        const names = new Set<string>();
        for (const item of modelsData.models) {
          const entry = objectOf(item);
          if (!entry || typeof entry.name !== "string") throw new Error("INVALID_MODEL");
          names.add(entry.name);
        }
        if (active) {
          setCatalog(catalogData.models);
          setInstalled(names);
          setJob((prev) => prev?.status === "completed" ? prev : asPull(activeData.job));
          setProblem("");
        }
      } catch {
        if (active) setProblem("Model listesi alınamadı. Docker ve Ollama bağlantısını kontrol edin.");
      } finally {
        window.clearTimeout(deadline);
        if (active) setLoading(false);
      }
    };
    void load();
    return () => { active = false; controller.abort(); window.clearTimeout(deadline); };
  }, [version]);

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
          credentials: "same-origin", cache: "no-store", signal: controller.signal,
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
          setProblem("Model indirilemedi. İnternet bağlantısını ve disk alanını kontrol edin.");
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
  }, [job?.job_id, job?.status]);

  const begin = async (model: Entry) => {
    if (loading || job?.status === "running" || installed.has(model.id)) return;
    if (confirmId !== model.id) {
      setConfirmId(model.id);
      setProblem("");
      return;
    }
    setConfirmId("");
    setProblem("");
    try {
      const response = await fetch("/api/models/pulls", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify({ model: model.id }),
      });
      if (response.status === 409) { setVersion((v) => v + 1); return; }
      if (!response.ok) {
        setProblem(response.status === 429
          ? "Başka bir model indiriliyor; tamamlandığında yeniden deneyin."
          : "Model indirme başlatılamadı.");
        return;
      }
      const result = objectOf(await response.json() as unknown);
      if (response.status !== 202 || !result || result.ok !== true ||
        typeof result.job_id !== "string" || !JOB_ID.test(result.job_id))
        throw new Error("INVALID_JOB");
      setJob({ job_id: result.job_id, model: model.id, status: "running",
        phase: "İndirme hazırlanıyor", completed_bytes: 0, total_bytes: 0, error: null });
    } catch {
      setProblem("İndirme servisine ulaşılamıyor.");
    }
  };

  return (
    <section className="downloads-page" aria-label="Model indirme ayarları">
      <div className="model-center-head">
        <div>
          <p className="model-overline">AYARLAR · OLLAMA</p>
          <h2>Model Kataloğu</h2>
          <p>Önerilen modelleri incele, yalnızca istediğini indir.</p>
        </div>
        <button type="button" className="model-refresh" disabled={loading}
          onClick={() => { setConfirmId(""); setVersion((v) => v + 1); }}>Yenile</button>
      </div>
      <p className="downloads-disclaimer">Dosyalar Docker'daki mevcut Ollama model klasörüne kaydedilir.
        Yaklaşık boyutlar disk alanı içindir; GPU belleği ihtiyacı farklı olabilir.
        İndirme yalnızca açık onayınla başlar. Model silme ve otomatik indirme kapalıdır.</p>
      {problem && <p className="model-feedback model-feedback-warning" role="alert">{problem}</p>}
      {job?.status === "running" && <div className="download-progress" role="status">
        <strong>İndiriliyor: {job.model}</strong>
        <p>{job.phase}</p>
        {job.total_bytes > 0 ? <>
          <progress max={job.total_bytes} value={Math.min(job.completed_bytes, job.total_bytes)} />
          <small>{sizeText(job.completed_bytes)} / {sizeText(job.total_bytes)}
            {" — %" + Math.round(100 * job.completed_bytes / job.total_bytes)}</small>
        </> : <small>Model deposuna bağlanılıyor…</small>}
        <small>Bu sayfadan ayrılsan bile Docker'daki indirme devam eder.</small>
      </div>}
      {loading ? <p className="model-feedback" role="status">Katalog yükleniyor…</p>
        : catalog.length === 0 ? <p className="model-feedback">Önerilen model bulunamadı.</p>
        : <div className="download-catalog">{catalog.map((model) => {
          const done = installed.has(model.id);
          const busy = job?.status === "running";
          return <article className="download-entry" key={model.id}>
            <div className="download-entry-heading">
              <div><span className="model-overline">{model.family} · {model.kind}</span>
                <h3>{model.title}</h3><code>{model.id}</code></div>
              {model.recommended && <span className="model-local-tag">ÖNERİLEN</span>}
            </div>
            <p>{model.note}</p>
            <div className="download-bottom">
              <span>Yaklaşık {model.size_gb.toLocaleString("tr-TR")} GB</span>
              {done ? <span className="download-installed">Kurulu ✓</span> :
                <button type="button" className="model-refresh" disabled={busy}
                  onClick={() => { void begin(model); }}>
                  {busy ? "İndirme sürüyor" : confirmId === model.id ? "İndirmeyi onayla" : "İndir"}
                </button>}
            </div>
            {confirmId === model.id && !done && !busy && <div className="download-confirm">
              <span>İnternetten indirilecek ve disk alanı kullanacak.</span>
              <button type="button" onClick={() => setConfirmId("")}>Vazgeç</button>
            </div>}
          </article>;
        })}</div>}
      <p className="model-restriction">Yalnızca katalogda listelenen resmi modeller indirilebilir.
        OWNER, Work ve Goal izinleri bu sayfadan açılmaz.</p>
    </section>
  );
}
