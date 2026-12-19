// Dosya Yolu: REPO_ROOT/webui/src/MemoryManager.tsx
// Amac: Kullaniciya ait, acik izne dayanan kalici hafiza notlarini yonetir
// Modul - View TypeScript React
// Version: 0.5.1-preview
// Aciklama: 32 not siniri; varsayilan model erisimi KAPALI; silme ikinci onay ister
// Bagimli Oldugu Katman: PostgreSQL memory gateway | Auth CSRF

import { useEffect, useState } from "react";

type MemoryNote = {
  id: string; content: string; enabled: boolean; created_at: string;
  source_conversation_id: string | null; source_message_id: number | null;
};
const MEMORY_ID = /^[A-Za-z0-9_-]{32}$/;

function parseNotes(value: unknown): MemoryNote[] {
  if (typeof value !== "object" || value === null ||
      !("ok" in value) || value.ok !== true ||
      !("memories" in value) || !Array.isArray(value.memories) || value.memories.length > 32)
    throw new Error("Geçersiz hafıza yanıtı.");
  for (const item of value.memories) {
    if (typeof item !== "object" || item === null ||
      !("id" in item) || typeof item.id !== "string" || !MEMORY_ID.test(item.id) ||
      !("content" in item) || typeof item.content !== "string" || item.content.length > 400 ||
      !("enabled" in item) || typeof item.enabled !== "boolean" ||
      !("created_at" in item) || typeof item.created_at !== "string" ||
      !("source_conversation_id" in item) ||
      (item.source_conversation_id !== null &&
        (typeof item.source_conversation_id !== "string" || !MEMORY_ID.test(item.source_conversation_id))) ||
      !("source_message_id" in item) ||
      (item.source_message_id !== null &&
        (typeof item.source_message_id !== "number" || !Number.isSafeInteger(item.source_message_id) || item.source_message_id <= 0)) ||
      ((item.source_conversation_id === null) !== (item.source_message_id === null))) {
      throw new Error("Geçersiz hafıza kaydı.");
    }
  }
  return value.memories as MemoryNote[];
}

export function MemoryManager({ csrf }: { csrf: string }) {
  const [notes, setNotes] = useState<MemoryNote[]>([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmId, setConfirmId] = useState("");
  const [editId, setEditId] = useState("");
  const [editText, setEditText] = useState("");

  const load = async (signal?: AbortSignal) => {
    const response = await fetch("/api/memories", {
      method: "GET", credentials: "same-origin", cache: "no-store", signal,
    });
    if (!response.ok) throw new Error("Hafıza notlarına erişilemiyor.");
    const raw: unknown = await response.json();
    setNotes(parseNotes(raw));
    setError("");
  };
  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal).catch(() => {
      if (!controller.signal.aborted) setError("Hafıza yüklenemedi; notlar değiştirilmedi.");
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, []);

  const mutate = async (path: string, method: "POST" | "PATCH", body: object) => {
    if (busy) return false;
    setBusy(true); setError("");
    try {
      const response = await fetch(path, {
        method, credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify(body),
      });
      if (!response.ok) throw new Error("Hafıza değişikliği kaydedilemedi.");
      await load();
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Hafıza servisi hatası.");
      return false;
    } finally { setBusy(false); }
  };

  return <div className="nova-memory-manager">
    <h3>Benim hafıza notlarım</h3>
    <p>İstersen bazı tercih ve bilgileri Nova10 için elle kaydet. Notlar başlangıçta pasiftir; yalnızca açtığın notlar sonraki sohbetlerde model bağlamına eklenir.</p>
    <form onSubmit={(event) => {
      event.preventDefault();
      const content = draft.trim();
      if (!content || content.length > 400) return;
      void mutate("/api/memories", "POST", { content }).then((ok) => { if (ok) setDraft(""); });
    }} className="nova-memory-add">
      <label htmlFor="nova-memory-text">Yeni hafıza notu</label>
      <textarea id="nova-memory-text" value={draft} maxLength={400} rows={3}
        onChange={(event) => setDraft(event.target.value)}
        placeholder="Örn. Yanıtlarında mümkün olduğunca Türkçe teknik terimler kullan…" />
      <div className="nova-memory-actions">
        <small>{draft.length}/400 · En fazla 32 not</small>
        <button type="submit" className="nova-settings-primary"
          disabled={loading || busy || !draft.trim() || notes.length >= 32}>Kaydet</button>
      </div>
    </form>
    {loading ? <p role="status">Notlar yükleniyor…</p> : error && notes.length === 0
      ? <div role="status" className="nova-settings-muted"><p>Hafıza listesi alınamadı. Kayıtlar silinmedi.</p>
          <button type="button" disabled={busy} onClick={() => {
            setLoading(true); setError("");
            void load().catch(() => setError("Hafıza listesine ulaşılamadı."))
              .finally(() => setLoading(false));
          }}>Yeniden dene</button>
        </div> : notes.length === 0
      ? <p className="nova-settings-muted">Henüz kayıtlı hafıza notun yok.</p>
      : <div className="nova-memory-list">
          {notes.map((note) => <article className="nova-memory-item" key={note.id}>
            {editId === note.id ?
              <form className="nova-memory-edit" onSubmit={(event) => {
                event.preventDefault();
                const content = editText.trim();
                if (!content || content.length > 400) return;
                void mutate("/api/memories/" + note.id, "PATCH", { content })
                  .then((ok) => { if (ok) setEditId(""); });
              }}>
                <label htmlFor={"nova-edit-" + note.id}>Notu düzenle</label>
                <textarea id={"nova-edit-" + note.id} rows={3} maxLength={400}
                  value={editText} onChange={(event) => setEditText(event.target.value)} />
                <div className="nova-memory-actions">
                  <button type="submit" disabled={busy || !editText.trim()}>Değişikliği kaydet</button>
                  <button type="button" disabled={busy} onClick={() => setEditId("")}>Vazgeç</button>
                </div>
              </form> : <p>{note.content}</p>}
            {note.source_conversation_id && note.source_message_id && (
              <small className="nova-memory-source">
                Kaynak sohbet: {note.source_conversation_id.slice(0, 8)}… · mesaj #{note.source_message_id}
                <span> · Not düzenlenirse alıntı kaynak bağlantısı kaldırılır.</span>
              </small>
            )}
            <div className="nova-memory-actions">
              <label className="nova-memory-enable">
                <input type="checkbox" checked={note.enabled} disabled={busy}
                  onChange={(event) => { void mutate("/api/memories/" + note.id,
                    "PATCH", { enabled: event.target.checked }); }}/>
                {note.enabled ? "Model bağlamında etkin" : "Model bağlamında kapalı"}
              </label>
              {editId !== note.id && <button type="button" className="nova-memory-forget"
                disabled={busy} onClick={() => {
                  setEditId(note.id); setEditText(note.content); setConfirmId("");
                }}>Düzenle</button>}
              {confirmId === note.id ?
                <div className="nova-memory-confirm">
                  <button type="button" disabled={busy} onClick={() => {
                    void mutate("/api/memories/" + note.id + "/forget",
                      "POST", { confirm: true }).then((ok) => { if (ok) setConfirmId(""); });
                  }}>Evet, bu notu unut</button>
                  <button type="button" disabled={busy} onClick={() => setConfirmId("")}>Vazgeç</button>
                </div> :
                <button type="button" className="nova-memory-forget" disabled={busy}
                  onClick={() => setConfirmId(note.id)}>Unut</button>}
            </div>
          </article>)}
        </div>}
    {error && <p role="alert" className="nova-settings-warning">{error}</p>}
    <p className="nova-settings-muted">Bu özellik otomatik hafıza çıkarma veya semantik arama değildir. Yalnızca açıkça etkinleştirdiğin sınırlı notları sohbet bağlamına verir; Work araç yetkisi oluşturmaz.</p>
  </div>;
}
