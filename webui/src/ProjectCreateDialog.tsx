// Dosya Yolu: REPO_ROOT/webui/src/ProjectCreateDialog.tsx
// Amac: ChatGPT tarzi, gercek proje olusturma penceresi
// Modul - View React
// Version: 0.1.0-preview
import { useEffect, useRef, useState } from "react";
import { NavIcon } from "./NavIcon";

export function ProjectCreateDialog({ onClose, onCreate }: {
  onClose: () => void;
  onCreate: (name: string) => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const dialog = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const previousFocus = document.activeElement as HTMLElement | null;
    input.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) { event.preventDefault(); onClose(); }
      if (event.key === "Tab") {
        const controls = dialog.current?.querySelectorAll<HTMLElement>(
          'input:not([disabled]),button:not([disabled])');
        if (!controls?.length) return;
        const first = controls[0], last = controls[controls.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault(); last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault(); first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      previousFocus?.focus();
    };
  }, [onClose, busy]);
  const submit = async () => {
    if (!name.trim() || busy) return;
    setBusy(true); setError("");
    try { await onCreate(name.trim()); }
    catch { setError("Proje oluşturulamadı. Bağlantını kontrol edip yeniden dene."); }
    finally { setBusy(false); }
  };
  return <div className="nova-modal-backdrop nova-project-modal-layer" onMouseDown={(event) => {
    if (event.target === event.currentTarget && !busy) onClose();
  }}>
    <div ref={dialog} role="dialog" aria-modal="true" aria-labelledby="nova-create-project-title"
      aria-describedby="nova-project-description" className="nova-project-dialog">
      <div className="nova-project-dialog-title">
        <h2 id="nova-create-project-title">Proje oluştur</h2>
        <button type="button" className="nova-project-dialog-close" aria-label="Kapat"
          disabled={busy} onClick={onClose}>×</button>
      </div>
      <form onSubmit={(event) => { event.preventDefault(); void submit(); }}>
        <label htmlFor="nova-create-project-name">Proje adı</label>
        <div className="nova-project-dialog-input">
          <NavIcon name="Projeler" />
          <input ref={input} id="nova-create-project-name" value={name}
            maxLength={120} disabled={busy}
            placeholder="Örn. Nova10 geliştirme"
            onChange={(event) => setName(event.target.value)} />
        </div>
        <div id="nova-project-description" className="nova-project-dialog-note">
          <span aria-hidden="true">✧</span>
          <p>Projeler, sohbetleri aynı çalışma alanında toplar.
            Projeler arası otomatik hafıza henüz geliştirme aşamasında.</p>
        </div>
        {error && <p className="nova-project-dialog-error" role="alert">{error}</p>}
        <div className="nova-project-dialog-footer">
          <span>Yerel PostgreSQL</span>
          <button type="submit" disabled={busy || !name.trim()}>
            {busy ? "Oluşturuluyor…" : "Proje oluştur"}
          </button>
        </div>
      </form>
    </div>
  </div>;
}
