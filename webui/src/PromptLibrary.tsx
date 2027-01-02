// Dosya Yolu: REPO_ROOT/webui/src/PromptLibrary.tsx
// Amac: Kullaniciya ait yerel tekrar kullanilabilir mesaj taslaklari.
// Modul - View TypeScript React | Version: 0.1.0
// Bagimli Oldugu Katman: Workspace session
import { useEffect, useState } from "react";
import { fitsChatMessage } from "./chatMode";

type Fields = { title: string; shortcut: string; body: string };
type Template = Fields & { id: string; updated_at: string };
const empty: Fields = { title: "", shortcut: "", body: "" };
export function PromptLibrary({ csrf, draft, onDraft, busy }: {
  csrf: string; draft: string; onDraft: (text: string) => void; busy: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [dismissedShortcut, setDismissedShortcut] = useState("");
  const [templates, setTemplates] = useState<Template[]>([]);
  const [query, setQuery] = useState("");
  const [edit, setEdit] = useState<string | null>(null);
  const [fields, setFields] = useState<Fields>(empty);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const shortcut = /^\/([a-z0-9_-]{0,40})$/i.exec(draft);
  const visible = open || (!!shortcut && draft !== dismissedShortcut);
  useEffect(() => { if (!shortcut && dismissedShortcut) setDismissedShortcut(""); }, [draft,dismissedShortcut]);
  async function request(method: "GET" | "POST" | "PATCH", path = "", payload?: unknown) {
    const response = await fetch("/api/prompt-templates" + path, {
      method, credentials: "same-origin", cache: "no-store",
      headers: { "X-Nova10-CSRF": csrf, "Content-Type": "application/json" },
      ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
    });
    if (!response.ok) throw new Error("PROMPT_REQUEST_FAILED");
    return response.json();
  }
  useEffect(() => {
    if (!visible) return;
    let active = true;
    setPending(true); setError("");
    void request("GET").then(result => {
      if (active) setTemplates(result.templates);
    }).catch(() => { if (active) { setTemplates([]); setError("Taslaklar okunamadı."); } })
      .finally(() => { if (active) setPending(false); });
    return () => { active = false; };
  }, [visible, csrf]);
  const choices = templates.filter(t => shortcut
    ? t.shortcut.startsWith(shortcut[1].toLowerCase())
    : t.title.toLocaleLowerCase("tr").includes(query.toLocaleLowerCase("tr")) || ("/"+t.shortcut).includes(query.toLowerCase()));
  async function change(method: "POST" | "PATCH", path: string, payload: unknown) {
    setPending(true); setError("");
    try {
      await request(method, path, payload);
      setTemplates((await request("GET")).templates);
      setEdit(null); setFields(empty);
    } catch {
      setError("İşlem doğrulanamadı. Kısayol benzersiz olmalı; kayıtları yeniden açıp kontrol et.");
    } finally { setPending(false); }
  }
  return <div className="prompt-library">
    <button type="button" disabled={busy} aria-expanded={visible} onClick={() => {
      if (visible && shortcut) { setOpen(false); setDismissedShortcut(draft); return; }
      setOpen(!visible);
    }}>Prompt kütüphanesi</button>
    {visible && <section className="prompt-library-panel" aria-label="Prompt kütüphanesi">
      <p>Hazır taslaklar · /kısayol yaz veya aşağıdan seç. Mesaj otomatik gönderilmez.</p>
      <label>Prompt ara<input value={query} onChange={e => setQuery(e.target.value)} disabled={!!shortcut || pending}/></label>
      <button type="button" disabled={pending || busy} onClick={() => { setEdit(""); setFields(empty); }}>Yeni prompt</button>
      {error && <p role="alert">{error}</p>}
      {pending && <p role="status">Yükleniyor…</p>}
      {!pending && choices.length === 0 && <p>Eşleşen taslak yok.</p>}
      <ul>{choices.map(t => {
        const composed = shortcut || !draft.trim() ? t.body : draft + "\n" + t.body;
        return <li key={t.id}><span><strong>{t.title}</strong> /{t.shortcut}</span>
          <button type="button" disabled={busy || pending || !fitsChatMessage(composed)} onClick={() => { onDraft(composed); setOpen(false); }}>Taslağa ekle</button>
          <button type="button" disabled={busy || pending} onClick={() => { setEdit(t.id); setFields({title:t.title,shortcut:t.shortcut,body:t.body}); }}>Düzenle</button>
          <button type="button" disabled={busy || pending} onClick={() => { if (window.confirm(t.title+" silinsin mi?")) void change("POST","/"+t.id+"/delete",{confirm:true}); }}>Sil</button>
        </li>;
      })}</ul>
      {edit !== null && <form onSubmit={e => { e.preventDefault(); void change(edit ? "PATCH" : "POST", edit ? "/"+edit : "", fields); }}>
        <label>Prompt adı<input required maxLength={120} value={fields.title} onChange={e=>setFields({...fields,title:e.target.value})}/></label>
        <label>Kısayol (/) <input required pattern="[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}" maxLength={40} value={fields.shortcut} onChange={e=>setFields({...fields,shortcut:e.target.value})}/></label>
        <label>Prompt metni<textarea required maxLength={4096} value={fields.body} onChange={e=>setFields({...fields,body:e.target.value})}/></label>
        <button type="submit" disabled={pending || busy || !fitsChatMessage(fields.body)}>Prompt kaydet</button>
        <button type="button" disabled={pending} onClick={()=>setEdit(null)}>Vazgeç</button>
      </form>}
    </section>}
  </div>;
}
