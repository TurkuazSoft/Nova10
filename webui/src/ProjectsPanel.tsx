// Dosya Yolu: REPO_ROOT/webui/src/ProjectsPanel.tsx
// Amac: ChatGPT benzeri proje ana sayfasi, kalici sohbetler ve yeni sohbet girisi
// Modul - View React
// Version: 0.3.1-preview
// Aciklama: Kullanici secili dosya kopyalari; otomatik model aktarimi yok.
// Bagimli Oldugu Katman: App | projectApi | PostgreSQL history

import {isLocalClock} from "./localClock";
import { useEffect, useRef, useState } from "react";
import type { Project } from "./projectApi";
import type { ConversationSummary } from "./ChatSidebar";
import type { ProjectAction } from "./ProjectActionDialog";
import {ProjectNotes} from "./ProjectNotes";
import {ProjectFileList} from "./ProjectFiles";
import { NavIcon } from "./NavIcon";
import { ProjectMenuIcon } from "./ProjectMenuIcon";

import { canSendMode, fitsChatMessage, CHAT_MAX_BYTES } from "./chatMode";
import type { ChatMode } from "./chatMode";
type Props = {
  csrf: string;
  filesEnabled: boolean;
  projects: Project[];
  selectedId: string;
  conversations: ConversationSummary[];
  loading: boolean;
  error: string;
  modelReady: boolean;
  reasonSupported: boolean;
  workSupported: boolean;
  sending: boolean;
  onCreate: () => void;
  onSelect: (id: string) => void;
  onNewChat: (id: string, mode?: ChatMode) => void;
  onSubmitPrompt: (id: string, question: string, mode: ChatMode) => boolean;
  onOpenChat: (chat: ConversationSummary) => void;
  onProjectAction: (project: Project, action: ProjectAction) => void;
  onProjectPin: (project: Project) => void;
};

const shortDate = (value: string) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" :
    new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "short" }).format(date);
};

export function ProjectsPanel({ csrf, filesEnabled, projects, selectedId, conversations, loading, error,
  modelReady, reasonSupported, workSupported, sending, onCreate, onSelect, onNewChat, onSubmitPrompt, onOpenChat,
  onProjectAction, onProjectPin }: Props) {
  const [page, setPage] = useState<"chats" | "resources" | "notes">("chats");
  const [mode, setMode] = useState<ChatMode>("Auto");
  const [prompt, setPrompt] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const selected = projects.find((project) => project.id === selectedId);
  const projectChats = conversations.filter((chat) => !chat.archived && chat.project_id === selectedId);

  useEffect(() => {
    setPrompt(""); setPage("chats"); setMode("Auto"); setMenuOpen(false);
  }, [selectedId]);

  useEffect(() => {
    if (!menuOpen) return;
    const close = (event: PointerEvent) => {
      if (event.target instanceof Node && !menuRef.current?.contains(event.target)) setMenuOpen(false);
    };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") setMenuOpen(false); };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", escape);
    };
  }, [menuOpen]);

  const run = (action: ProjectAction) => {
    if (!selected) return;
    setMenuOpen(false);
    onProjectAction(selected, action);
  };

  if (!selected) return <section className="nova-project-home" aria-label="Projeler">
    <div className="nova-project-index">
      <div className="nova-project-index-header">
        <div>
          <h2>Projeler</h2>
          <p>Konuşmalarını ve çalışmalarını ayrı proje alanlarında düzenle.</p>
        </div>
        <button type="button" onClick={onCreate}>＋ Yeni proje</button>
      </div>
      {error && <p className="nova-projects-error" role="alert">{error}</p>}
      {loading && <p role="status">Projeler yükleniyor…</p>}
      {projects.length ? <div className="nova-project-index-grid">
        {projects.map((project) => <button type="button" key={project.id}
          className="nova-project-index-card" onClick={() => onSelect(project.id)}>
          <NavIcon name="Projeler" />
          <strong>{project.name}</strong>
          <small>{conversations.filter((chat) => chat.project_id === project.id && !chat.archived).length} sohbet</small>
        </button>)}
      </div> : !loading && <div className="nova-project-index-empty">
        <NavIcon name="Projeler" />
        <h3>Henüz projen yok</h3>
        <p>Yeni proje oluşturarak başlayabilirsin.</p>
        <button type="button" onClick={onCreate}>Proje oluştur</button>
      </div>}
    </div>
  </section>;

  const submit = () => {
    const text = prompt.trim();
    if (!fitsChatMessage(text) || (!modelReady && !isLocalClock(text,mode)) || sending || !canSendMode(mode, reasonSupported, workSupported)) return;
    if (onSubmitPrompt(selected.id, text, mode)) setPrompt("");
  };

  return <section className="nova-project-home" aria-label={selected.name + " proje ana sayfası"}>
    <div className="nova-project-home-body">
      <div className="nova-project-home-top">
        <div className="nova-project-mode" role="group" aria-label="Proje sohbet türü">
          <button type="button" aria-pressed={mode === "Auto"}
            className={mode === "Auto" ? "active" : ""}
            onClick={() => setMode("Auto")}>Otomatik</button>
          <button type="button" aria-pressed={mode === "Ask"}
            className={mode === "Ask" ? "active" : ""}
            onClick={() => setMode("Ask")}>Sohbet</button>
          <button type="button" aria-pressed={mode === "Reason"}
            className={mode === "Reason" ? "active" : ""}
            disabled={!reasonSupported || sending} title={reasonSupported ? "Desteklenen yerel modelle akıl yürütme" : "Reason için destekleyen model gerekli"} onClick={() => setMode("Reason")}>Reason</button>
          <button type="button" aria-pressed={mode === "Work"}
            className={mode === "Work" ? "active" : ""}
            disabled={!workSupported || sending} title="Plan taslağı; yürütme kapalı" onClick={() => setMode("Work")}>Çalışma</button>
        </div>
      </div>

      <div className="nova-project-home-heading">
        <div className="nova-project-home-title">
          <NavIcon name="Projeler" />
          <h2>{selected.name}</h2>
        </div>
        <div className="nova-project-home-controls">
          <button type="button" className="nova-project-home-share" onClick={() => run("share")}>
            <ProjectMenuIcon name="share" /> Paylaş
          </button>
          <div className="nova-project-home-menu-anchor" ref={menuRef}>
            <button type="button" className="nova-project-home-more"
              aria-expanded={menuOpen} aria-label="Proje menüsü"
              onClick={() => setMenuOpen((v) => !v)}>⋯</button>
            {menuOpen && <div className="nova-project-home-menu" role="menu">
              <button type="button" role="menuitem" onClick={() => run("rename")}>Projeyi yeniden adlandır</button>
              <button type="button" role="menuitem" onClick={() => run("settings")}>Proje ayarları</button>
              <button type="button" role="menuitem" onClick={() => {
                setMenuOpen(false); onProjectPin(selected);
              }}>{selected.pinned ? "Sabitlemeyi kaldır" : "Projeyi sabitle"}</button>
              <button type="button" role="menuitem" className="danger"
                onClick={() => run("delete")}>Projeyi sil</button>
            </div>}
          </div>
        </div>
      </div>
      {selected.description && <p className="nova-project-home-description">{selected.description}</p>}
      {selected.preferred_model && <p className="nova-project-home-description">Model tercihi: {selected.preferred_model}. Model merkezinden açıkça etkinleştir.</p>}

      <form className="nova-project-quick-composer"
        onSubmit={(event) => { event.preventDefault(); submit(); }}>
        <label className="nova-project-sr-only" htmlFor="nova-project-quick-prompt">
          {selected.name} içinde yeni sohbet mesajı
        </label>
        <div className="nova-project-quick-row">
          <button type="button" className="nova-project-quick-plus"
            aria-label="Projede boş sohbet aç"
            title="Projede yeni sohbet aç"
            disabled={sending}
            onClick={() => onNewChat(selected.id, mode)}>＋</button>
          <input id="nova-project-quick-prompt" type="text" value={prompt}
            maxLength={CHAT_MAX_BYTES} disabled={sending}
            onChange={(event) => setPrompt(event.target.value)}
            placeholder={selected.name + " içinde yeni sohbet"} />
          <span className="nova-project-quick-mode">{mode === "Auto" ? "Otomatik" : mode === "Ask" ? "Sohbet" : mode === "Reason" ? "Reason" : "Çalışma"}</span>
          <button type="submit" className="nova-project-quick-send"
            disabled={(!modelReady && !isLocalClock(prompt,mode)) || !fitsChatMessage(prompt) || !canSendMode(mode, reasonSupported, workSupported) || sending}
            aria-label="Projeye mesaj gönder" title={!modelReady && !isLocalClock(prompt,mode) ? "Önce yerel modelin bağlanması gerekiyor" : "Gönder"}>
            ↑
          </button>
        </div>
      </form>
      {error && <p className="nova-projects-error" role="alert">{error}</p>}
      {!!prompt.trim() && !fitsChatMessage(prompt) && <p className="nova-project-quick-status" role="status">Mesaj 4096 UTF-8 bayt sınırını aşıyor. Metni kısalt.</p>}
      {!modelReady && <p className="nova-project-quick-status" role="status">
        {isLocalClock(prompt,mode) ? "Bu saat veya konum sorusu yerel olarak yanıtlanacak; model gerekmez." : "Yerel model hazır değil. Saat ve konum soruları dışında model bağlantısı gerekli."}
      </p>}

      <div className="nova-project-home-tabs" role="tablist" aria-label="Proje içeriği">
        <button type="button" role="tab" aria-selected={page === "chats"}
          className={page === "chats" ? "active" : ""} onClick={() => setPage("chats")}>
          Sohbetler
        </button>
        <button type="button" role="tab" aria-selected={page === "resources"}
          className={page === "resources" ? "active" : ""} onClick={() => setPage("resources")}>
          Kaynaklar
        </button>
        <button type="button" role="tab" aria-selected={page==="notes"} className={page==="notes"?"active":""} onClick={()=>setPage("notes")}>Notlar</button>
      </div>

      <div className="nova-project-home-tab-panel" role="tabpanel">
        {page === "chats" ? projectChats.length ?
          <ul className="nova-project-home-chat-list">
            {projectChats.map((chat) => <li key={chat.id}>
              <button type="button" onClick={() => onOpenChat(chat)} disabled={sending}>
                <span className="nova-project-home-chat-info">
                  <strong>{chat.title}</strong>
                  <small>{chat.mode === "Work" ? "Çalışma planı" : chat.mode === "Auto" ? "Otomatik" : chat.mode === "Reason" ? "Reason" : "Sohbet"}</small>
                </span>
                <time dateTime={chat.updated_at}>{shortDate(chat.updated_at)}</time>
              </button>
            </li>)}
          </ul> : <div className="nova-project-home-empty">
            <p>Bu projede henüz sohbet yok.</p>
            <button type="button" disabled={sending} onClick={() => onNewChat(selected.id, mode)}>
              İlk sohbeti başlat
            </button>
          </div> :
          page==="notes"?<ProjectNotes key={csrf+selected.id} csrf={csrf} projectId={selected.id}/>:filesEnabled?<ProjectFileList key={csrf+selected.id} csrf={csrf} project={selected}/>:
          <p role="status">Proje kaynakları bu oturumda kullanılamıyor.</p>}
      </div>
    </div>
  </section>;
}
