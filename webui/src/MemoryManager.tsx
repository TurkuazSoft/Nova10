// Dosya Yolu: REPO_ROOT/webui/src/MemoryManager.tsx
// Amac: Host tarafindan yetkilendirilen proje hafizasini inceleme
// Modul - View TypeScript React
// Version: 0.9.0-preview
// Aciklama: Metadata sayfalama, bagimsiz detay sorgusu; ayrik yazma izinleri ve revizyon; istege bagli yerel anlamsal arama
// Bagimli Oldugu Katman: Workspace memory management API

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
type Page = { principal_id: string; project_id: string; rows: Row[]; next_cursor: string | null; create_slots: string[]; search_mode?: "lexical_only" | "hybrid" | "semantic_unavailable" };
type Detail = Row & { text: string; source: string; can_correct: boolean; can_forget: boolean };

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
function parsePage(value: unknown, searching = false): Page {
  if (!isObject(value) || value.ok !== true || !isId(value.principal_id) || !isId(value.project_id) ||
    !Array.isArray(value.rows) || value.rows.length > 20 || !value.rows.every(isRow) ||
    (value.next_cursor !== null && !isId(value.next_cursor))) throw new Error("Geçersiz hafıza listesi.");
  const slots = value.create_slots;
  if (!Array.isArray(slots) || slots.length > 512 || !slots.every(slot =>
    typeof slot === "string" && /^(user|project|rule|decision|experience)\/[A-Za-z0-9_.-]{1,128}$/.test(slot)))
    throw new Error("Geçersiz hafıza izinleri.");
  const mode = value.search_mode;
  if (searching && mode !== "lexical_only" && mode !== "hybrid" && mode !== "semantic_unavailable")
    throw new Error("Geçersiz arama sonucu.");
  if (searching && value.next_cursor !== null) throw new Error("Geçersiz arama sayfası.");
  return { principal_id: value.principal_id, project_id: value.project_id, rows: value.rows, next_cursor: value.next_cursor, create_slots: slots,
    ...(searching ? { search_mode: mode as Page["search_mode"] } : {}) };
}
function parseDetail(value: unknown, project: string, rid: string): Detail {
  if (!isObject(value) || value.ok !== true || value.project_id !== project ||
    !isObject(value.record)) throw new Error("Hafıza kapsamı değişti.");
  const record = value.record;
  const { text, source, can_correct, can_forget } = record;
  if (!isRow(record) || record.record_id !== rid || typeof text !== "string" ||
    text.length > 65536 || typeof source !== "string" || source.length > 2048 ||
    typeof can_correct !== "boolean" || typeof can_forget !== "boolean")
    throw new Error("Geçersiz hafıza kaydı.");
  return { ...record, text, source, can_correct, can_forget };
}

class MemoryDenied extends Error {}

async function query(csrf: string, action: "list" | "detail" | "create" | "correct" | "forget" | "search" | "revoke", body: object, signal: AbortSignal) {
  const response = await fetch("/api/memories/" + action, {
    method: "POST", credentials: "same-origin", cache: "no-store", signal,
    headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
    body: JSON.stringify(body),
  });
  if (response.status === 403) throw new MemoryDenied("Bu işlem için hafıza yetkisi bulunmuyor.");
  if (response.status === 409) throw new Error("Kayıt değişmiş veya mevcut. Listeyi yenileyin.");
  if (!response.ok) throw new Error("İşlem doğrulanamadı. Tekrar denemeden önce listeyi yenileyin.");
  return response.json() as Promise<unknown>;
}

function MemoryReader({ csrf, onPermissionCheck }: { csrf: string; onPermissionCheck?: () => void }) {
  const [cursor, setCursor] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const [page, setPage] = useState<Page | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [slot, setSlot] = useState("");
  const [newText, setNewText] = useState("");
  const [editText, setEditText] = useState("");
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [revoked, setRevoked] = useState(false);
  const [notice, setNotice] = useState("");
  const [kind, setKind] = useState("");
  const [evidence, setEvidence] = useState("");
  const [recordFilter, setRecordFilter] = useState("");
  const [filters, setFilters] = useState<{kind?: string; evidence?: string; record_id?: string}>({});
  const [searchText, setSearchText] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [scope, setScope] = useState<{principal_id: string; project_id: string} | null>(null);

  useEffect(() => {
    const ctl = new AbortController();
    setPage(null); setScope(null); setSelected(null); setDetail(null); setError(""); setLoading(true);
    const searching = searchQuery !== "";
    void query(csrf, searching ? "search" : "list", searching ? { query: searchQuery } :
      { ...filters, ...(cursor === null ? {} : { after: cursor }) }, ctl.signal)
      .then(value => parsePage(value, searching)).then(value => { if (!ctl.signal.aborted) { setPage(value); setScope(value); } })
      .catch(err => { if (!ctl.signal.aborted) { setScope(null); setError(err instanceof Error ? err.message : "Hafıza alınamadı."); if (err instanceof MemoryDenied) onPermissionCheck?.(); } })
      .finally(() => { if (!ctl.signal.aborted) setLoading(false); });
    return () => ctl.abort();
  }, [csrf, cursor, reload, filters, searchQuery, onPermissionCheck]);

  useEffect(() => {
    setDetail(null); setDetailLoading(false); setEditing(false); setEditText("");
    if (!selected || !page) return;
    const ctl = new AbortController();
    setDetailLoading(true); setError("");
    void query(csrf, "detail", { record_id: selected }, ctl.signal)
      .then(value => parseDetail(value, page.project_id, selected))
      .then(value => { if (!ctl.signal.aborted) setDetail(value); })
      .catch(err => { if (!ctl.signal.aborted) { setError(err instanceof Error ? err.message : "Detay alınamadı."); if (err instanceof MemoryDenied) onPermissionCheck?.(); } })
      .finally(() => { if (!ctl.signal.aborted) setDetailLoading(false); });
    return () => ctl.abort();
  }, [csrf, selected, page, onPermissionCheck]);

  const navigate = (next: string | null) => {
    setPage(null); setSelected(null); setDetail(null); setError(""); setLoading(true);
    setCursor(next); setReload(v => v + 1);
  };
  const mutate = async (action: "create" | "correct" | "forget", body: object, confirmation: string) => {
    if (saving || !window.confirm(confirmation)) return;
    const payload = { ...body, confirm: true };
    if (new TextEncoder().encode(JSON.stringify(payload)).length > 16384) {
      setError("Metin bu işlem için fazla uzun."); return;
    }
    setSaving(true); setError(""); setNotice("");
    try {
      const value = await query(csrf, action, payload, new AbortController().signal);
      if (!isObject(value) || value.ok !== true || !isId(value.record_id))
        throw new Error("İşlem sonucu doğrulanamadı.");
      setNewText(""); setSlot(""); setEditText(""); setEditing(false);
      setNotice(action === "forget" ? "Kayıt unutuldu." : "Hafıza kaydedildi.");
      navigate(null);
    } catch (err) {
      if (err instanceof MemoryDenied) { setDetail(null); setEditing(false); setEditText(""); setPage(null); setScope(null); setNewText(""); onPermissionCheck?.(); }
      setError(err instanceof Error ? err.message : "İşlem sonucu bilinmiyor; listeyi yenileyin.");
    } finally {
      setSaving(false);
    }
  };
  const revoke = async () => {
    if (saving) return;
    setSaving(true); setError("");
    try {
      const result = await query(csrf, "revoke", {}, new AbortController().signal);
      if (!isObject(result) || result.ok !== true || result.revoked !== true)
        throw new Error("İzin iptali doğrulanamadı.");
      setRevoked(true); setDetail(null); setPage(null); setScope(null);
      setNewText(""); setEditText(""); onPermissionCheck?.();
    } catch (err) {
      if (err instanceof MemoryDenied) onPermissionCheck?.();
      setError(err instanceof Error ? err.message : "İzin iptali doğrulanamadı.");
    } finally { setSaving(false); }
  };
  if (revoked) return <p role="status">Bu oturumun hafıza erişimi kapatıldı. Kayıtlar silinmedi.</p>;
  return <div className="nova-memory-manager">
    <p>Yalnızca bu oturum için yerel operatörün yetkilendirdiği proje hafızasını inceleyebilirsin. Liste ve içerik erişimi birbirinden ayrıdır.</p>
    <div className="nova-memory-actions">
      <button type="button" disabled={saving} onClick={() => { void revoke(); }}>Hafıza erişimini kapat</button>
    </div>
    <p className="nova-settings-muted">Bu işlem yalnız bu oturumun iznini iptal eder; kayıtlar silinmez. Sohbet ve model otomatik olarak hafızaya erişemez.</p>
    {scope && <div className="nova-memory-add">
      <small>Kullanıcı: {scope.principal_id} · Proje: {scope.project_id}</small>
      <form className="nova-memory-add" onSubmit={event => {
        event.preventDefault();
        if (recordFilter && !ID.test(recordFilter)) { setError("Geçersiz kayıt kimliği."); return; }
        setSearchText(""); setSearchQuery("");
        setFilters({ ...(kind ? { kind } : {}), ...(evidence ? { evidence } : {}),
          ...(recordFilter ? { record_id: recordFilter } : {}) });
        navigate(null);
      }}>
        <label>Tür <select value={kind} onChange={event => setKind(event.target.value)} disabled={saving || loading}>
          <option value="">Tümü</option>{Object.entries(KINDS).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
        </select></label>
        <label>Doğrulama <select value={evidence} onChange={event => setEvidence(event.target.value)} disabled={saving || loading}>
          <option value="">Tümü</option>{Object.entries(EVIDENCE).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
        </select></label>
        <label>Kayıt kimliği <input value={recordFilter} maxLength={128} onChange={event => setRecordFilter(event.target.value)} disabled={saving || loading}/></label>
        <div className="nova-memory-actions"><button type="submit" disabled={saving || loading}>Filtrele</button>
          <button type="button" disabled={saving || loading} onClick={() => {setKind(""); setEvidence(""); setRecordFilter(""); setSearchText(""); setSearchQuery(""); setFilters({}); navigate(null);}}>Temizle</button>
        </div>
      </form>
      <form className="nova-memory-add" onSubmit={event => {
        event.preventDefault();
        const value = searchText.trim();
        if (!value || new TextEncoder().encode(value).length > 1024) { setError("Arama metni geçersiz."); return; }
        setKind(""); setEvidence(""); setRecordFilter(""); setFilters({}); setSearchQuery(value); navigate(null);
      }}>
        <label>İçerikte ara <input value={searchText} maxLength={1024} onChange={event => setSearchText(event.target.value)} disabled={saving || loading}/></label>
        <button type="submit" disabled={saving || loading || !searchText.trim()}>Hafızada ara</button>
        {searchQuery && <button type="button" disabled={saving || loading} onClick={() => {setSearchQuery(""); setSearchText(""); navigate(null);}}>Aramayı kapat</button>}
      </form>
    </div>}
    {loading && <p role="status">Hafıza yükleniyor…</p>}
    {page && <>
      {page.create_slots.length > 0 && <form className="nova-memory-add" onSubmit={event => {
        event.preventDefault();
        void mutate("create", { slot, text: newText }, "Bu metni seçilen hafıza yuvasına kaydetmek istiyor musunuz?");
      }}>
        <label>Hafıza yuvası <select value={slot} onChange={event => setSlot(event.target.value)} required disabled={saving}>
          <option value="">Seçiniz</option>
          {page.create_slots.map(item => <option key={item} value={item}>{KINDS[item.split("/")[0]]} · {item.split("/")[1]}</option>)}
        </select></label>
        <label>Hatırlanacak bilgi <textarea value={newText} onChange={event => setNewText(event.target.value)}
          rows={4} required disabled={saving} /></label>
        <p className="nova-settings-muted">Parola, API anahtarı veya başka gizli bilgiler eklemeyin.</p>
        <button type="submit" disabled={saving || !slot || !newText.trim()}>Hafıza ekle</button>
      </form>}
      {page.search_mode && <p role="status">{page.search_mode === "hybrid" ? "Kelime + anlamsal arama" : page.search_mode === "semantic_unavailable" ? "Anlamsal arama kullanılamıyor; kelime araması" : "Kelime araması"} · En fazla 20 sonuç</p>}
      {page.rows.length === 0 && <p>Bu kapsamda görüntülenebilir kayıt yok.</p>}
      <div className="nova-memory-list">
        {page.rows.map(row => <article className="nova-memory-item" key={row.record_id}>
          <p>{KINDS[row.kind]} · {EVIDENCE[row.evidence]}</p>
          <small style={{overflowWrap:"anywhere"}}>{row.record_id} · Sürüm {row.revision} · {row.updated_at}</small>
          <div className="nova-memory-actions">
            <button type="button" disabled={saving} onClick={() => { setDetail(null); setSelected(selected === row.record_id ? null : row.record_id); }}>
              {selected === row.record_id ? "Detayı kapat" : "Detayı göster"}
            </button>
          </div>
          {selected === row.record_id && detailLoading && <p role="status">İçerik yükleniyor…</p>}
          {selected === row.record_id && detail?.record_id === row.record_id &&
            <div><p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{detail.text}</p>
              <small style={{ overflowWrap: "anywhere" }}>Kaynak: {detail.source} · Sürüm {detail.revision}</small>
              {detail.can_correct && (editing ? <form className="nova-memory-edit" onSubmit={event => {
                event.preventDefault();
                void mutate("correct", { record_id: detail.record_id, revision: detail.revision, text: editText },
                  "Bu hafıza metnini yeni revizyon olarak kaydetmek istiyor musunuz?");
              }}>
                <label>Yeni metin <textarea value={editText} onChange={event => setEditText(event.target.value)} rows={4} required disabled={saving}/></label>
                <button type="submit" disabled={saving || !editText.trim()}>Değişikliği kaydet</button>
                <button type="button" disabled={saving} onClick={() => setEditing(false)}>Vazgeç</button>
              </form> : <button type="button" disabled={saving} onClick={() => { setEditText(detail.text); setEditing(true); }}>Düzenle</button>)}
              {detail.can_forget && <button type="button" disabled={saving} onClick={() =>
                void mutate("forget", { record_id: detail.record_id, revision: detail.revision },
                  "Bu hafıza kaydı silinecek. Unutmak istediğinizden emin misiniz?")}>Unuttur</button>}
            </div>}
        </article>)}
      </div>
    </>}
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert" className="nova-settings-warning">{error}</p>}
    <div className="nova-memory-actions">
      <button type="button" disabled={loading || saving} onClick={() => navigate(null)}>Başa dön / yenile</button>
      {page?.next_cursor && <button type="button" disabled={saving} onClick={() => navigate(page.next_cursor)}>Sonraki sayfa</button>}
    </div>
    <p className="nova-settings-muted">Yazma işlemleri ayrı izin ve onay gerektirir. İçerik araması yalnızca detay izni verilen kayıtları kapsar. Yerel anlamsal arama ayrıca operatör onayı gerektirir.</p>
  </div>;
}

export function MemoryManager({ csrf, onPermissionCheck }: { csrf: string; onPermissionCheck?: () => void }) {
  return <MemoryReader key={csrf} csrf={csrf} onPermissionCheck={onPermissionCheck} />;
}
