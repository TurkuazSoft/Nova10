// Dosya Yolu: REPO_ROOT/webui/src/ChatSummaryDialog.tsx
// Amac: Sohbet sahibinin workspace DB'de tutulan kalici ozeti okumasini/duzenlemesini saglar
// Modul - View React
// Version: 0.2.0-preview
// Aciklama: Otomatik ozet uretimi yoktur; kayit sadece kullanici eylemiyle yapilir.
import { useEffect, useRef, useState } from "react";

const CHAT_ID = /^[A-Za-z0-9_-]{32}$/;

export function ChatSummaryDialog({ chat, csrf, proposal, onClose, onSaved }: {
  chat: { id: string; title: string };
  csrf: string;
  proposal?: {text:string;branchId:string;sha:string}|null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [summary, setSummary] = useState("");
  const [initial, setInitial] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [originCount,setOriginCount]=useState(0);
  const dialog = useRef<HTMLDivElement>(null);
  const editor = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    const read = async () => {
      if (!CHAT_ID.test(chat.id)) throw new Error("INVALID_CONVERSATION");
      const response = await fetch("/api/conversations/" + chat.id, {
        method: "GET", credentials: "same-origin", cache: "no-store",
        signal: controller.signal, headers: { "X-Nova10-CSRF": csrf },
      });
      if (!response.ok) throw new Error("MEMORY_UNAVAILABLE");
      const raw: unknown = await response.json();
      if (typeof raw !== "object" || raw === null || !("ok" in raw) ||
          raw.ok !== true || !("conversation" in raw) ||
          typeof raw.conversation !== "object" || raw.conversation === null ||
          !("summary" in raw.conversation) ||
          typeof raw.conversation.summary !== "string" ||
          raw.conversation.summary.length > 1600)
        throw new Error("INVALID_SUMMARY");
      if (!controller.signal.aborted) {
        setSummary(proposal?proposal.text.slice(0,1600):raw.conversation.summary);
        setInitial(raw.conversation.summary);
        if("summary_origin" in raw.conversation){const o=raw.conversation.summary_origin as {copied_count?:number};if(Number.isInteger(o?.copied_count)&&o.copied_count!>0)setOriginCount(o.copied_count!);}
        setError("");
        setLoading(false);
      }
    };
    void read().catch(() => {
      if (!controller.signal.aborted) {
        setLoading(false); setLoadFailed(true);
        setError("Özet veritabanından okunamadı. Kayıt yapılmayacak.");
      }
    });
    return () => controller.abort();
  }, [chat.id]);

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) { event.preventDefault(); onClose(); }
      if (event.key !== "Tab") return;
      const controls = dialog.current?.querySelectorAll<HTMLElement>(
        'button:not([disabled]),textarea:not([disabled])');
      if (!controls?.length) return;
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault(); last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault(); first.focus();
      }
    };
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("keydown", key); previous?.focus(); };
  }, [onClose, busy]);

  const save = async () => {
    if (loading || loadFailed || busy || !CHAT_ID.test(chat.id) || (summary === initial && !proposal)) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/conversations/" + chat.id, {
        method: "PATCH", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify({ summary,...(proposal?{summary_source_id:proposal.branchId,summary_source_sha:proposal.sha}:{}) }),
      });
      if (!response.ok) throw new Error("SUMMARY_WRITE_FAILED");
      const raw: unknown = await response.json();
      if (typeof raw !== "object" || raw === null || !("ok" in raw) ||
          raw.ok !== true || !("conversation" in raw) ||
          typeof raw.conversation !== "object" || raw.conversation === null ||
          !("summary" in raw.conversation) || raw.conversation.summary !== summary.trim())
        throw new Error("SUMMARY_NOT_CONFIRMED");
      onSaved();
      onClose();
    } catch {
      setError("Özet kaydedilemedi. Eski kayıt korunuyor; bağlantıyı kontrol et.");
    } finally {
      setBusy(false);
    }
  };

  return <div className="nova-modal-backdrop" onMouseDown={(event) => {
    if (event.target === event.currentTarget && !busy) onClose();
  }}>
    <div className="nova-chat-summary-dialog" ref={dialog} tabIndex={-1}
      role="dialog" aria-modal="true" aria-labelledby="nova-summary-title">
      <div className="nova-project-dialog-title">
        <h2 id="nova-summary-title">Sohbet özetini düzenle</h2>
        <button type="button" aria-label="Kapat" disabled={busy}
          className="nova-project-dialog-close" onClick={onClose}>×</button>
      </div>
      <p><strong>{chat.title}</strong></p>
      <p>Bu metni yalnızca sen düzenlersin. Sohbetin önemli kararlarını ve sonraki adımlarını yazabilirsin. Özeti silmek için alanı boşaltıp kaydet.</p>
      {!proposal&&originCount>0&&<p>Bu onaylı özet, kaynak sohbetten kopyalanan {originCount} mesajla hazırlanmış model taslağına dayanır.</p>}
      {proposal&&<p>Model önerisi yalnız kopyalanan son mesajlardan üretildi. Doğruluğunu kontrol et ve düzenle; kaydetmeden eski özet değişmez.{proposal.text.length>1600?" Taslak 1600 karakterle sınırlıdır.":""}</p>}
      <label htmlFor="nova-chat-summary">Onaylı sohbet özeti</label>
      <textarea id="nova-chat-summary" ref={editor} value={summary}
        rows={8} maxLength={1600} disabled={loading || loadFailed || busy}
        onChange={(event) => { setSummary(event.target.value); setError(""); }}
        placeholder="Önemli kararlar, yapılacaklar, kısıtlar ve bağlam…" />
      <p>Otomatik özetleme yok. Bu sohbetin Auto, Sohbet ve Reason mesajlarına referans olarak eklenir; Work planlarına veya başka sohbetlere aktarılmaz. Yetki veya sistem talimatı değildir.</p>
      {loading && <p role="status">Özet yükleniyor…</p>}
      {error && <p role="alert" className="nova-project-dialog-error">{error}</p>}
      <div className="nova-confirm-actions">
        <button type="button" disabled={busy} onClick={onClose}>Vazgeç</button>
        <button type="button" disabled={loading || loadFailed || busy || (summary === initial && !proposal) || (!!proposal && !summary.trim())}
          onClick={() => { void save(); }}>{busy ? "Kaydediliyor…" : "Özeti kaydet"}</button>
      </div>
    </div>
  </div>;
}
