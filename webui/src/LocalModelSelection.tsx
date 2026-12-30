// Dosya Yolu: REPO_ROOT/webui/src/LocalModelSelection.tsx
// Amac: Sohbet ve ayarlar icin ortak yerel model secimi
// Modul - View TypeScript React
// Version: 0.1.0
// Aciklama: Yalniz acik kullanici eylemi ile listele/etkinlestir
// Bagimli Oldugu Katman: Paired local model API
import { useEffect, useId, useRef, useState } from "react";

type Props = {
  csrf: string; permissions: string[]; models: string[];
  reasonSupported: boolean; workSupported: boolean; modelBusy: boolean;
  onModelActivated: () => void; onCatalog: () => void; onOpenEngine?: () => void; compact?: boolean; engineOnly?: boolean;
};
export function LocalModelSelection({csrf, permissions, models, reasonSupported, workSupported, modelBusy,
  onModelActivated, onCatalog, onOpenEngine, compact = false, engineOnly = false}: Props) {
  const modelAbort = useRef<AbortController | null>(null);
  const selectId = useId();
  useEffect(() => () => modelAbort.current?.abort(), []);
  const [installedModels, setInstalledModels] = useState<string[]>([]);
  const [chosenModel, setChosenModel] = useState("");
  const [loadingModels, setLoadingModels] = useState(false);
  const [modelNotice, setModelNotice] = useState("");
  const preparePortable = async (signal: AbortSignal) => {
    const read = async (start: boolean) => {
      const response = await fetch(start ? "/api/models/local/prepare" : "/api/models/local/portable", {
        method: start ? "POST" : "GET", credentials: "same-origin", cache: "no-store", signal,
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        ...(start ? { body: JSON.stringify({ confirm: true }) } : {}),
      });
      if (!response.ok) throw new Error("Portable Ollama oturumu doğrulanamadı. Yeniden eşleştirip dene.");
      const result = await response.json();
      if (result.ok !== true || typeof result.runtime !== "object" || result.runtime === null ||
          typeof result.runtime.phase !== "string") throw new Error("Ollama hazırlık durumu geçersiz.");
      return result.runtime;
    };
    let state = await read(true);
    const until = Date.now() + 3700_000;
    while (Date.now() < until) {
      if (signal.aborted) throw new Error("Hazırlık izleme kapatıldı.");
      if (state.phase === "ready") return;
      if (state.phase === "failed" || state.phase === "stopped") {
        const message: Record<string,string> = {
          OLLAMA_PORT_IN_USE: "11434 portu başka bir uygulama tarafından kullanılıyor. Mevcut Ollama'yı kapatıp yeniden dene; Nova10 onu kendiliğinden kapatmaz.",
          OLLAMA_DISK_SPACE: "Ollama motorunu indirmek ve açmak için Nova10'un diskinde yeterli boş alan yok.",
          OLLAMA_ARCHIVE_HASH: "İndirilen motorun SHA-256 değeri eşleşmedi; kurulmadı.",
          OLLAMA_PAYLOAD_HASH: "Motor dosyaları doğrulanamadı; kurulmadı.",
          OLLAMA_EXISTING_INVALID: "Mevcut portable motor doğrulanamadı. Dosyalar korunuyor.",
          OLLAMA_LEGACY_LAYOUT: "Eski Ollama klasörü bulundu. Nova10’u kapatıp ollama klasörünü runtime/ollama konumuna kopyalayın; mevcut dosyaları birleştirmeyin.",
          OLLAMA_PATH_REDIRECTED: "Motor klasörü başka bir konuma yönlendirilmiş; güvenli kurulum durduruldu.",
          OLLAMA_DOWNLOAD_UNAVAILABLE: "Resmî Ollama paketine ulaşılamadı. İnternet bağlantısını kontrol et.",
          OLLAMA_DOWNLOAD_TIMEOUT: "Ollama indirme zaman sınırı aşıldı; yeniden dene.",
          OLLAMA_READY_TIMEOUT: "Ollama işlemi zamanında hazır olamadı.",
          OLLAMA_PROCESS_LOST: "Portable Ollama işlemi durdu.",
        };
        throw new Error(message[String(state.error)] || "Portable Ollama hazırlanamadı. Mevcut dosyalar korunuyor.");
      }
      const phases: Record<string,string> = { checking:"Portable motor kontrol ediliyor…", downloading:"Ollama indiriliyor", verifying:"SHA-256 doğrulanıyor…", extracting:"Motor dosyaları açılıyor…", starting:"Ollama başlatılıyor…" };
      const ratio = Number(state.total) > 0 && Number.isFinite(Number(state.done)) ? Math.max(0, Math.min(100, Math.floor(Number(state.done) * 100 / Number(state.total)))) : null;
      setModelNotice((phases[state.phase] || "Ollama hazırlanıyor…") + (ratio !== null ? " %"+ratio : ""));
      await new Promise(resolve => window.setTimeout(resolve, 1000));
      state = await read(false);
    }
    throw new Error("İndirme izleme süresi doldu; modeli yeniden listeleyerek güncel durumu kontrol et.");
  };

  const modelAction = async (activate: boolean) => {
    if (loadingModels || modelBusy || (activate && !installedModels.includes(chosenModel))) return;
    setLoadingModels(true); setModelNotice("");
    const controller = new AbortController();
    modelAbort.current = controller;
    try {
      if (engineOnly) {
        if (!permissions.includes("models.portable")) throw new Error("Motor yönetim izni bulunmuyor.");
        await preparePortable(controller.signal);
        setModelNotice("Portable Ollama hazır.");
        return;
      }
      const response = await fetch(activate ? "/api/models/local/activate" : "/api/models/local/list", {
        method: "POST", credentials: "same-origin", cache: "no-store", signal: controller.signal,
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify(activate ? { model: chosenModel, confirm: true } : {}),
      });
      const raw = await response.json();
      if (!response.ok) {
        if (response.status === 429) throw new Error("Yanıt tamamlanmadan model değiştirilemez.");
        if (response.status === 403) throw new Error("Oturum veya model seçimi geçersiz. Yeniden eşleştirip modelleri listele.");
        if (raw.error === "MODEL_NOT_INSTALLED") throw new Error("Model değişmiş veya kaldırılmış. Kurulu modelleri yeniden listele.");
        if (raw.error === "MODEL_INVENTORY_LIMIT") throw new Error("Model envanteri desteklenen sınırı aşıyor.");
        if (raw.error === "PROVIDER_RESPONSE_INVALID") throw new Error("Ollama yanıtı geçersiz veya çok büyük.");
        if (raw.error === "PORTABLE_OLLAMA_NOT_READY") throw new Error("Portable Ollama hazır değil. Yönetim Merkezi → Motor bölümünde hazırla.");
        throw new Error("127.0.0.1:11434 üzerindeki Ollama servisine ulaşılamadı. Yönetim Merkezi → Motor bölümünden portable motorun durumunu kontrol et.");
      }
      if (raw.ok !== true || !Array.isArray(raw.models) || raw.models.length > 64 ||
          !raw.models.every((m: unknown) => typeof m === "object" && m !== null && "name" in m &&
            typeof m.name === "string" && m.name.length <= 256)) throw new Error("Model listesi geçersiz.");
      const names: string[] = raw.models.map((m: {name: string}) => m.name);
      if (activate) {
        if (names.length !== 1 || names[0] !== chosenModel) throw new Error("Model etkinleştirmesi doğrulanamadı.");
        setModelNotice(compact ? "Bu oturum için yerel model etkin." : "Bu oturum için yerel model etkin. Sohbetler bölümüne geçebilirsin.");
        onModelActivated();
      } else {
        setInstalledModels(names); setChosenModel("");
        setModelNotice(names.length ? "Modeli seç ve etkinleştir." : permissions.includes("models.portable") ? "Portable Ollama hazır, fakat runtime/ollama/models içinde kurulu model yok. Model dosyaları otomatik indirilmez." : "Ollama yanıt verdi ancak kullanılabilir yerel model bulunamadı. Bulut veya geçersiz modeller gösterilmez.");
      }
    } catch (error) {
      if (!activate) { setInstalledModels([]); setChosenModel(""); }
      setModelNotice(error instanceof Error ? error.message : "Yerel model işlemi tamamlanamadı.");
    } finally { if (modelAbort.current === controller) modelAbort.current = null; setLoadingModels(false); }
  };

  if (engineOnly) return <section className="settings-card settings-model-card" aria-label="Portable Ollama motoru">
    <h3>Portable Ollama motoru</h3>
    <p>Motor eksikse doğrulanmış portable paket hazırlanır (yaklaşık 1,69 GB). Mevcut modeller korunur; Docker gerekmez.</p>
    {permissions.includes("models.portable")&&<button type="button" className="model-refresh" disabled={loadingModels||modelBusy}
      onClick={()=>void modelAction(false)}>Portable Ollama'yı hazırla</button>}
    {permissions.includes("models.acquire")&&<button type="button" className="model-refresh" onClick={onCatalog}>Model kataloğunu aç</button>}
    {modelNotice&&<p role="status" className="nova-settings-notice">{modelNotice}</p>}
  </section>;
  return (
            <section className={compact ? "settings-card settings-model-card nova-quick-model-card" : "settings-card settings-model-card"} aria-label="Model ve Ollama">
              <div className="settings-card-header"><div><h3>Yerel model</h3>
                <p>Ollama · Bilgisayarında çalışır</p></div><span className="settings-status-pill" data-ready={!!models[0]}>
                  <span aria-hidden="true">●</span> {models[0] ? "Etkin" : "Model seçilmedi"}</span></div>
              <div className="settings-active-model"><span>Etkin model</span><strong>{models[0] || "Yok"}</strong></div>
              {models[0] && <p className="settings-inline-note">{workSupported ? "Çalışma planı desteği doğrulandı (yalnız taslak)." : "Çalışma planı için doğrulanmış Qwen3 1.7B gerekir."}</p>}
              {models[0] && <p className="settings-inline-note">{reasonSupported ? "Reason desteği doğrulandı." : "Reason desteği doğrulanmadı; normal sohbet kullanılabilir."}</p>}
              {permissions.includes("models.portable") && <p className="settings-inline-note">Motor hazırlığı Yönetim Merkezi’nde yapılır. Model listelemek motor kurmaz.</p>}
              {permissions.includes("models.select") ? <>
                <div className="settings-card-actions">
                  <button type="button" className="model-refresh" disabled={loadingModels || modelBusy}
                    onClick={() => { void modelAction(false); }}>Kurulu modelleri listele</button>
                  {permissions.includes("models.acquire") && <button type="button" className="model-refresh" onClick={() => onCatalog()}>Model kataloğunu aç</button>}
                  {permissions.includes("models.portable") && onOpenEngine && <button type="button" className="model-refresh" onClick={onOpenEngine}>Motor ayarlarını aç</button>}
                </div>
                <div className="settings-model-selector"><label htmlFor={selectId}>Yerel model seç</label>
                <div className="settings-model-select-row">
                <select id={selectId} value={chosenModel}
                  disabled={loadingModels || modelBusy || !installedModels.length}
                  onChange={(event) => setChosenModel(event.target.value)}>
                  <option value="">Model seç</option>
                  {installedModels.map((m) => <option key={m} value={m}>{m}</option>)}
                </select>
                <button type="button" className="model-refresh" disabled={loadingModels || modelBusy || !chosenModel}
                  onClick={() => { void modelAction(true); }}>Bu oturum için etkinleştir</button></div></div>
                {modelNotice && <p className="nova-settings-notice" role="status">{modelNotice}</p>}
              </> : <p>Bu çalışma modunda model seçimi kullanılamaz.</p>}
              <p className="settings-inline-note">Model otomatik seçilmez veya indirilmez. Bulut ve araç erişimi burada açılmaz.</p>
            </section>
  );
}
