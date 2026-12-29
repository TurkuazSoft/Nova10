// Dosya Yolu: REPO_ROOT/webui/src/ProjectActionDialog.tsx
// Amac: Proje yeniden adlandirma, ayarlar, yerel baglanti ve guvenli silme onayi
// Modul - View React
// Version: 0.1.0-preview
import { useEffect, useRef, useState } from "react";
import type { Project } from "./projectApi";
import { NavIcon } from "./NavIcon";

export type ProjectAction = "rename" | "settings" | "delete" | "share";

export function ProjectActionDialog({ project, action, conversationCount, activeModel, onClose, onSave, onDelete }: {
  project: Project;
  action: ProjectAction;
  conversationCount: number;
  activeModel: string;
  onClose: () => void;
  onSave: (name: string, description: string, summary: string, instructions: string, preferredModel: string) => Promise<void>;
  onDelete: () => Promise<void>;
}) {
  const [name, setName] = useState(project.name);
  const [description, setDescription] = useState(project.description);
  const [summary, setSummary] = useState(project.summary);
  const [instructions, setInstructions] = useState(project.instructions);
  const [preferredModel, setPreferredModel] = useState(project.preferred_model);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prior = document.activeElement as HTMLElement | null;
    if (action === "delete") panel.current?.focus();
    else input.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) { event.preventDefault(); onClose(); }
      if (event.key !== "Tab") return;
      const controls = panel.current?.querySelectorAll<HTMLElement>(
        'button:not([disabled]),input:not([disabled]),textarea:not([disabled])');
      if (!controls?.length) return;
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault(); last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault(); first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); prior?.focus(); };
  }, [action, busy, onClose]);

  const submit = async () => {
    if (busy) return;
    setBusy(true); setError("");
    try {
      if (action === "delete") await onDelete();
      else await onSave(name.trim(), description, summary, instructions, preferredModel);
    } catch (e) {
      setError(e instanceof Error && e.message==="PROJECT_HAS_NOTES" ? "Önce proje notlarını kaldır. Proje korunuyor." : e instanceof Error && e.message==="PROJECT_HAS_FILES" ? "Önce proje kaynaklarındaki dosya kopyalarını kaldır. Proje korunuyor." : "İşlem tamamlanamadı. Proje kayıtları korunuyor; bağlantıyı kontrol et.");
    } finally { setBusy(false); }
  };
  const localUrl = window.location.origin + "/#project/" + project.id;
  const heading = action === "rename" ? "Projeyi yeniden adlandır" :
    action === "settings" ? "Proje ayarları" :
    action === "delete" ? "Projeyi sil" : "Projeyi paylaş";

  return <div className="nova-modal-backdrop nova-project-modal-layer" onMouseDown={(event) => {
    if (event.target === event.currentTarget && !busy) onClose();
  }}>
    <div ref={panel} tabIndex={-1} className="nova-project-action-dialog" role="dialog"
      aria-modal="true" aria-labelledby="nova-project-action-title">
      <div className="nova-project-dialog-title">
        <h2 id="nova-project-action-title">{heading}</h2>
        <button type="button" aria-label="Kapat" disabled={busy}
          className="nova-project-dialog-close" onClick={onClose}>×</button>
      </div>
      {action === "delete" ? <>
        <p><strong>{project.name}</strong> projesi kaldırılacak.</p>
        <p>Bu projeye bağlı {conversationCount} sohbet silinmeyecek; proje klasöründen ayrılarak normal sohbet geçmişinde korunacak.</p>
        <p>Bu klasörün adı, açıklaması, onaylı özeti ve proje tercihleri geri alınamaz. Sohbet kayıtları korunur.</p>
        <div className="nova-project-dialog-footer">
          <button type="button" className="nova-project-secondary" disabled={busy} onClick={onClose}>Vazgeç</button>
          <button type="button" className="nova-project-danger" disabled={busy}
            onClick={() => { void submit(); }}>{busy ? "Siliniyor…" : "Projeyi sil"}</button>
        </div>
      </> : action === "share" ? <>
        <p>Bu bağlantı yalnızca <strong>bu cihazdaki Nova10 oturumunda</strong> projeyi açar. Başka kullanıcılara erişim yetkisi vermez.</p>
        <div className="nova-project-share-link">
          <NavIcon name="Projeler" />
          <input readOnly aria-label="Yerel proje bağlantısı" value={localUrl} ref={input} />
        </div>
        <div className="nova-project-dialog-footer">
          <button type="button" className="nova-project-secondary" onClick={onClose}>Kapat</button>
          <button type="button" onClick={() => {
            if (!navigator.clipboard?.writeText) { input.current?.select(); setError("Pano kullanılamıyor. Seçili bağlantıyı elle kopyala."); return; }
            void navigator.clipboard.writeText(localUrl).then(() => {
              setCopied(true); setError("");
            }).catch(() => { input.current?.select(); setError("Bağlantı kopyalanamadı. Seçili bağlantıyı elle kopyala."); });
          }}>{copied ? "Kopyalandı ✓" : "Yerel bağlantıyı kopyala"}</button>
        </div>
      </> : <form onSubmit={(event) => { event.preventDefault(); void submit(); }}>
        <label htmlFor="nova-project-action-name">Proje adı</label>
        <div className="nova-project-dialog-input">
          <NavIcon name="Projeler" />
          <input ref={input} id="nova-project-action-name" value={name}
            maxLength={120} disabled={busy} onChange={(event) => setName(event.target.value)} required />
        </div>
        {action === "settings" && <>
          <label htmlFor="nova-project-action-description">Proje açıklaması</label>
          <textarea id="nova-project-action-description" className="nova-project-description"
            value={description} maxLength={500} disabled={busy} rows={4}
            onChange={(event) => setDescription(event.target.value)}
            placeholder="Bu proje hangi çalışmalar için kullanılıyor?" />
          <label htmlFor="nova-project-action-summary">Onaylı proje özeti</label>
          <textarea id="nova-project-action-summary" className="nova-project-description"
            value={summary} maxLength={1600} disabled={busy} rows={6}
            onChange={(event) => setSummary(event.target.value)}
            placeholder="Önemli kararlar, teknoloji seçimleri ve sonraki adımlar. Yalnızca sen kaydedersin." />
          <p className="nova-project-settings-notice">Bu özeti sen düzenlersin. Bu projeye bağlı Auto, Sohbet ve Reason mesajlarına referans olarak eklenir. Work planları, başka projeler ve ayrı hafıza kayıtları etkilenmez. Alanı boşaltıp kaydetmek sonraki yanıtlardan kaldırır.</p>
          <label htmlFor="nova-project-instructions">Proje talimatları</label>
          <textarea id="nova-project-instructions" className="nova-project-description" value={instructions}
            maxLength={2048} rows={4} disabled={busy} onChange={e=>setInstructions(e.target.value)}
            placeholder="Örn. Bu projede Türkçe, kısa ve örnekli cevap ver."/>
          <p className="nova-project-settings-notice">Yalnız bu projenin sohbetleri için tercih. Nova10 kimliği, araç yetkileri ve Work planı değişmez.</p>
          <label>Tercih edilen yerel model</label>
          <p>{preferredModel || "Belirlenmedi"}</p>
          <div className="nova-project-profile-actions">
          <button type="button" disabled={busy || !activeModel || activeModel===preferredModel}
            onClick={()=>setPreferredModel(activeModel)}>Etkin modeli tercih olarak kaydet{activeModel ? ": "+activeModel : ""}</button>
          <button type="button" disabled={busy || !preferredModel} onClick={()=>setPreferredModel("")}>Model tercihini kaldır</button>
          </div>
          <p className="nova-project-settings-notice">Model tercihi yalnız hatırlatmadır. Oturumun etkin modeli değişmez. Model merkezinde doğrulayıp açıkça etkinleştir.</p>
        </>}
        <div className="nova-project-dialog-footer">
          <button type="button" className="nova-project-secondary" disabled={busy} onClick={onClose}>Vazgeç</button>
          <button type="submit" disabled={busy || !name.trim() ||
            (name.trim() === project.name && description === project.description && summary === project.summary && instructions === project.instructions && preferredModel === project.preferred_model) || new TextEncoder().encode(instructions.trim()).length > 2048}>
            {busy ? "Kaydediliyor…" : "Kaydet"}
          </button>
        </div>
      </form>}
      {error && <p className="nova-project-dialog-error" role="alert">{error}</p>}
    </div>
  </div>;
}
