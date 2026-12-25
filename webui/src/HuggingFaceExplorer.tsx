// Dosya Yolu: REPO_ROOT/webui/src/HuggingFaceExplorer.tsx
// Amac: Public Hugging Face model discovery, categorized search and honest 8 GiB GPU fit
// Modul - View TypeScript React
// Version: 0.1.0-preview
// Aciklama: No HF account/token, no direct browser cross-origin calls or auto installs
// Bagimli Oldugu Katman: model-discovery fixed metadata-only GET endpoints

import { useEffect, useState } from "react";

type Model = {
  id: string; url: string; downloads: number | null; likes: number | null;
  task: string | null; gguf: boolean; gated: boolean; last_modified: string | null;
};
type Variant = {
  file: string; bytes: number; gib: number;
  fit: "comfortable" | "possible" | "tight" | "unlikely";
  reason: string;
};
type Detail = { model: Model; variants: Variant[]; fit_known: boolean; notice: string };
type SearchReply = { ok: true; models: Model[]; page: number; has_more: boolean };
type Candidate = { id: string; url: string; file: string; gib: number;
  fit: "comfortable" | "possible"; reason: string };
type Status = "loading" | "ready" | "failed";

const TASKS = [
  { id: "all", label: "Tüm görevler" },
  { id: "text-generation", label: "Sohbet / metin" },
  { id: "image-text-to-text", label: "Görsel anlama" },
  { id: "feature-extraction", label: "Embedding" },
  { id: "text-to-image", label: "Görsel üretimi" },
  { id: "automatic-speech-recognition", label: "Konuşma tanıma" },
] as const;

const FIT: Record<Variant["fit"], string> = {
  comfortable: "8 GB için umut verici",
  possible: "Sınırlı koşullarda denenebilir",
  tight: "VRAM sınırında",
  unlikely: "Tam GPU kullanımı olası değil",
};

const SORTS = [
  { id: "downloads", title: "En çok indirilen" },
  { id: "likes", title: "En çok beğenilen" },
  { id: "lastModified", title: "En son güncellenen" },
];

function isObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}
function validModel(v: unknown): v is Model {
  return isObject(v) && typeof v.id === "string" && typeof v.url === "string" &&
    typeof v.gguf === "boolean" && typeof v.gated === "boolean";
}
function validVariant(v: unknown): v is Variant {
  return isObject(v) && typeof v.file === "string" &&
    typeof v.bytes === "number" && Number.isFinite(v.bytes) &&
    typeof v.gib === "number" &&
    ["comfortable", "possible", "tight", "unlikely"].includes(String(v.fit)) &&
    typeof v.reason === "string";
}

export function HuggingFaceExplorer() {
  const [input, setInput] = useState("");
  const [query, setQuery] = useState("");
  const [format, setFormat] = useState<"gguf" | "all">("gguf");
  const [task, setTask] = useState("all");
  const [sort, setSort] = useState("downloads");
  const [page, setPage] = useState(0);
  const [models, setModels] = useState<Model[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [status, setStatus] = useState<Status>("loading");
  const [detailId, setDetailId] = useState("");
  const [detail, setDetail] = useState<Detail | null>(null);
  const [detailStatus, setDetailStatus] = useState<Status>("ready");
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [candidateStatus, setCandidateStatus] = useState<Status>("loading");

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort(), 32000);
    const load = async () => {
      try {
        const response = await fetch("/api/discovery/recommend", {
          method: "GET", credentials: "omit", cache: "no-store",
          headers: { Accept: "application/json" }, signal: controller.signal,
        });
        if (!response.ok) throw new Error("RECOMMENDATIONS_UNAVAILABLE");
        const raw: unknown = await response.json();
        if (!isObject(raw) || raw.ok !== true || !Array.isArray(raw.items) ||
            raw.items.length > 6 ||
            !raw.items.every((item: unknown) => isObject(item) &&
              typeof item.id === "string" && typeof item.url === "string" &&
              typeof item.file === "string" && typeof item.gib === "number" &&
              ["comfortable", "possible"].includes(String(item.fit)) &&
              typeof item.reason === "string")) {
          throw new Error("INVALID_RECOMMENDATIONS");
        }
        if (active) {
          setCandidates(raw.items);
          setCandidateStatus("ready");
        }
      } catch {
        if (active) setCandidateStatus("failed");
      } finally {
        window.clearTimeout(timeout);
      }
    };
    void load();
    return () => { active = false; controller.abort(); window.clearTimeout(timeout); };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort(), 14000);
    const params = new URLSearchParams({
      q: query, format, task, sort, page: String(page),
    });
    const load = async () => {
      setStatus("loading");
      try {
        const response = await fetch("/api/discovery/models?" + params.toString(), {
          method: "GET", credentials: "omit", cache: "no-store",
          headers: { Accept: "application/json" }, signal: controller.signal,
        });
        if (!response.ok) throw new Error("HF_API_UNAVAILABLE");
        const raw: unknown = await response.json();
        if (!isObject(raw) || raw.ok !== true || !Array.isArray(raw.models) ||
            raw.models.length > 18 || !raw.models.every(validModel) ||
            typeof raw.has_more !== "boolean") throw new Error("HF_INVALID_DATA");
        if (active) {
          setModels(raw.models);
          setHasMore(raw.has_more);
          setStatus("ready");
        }
      } catch {
        if (active) { setModels([]); setStatus("failed"); }
      } finally {
        window.clearTimeout(timeout);
      }
    };
    void load();
    return () => { active = false; controller.abort(); window.clearTimeout(timeout); };
  }, [query, format, task, sort, page]);

  const openDetail = async (model: Model) => {
    setDetailId(model.id);
    setDetail(null);
    setDetailStatus("loading");
    try {
      const controller = new AbortController();
      const timeout = window.setTimeout(() => controller.abort(), 12000);
      let raw: unknown;
      try {
        const response = await fetch("/api/discovery/detail?repo=" + encodeURIComponent(model.id), {
          method: "GET", credentials: "omit", cache: "no-store", signal: controller.signal,
          headers: { Accept: "application/json" },
        });
        if (!response.ok) throw new Error("HF_DETAIL_UNAVAILABLE");
        raw = await response.json();
      } finally { window.clearTimeout(timeout); }
      if (!isObject(raw) || raw.ok !== true || !isObject(raw.model) ||
          raw.model.id !== model.id || !Array.isArray(raw.variants) ||
          !raw.variants.every(validVariant)) throw new Error("HF_BAD_DETAIL");
      setDetail({
        model, variants: raw.variants, fit_known: raw.fit_known === true,
        notice: typeof raw.notice === "string" ? raw.notice : "Yalnızca yaklaşık GPU tahmini.",
      });
      setDetailStatus("ready");
    } catch {
      setDetailStatus("failed");
    }
  };

  const changeFilters = (action: () => void) => {
    setPage(0);
    setDetailId("");
    setDetail(null);
    action();
  };

  return (
    <div className="hf-explorer">
      <div className="hf-header">
        <div>
          <p className="model-overline">HUGGING FACE · CANLI MODEL KEŞFİ</p>
          <h2>Hugging Face Modelleri</h2>
          <p>Hugging Face'in genel model indeksinde ara. GGUF modelleri Ollama kullanımına daha uygun adaylardır.</p>
        </div>
        <div className="hf-gpu-card">
          <strong>RTX 5060 Laptop · 8 GiB VRAM</strong>
          <small>Önceki Docker GPU kaydından alınan profil. Canlı VRAM ölçümü değil.</small>
        </div>
      </div>
      <section className="hf-recommendations" aria-label="8 GB için aday modeller">
        <div className="hf-recommend-title">
          <div><h3>8 GB GPU için keşfedilen adaylar</h3>
            <p>Hugging Face'teki GGUF dosyalarının doğrulanabilen boyutlarına göre, yaklaşık uyumluluk sıralaması.</p></div>
        </div>
        {candidateStatus === "loading" && <p className="hf-count" role="status">GGUF dosyalarının boyutları karşılaştırılıyor…</p>}
        {candidateStatus === "failed" && <p className="hf-count">Güncel tavsiye listesi alınamadı. Alttaki canlı aramayı kullanabilirsin.</p>}
        {candidateStatus === "ready" && candidates.length === 0 && <p className="hf-count">Dosya boyutuyla doğrulanmış aday yok; yanlış bir uyumluluk tahmini göstermiyoruz.</p>}
        {candidateStatus === "ready" && candidates.length > 0 &&
          <div className="hf-candidates">{candidates.map((model) =>
            <article className="hf-candidate" key={model.id}>
              <span className={"hf-fit-" + model.fit}>{FIT[model.fit]}</span>
              <strong>{model.id}</strong>
              <small>{model.file} · {model.gib.toLocaleString("tr-TR")} GiB</small>
              <p>{model.reason}</p>
              <a href={model.url} target="_blank" rel="noopener noreferrer">Hugging Face'de incele</a>
            </article>
          )}</div>}
      </section>
      <div className="hf-quick-categories" aria-label="Hızlı model aramaları">
        <span>Hızlı keşif:</span>
        {[
          { title: "Akıl yürütme", q: "reasoning", task: "text-generation" },
          { title: "Kod", q: "code", task: "text-generation" },
          { title: "Türkçe", q: "turkish", task: "text-generation" },
          { title: "Görsel anlama", q: "", task: "image-text-to-text" },
        ].map((preset) => (
          <button type="button" key={preset.title}
            onClick={() => changeFilters(() => {
              setInput(preset.q);
              setQuery(preset.q);
              setTask(preset.task);
            })}>{preset.title}</button>
        ))}
        <small>Konu kısayolları isim/etiket aramasıdır; model kabiliyetini garanti etmez.</small>
      </div>
      <form className="hf-search" onSubmit={(event) => {
        event.preventDefault();
        changeFilters(() => setQuery(input.trim()));
      }}>
        <label className="sr-only" htmlFor="hf-model-search">Model ara</label>
        <input id="hf-model-search" type="search" value={input} maxLength={72}
          placeholder="Model, geliştirici veya anahtar kelime ara…"
          onChange={(event) => setInput(event.target.value)} />
        <button type="submit">Ara</button>
      </form>
      <div className="hf-filters">
        <label>Görev
          <select value={task} onChange={(event) => changeFilters(() => setTask(event.target.value))}>
            {TASKS.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
          </select>
        </label>
        <label>Biçim
          <select value={format} onChange={(event) => changeFilters(() => setFormat(event.target.value as "gguf" | "all"))}>
            <option value="gguf">GGUF · Ollama adayları</option>
            <option value="all">Tüm biçimler · keşif</option>
          </select>
        </label>
        <label>Sırala
          <select value={sort} onChange={(event) => changeFilters(() => setSort(event.target.value))}>
            {SORTS.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
          </select>
        </label>
      </div>
      <p className="hf-note">Uyumluluk modeli çalıştırılarak doğrulanmaz. GPU belleği, GGUF ağırlıkları dışında bağlam, sürücü ve önbellek de kullanır. Lisans ve model güvenilirliğini kaynaktan inceleyin.</p>
      {status === "loading" && <p className="model-feedback" role="status">Hugging Face modelleri aranıyor…</p>}
      {status === "failed" && <p className="model-feedback model-feedback-warning" role="alert">
        Hugging Face model listesine erişilemedi. İnternet bağlantısı veya servis hız sınırı etkili olabilir.
      </p>}
      {status === "ready" && models.length === 0 && <p className="model-feedback">Bu filtrelerle model bulunamadı.</p>}
      {status === "ready" && models.length > 0 && (
        <>
          <p className="hf-count">{models.length} model gösteriliyor · Sayfa {page + 1} · Her arama Hugging Face'in canlı indeksine yönlendirilir.</p>
          <div className="hf-model-grid">
            {models.map((model) => (
              <article key={model.id} className="hf-model-card">
                <div className="hf-card-top">
                  <span className="hf-model-icon" aria-hidden="true">◈</span>
                  <span className="hf-model-type">{model.gguf ? "GGUF" : "Keşif"}</span>
                  {model.gated && <span className="hf-gated">Erişim koşullu</span>}
                </div>
                <h3>{model.id}</h3>
                <p>{model.task ?? "Görev etiketi belirtilmemiş"}</p>
                <div className="hf-metrics">
                  <span>İndirme: {model.downloads?.toLocaleString("tr-TR") ?? "—"}</span>
                  <span>Beğeni: {model.likes?.toLocaleString("tr-TR") ?? "—"}</span>
                </div>
                <div className="hf-card-actions">
                  <button type="button" className="model-refresh"
                    onClick={() => { void openDetail(model); }}>GPU uyumunu incele</button>
                  <a href={model.url} target="_blank" rel="noopener noreferrer">Model sayfası</a>
                </div>
              </article>
            ))}
          </div>
          <div className="hf-paging">
            <button type="button" disabled={page === 0} onClick={() => { setPage((n) => n - 1); setDetail(null); }}>Önceki</button>
            <span>Sayfa {page + 1}</span>
            <button type="button" disabled={!hasMore || page >= 5} onClick={() => { setPage((n) => n + 1); setDetail(null); }}>Sonraki</button>
          </div>
        </>
      )}
      {detailId && (
        <section className="hf-detail" aria-label="GGUF GPU uyumluluğu">
          <div className="hf-detail-heading">
            <h3>{detailId}</h3>
            <button type="button" onClick={() => { setDetailId(""); setDetail(null); }}>Kapat</button>
          </div>
          {detailStatus === "loading" && <p role="status">Model dosyaları ve kuantizasyonları okunuyor…</p>}
          {detailStatus === "failed" && <p role="alert">Model dosyalarının boyutları alınamadı; GPU uyumu belirsiz.</p>}
          {detailStatus === "ready" && detail && (
            <>
              {detail.variants.length ? <div className="hf-variant-list">
                {detail.variants.map((file) => (
                  <div key={file.file} className="hf-variant">
                    <div><strong>{file.file}</strong>
                      <small>{file.gib.toLocaleString("tr-TR")} GiB GGUF dosyası</small></div>
                    <div><span className={"hf-fit-" + file.fit}>{FIT[file.fit]}</span><small>{file.reason}</small></div>
                  </div>
                ))}
              </div> : <p>Boyutu doğrulanabilen bir GGUF dosyası yok. Bu modeli 8 GB GPU için otomatik önermiyorum.</p>}
              <small>{detail.notice}</small>
            </>
          )}
        </section>
      )}
      <p className="model-restriction">Hugging Face araması yalnızca herkese açık model metaverisini okur. Rastgele bir depodan otomatik model indirme veya kod çalıştırma yoktur. Resmi Ollama modellerini yüklemek için Önerilenler sekmesini kullan.</p>
    </div>
  );
}
