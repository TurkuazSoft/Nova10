// Dosya Yolu: REPO_ROOT/webui/src/MemoryManager.tsx
// Amac: Host tarafindan yetkilendirilen proje hafizasini inceleme
// Modul - View TypeScript React
// Version: 0.6.0-preview
// Aciklama: Metadata sayfalama, bagimsiz detay sorgusu; model ve mutasyon yetkisi yok
// Bagimli Oldugu Katman: Workspace memory read API

import { useEffect, useState } from "react";

const ID = /^[A-Za-z0-9_.-]{1,128}$/;
const KINDS: Record<string, string> = {
  user: "Kullanıcı", project: "Proje", rule: "Kural", decision: "Karar",
  experience: "Deneyim", task: "Görev", technical: "Teknik",
};
const EVIDENCE: Record<string, string> = {
  user_approved: "Kullanıcı onaylı", verified_event: "Doğrulanmış olay", unverified: "Doğrulanmamış",
};
type Row = { record_id: string; revision: string; kind: string; evidence: string; updated_at: string };
type Page = { project_id: string; rows: Row[]; next_cursor: string | null };
type Detail = Row & { text: string; source: string };

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function isId(value: unknown): value is string {
  return typeof value === "string" && ID.test(value);
}
function isRow(value: unknown): value is Row {
  return isObject(value) && isId(value.record_id) && typeof value.revision === "string" &&
    /^[1-9][0-9]{0,18}$/.test(value.revision) && typeof value.kind === "string" &&
    Object.hasOwn(KINDS, value.kind) && typeof value.evidence === "string" &&
    Object.hasOwn(EVIDENCE, value.evidence) && typeof value.updated_at === "string" &&
    value.updated_at.length <= 128;
}
function parsePage(value: unknown): Page {
  if (!isObject(value) || value.ok !== true || !isId(value.project_id) ||
    !Array.isArray(value.rows) || value.rows.length > 20 || !value.rows.every(isRow) ||
    (value.next_cursor !== null && !isId(value.next_cursor))) throw new Error("Geçersiz hafıza listesi.");
  return { project_id: value.project_id, rows: value.rows, next_cursor: value.next_cursor };
}
function parseDetail(value: unknown, project: string, rid: string): Detail {
  if (!isObject(value) || value.ok !== true || value.project_id !== project ||
    !isObject(value.record)) throw new Error("Hafıza kapsamı değişti.");
  const record = value.record;
  const { text, source } = record;
  if (!isRow(record) || record.record_id !== rid || typeof text !== "string" ||
    text.length > 65536 || typeof source !== "string" || source.length > 2048)
    throw new Error("Geçersiz hafıza kaydı.");
  return { ...record, text, source };
}

async function query(csrf: string, action: "list" | "detail", body: object, signal: AbortSignal) {
  const response = await fetch("/api/memories/" + action, {
    method: "POST", credentials: "same-origin", cache: "no-store", signal,
    headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
    body: JSON.stringify(body),
  });
  if (response.status === 403) throw new Error("Bu oturuma hafıza okuma yetkisi verilmedi.");
  if (!response.ok) throw new Error("Hafıza kaydı alınamadı. Kayıtlar değiştirilmedi.");
  return response.json() as Promise<unknown>;
}

function MemoryReader({ csrf }: { csrf: string }) {
  const [cursor, setCursor] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const [page, setPage] = useState<Page | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);

  useEffect(() => {
    const ctl = new AbortController();
    setPage(null); setSelected(null); setDetail(null); setError(""); setLoading(true);
    void query(csrf, "list", cursor === null ? {} : { after: cursor }, ctl.signal)
      .then(parsePage).then(value => { if (!ctl.signal.aborted) setPage(value); })
      .catch(err => { if (!ctl.signal.aborted) setError(err instanceof Error ? err.message : "Hafıza alınamadı."); })
      .finally(() => { if (!ctl.signal.aborted) setLoading(false); });
    return () => ctl.abort();
  }, [csrf, cursor, reload]);

  useEffect(() => {
    setDetail(null); setDetailLoading(false);
    if (!selected || !page) return;
    const ctl = new AbortController();
    setDetailLoading(true); setError("");
    void query(csrf, "detail", { record_id: selected }, ctl.signal)
      .then(value => parseDetail(value, page.project_id, selected))
      .then(value => { if (!ctl.signal.aborted) setDetail(value); })
      .catch(err => { if (!ctl.signal.aborted) setError(err instanceof Error ? err.message : "Detay alınamadı."); })
      .finally(() => { if (!ctl.signal.aborted) setDetailLoading(false); });
    return () => ctl.abort();
  }, [csrf, selected, page]);

  const navigate = (next: string | null) => {
    setPage(null); setSelected(null); setDetail(null); setError(""); setLoading(true);
    setCursor(next); setReload(v => v + 1);
  };
  return <div className="nova-memory-manager">
    <p>Yalnızca bu oturum için yerel operatörün yetkilendirdiği proje hafızasını inceleyebilirsin. Liste ve içerik erişimi birbirinden ayrıdır.</p>
    {loading && <p role="status">Hafıza yükleniyor…</p>}
    {page && <>
      <p>Proje: <strong>{page.project_id}</strong></p>
      {page.rows.length === 0 && <p>Bu kapsamda görüntülenebilir kayıt yok.</p>}
      <div className="nova-memory-list">
        {page.rows.map(row => <article className="nova-memory-item" key={row.record_id}>
          <p>{KINDS[row.kind]} · {EVIDENCE[row.evidence]}</p>
          <small>Sürüm {row.revision} · {row.updated_at}</small>
          <div className="nova-memory-actions">
            <button type="button" onClick={() => { setDetail(null); setSelected(selected === row.record_id ? null : row.record_id); }}>
              {selected === row.record_id ? "Detayı kapat" : "Detayı göster"}
            </button>
          </div>
          {selected === row.record_id && detailLoading && <p role="status">İçerik yükleniyor…</p>}
          {selected === row.record_id && detail?.record_id === row.record_id &&
            <div><p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{detail.text}</p>
              <small style={{ overflowWrap: "anywhere" }}>Kaynak: {detail.source} · Sürüm {detail.revision}</small></div>}
        </article>)}
      </div>
    </>}
    {error && <p role="alert" className="nova-settings-warning">{error}</p>}
    <div className="nova-memory-actions">
      <button type="button" disabled={loading} onClick={() => navigate(null)}>Başa dön / yenile</button>
      {page?.next_cursor && <button type="button" onClick={() => navigate(page.next_cursor)}>Sonraki sayfa</button>}
    </div>
    <p className="nova-settings-muted">Bu ekran hafızayı değiştirmez veya model ile paylaşmaz.</p>
  </div>;
}

export function MemoryManager({ csrf }: { csrf: string }) {
  return <MemoryReader key={csrf} csrf={csrf} />;
}
