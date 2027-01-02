// Dosya Yolu: REPO_ROOT/webui/src/ChatSidebar.tsx
// Amac: Nova10 sohbet gecmisi, arama, tarihe gore gruplama ve tek tikla acma
// Modul - View TypeScript React
// Version: 0.4.2-preview
// Aciklama: Aktif sabitlenenler ve arsivdeki tum sohbetler eksiksiz listelenir; onayli silme
// Bagimli Oldugu Katman: App | React | already authenticated chat history

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { CHAT_TIME_BUCKETS, timeBucket } from "./chatTime";
import { chatModeLabel } from "./chatMode";
import { NavIcon } from "./NavIcon";
import type { NovaTheme } from "./theme";
import { ProjectMenuIcon } from "./ProjectMenuIcon";
import type { Project } from "./projectApi";
import type { ProjectAction } from "./ProjectActionDialog";
import { managementAllowed } from "./managementAccess";

export type ConversationSummary = {
  id: string;
  mode: "Auto" | "Ask" | "Reason" | "Work";
  title: string;
  updated_at: string;
  pinned: boolean;
  archived: boolean;
  project_id: string | null;
  tags: string[];
  fork_source_id: string | null;
  fork_kind: string;
  fork_start: number;
  fork_count: number;
};

type Props = {
  selected: string;
  csrf: string;
  canAdmin: boolean;
  permissions: string[];
  calendarDue:number;
  ownerMaintenance:boolean;
  entries: ConversationSummary[];
  loading: boolean;
  unavailable: boolean;
  busy: boolean;
  collapsed: boolean;
  mobileOpen: boolean;
  onToggle: () => void;
  onCloseMobile: () => void;
  onNew: () => void;
  onOpen: (conversation: ConversationSummary) => void;
  onRename: (conversation: ConversationSummary, title: string) => Promise<boolean>;
  onTogglePin: (conversation: ConversationSummary) => Promise<void>;
  onArchive: (conversation: ConversationSummary) => Promise<void>;
  onExport: (conversation: ConversationSummary) => Promise<void>;
  onDelete: (conversation: ConversationSummary) => void;
  onMoveToProject: (conversation: ConversationSummary) => void;
  onEditSummary: (conversation: ConversationSummary) => void;
  projects: Project[];
  projectsLoading: boolean;
  projectsError: string;
  selectedProjectId: string;
  onSelectProject: (id: string) => void;
  onNewProject: () => void;
  onNewProjectChat: (id: string) => void;
  onProjectAction: (project: Project, action: ProjectAction) => void;
  onProjectPin: (project: Project) => void;
  onNavigate: (section: "Sohbet" | "Projeler" | "Hafıza" | "Görevler" | "Dosyalar" | "Skills" | "Bilge Görevleri" | "Ayarlar" | "Admin Paneli") => void;
  section: string;
  username: string;
  onProfile: () => void;
  onAppearance: (returnFocus: HTMLButtonElement | null) => void;
  onLogout: () => void;
  theme: NovaTheme;
  onThemeChange: (theme: NovaTheme) => void;
};

const NAV_PERMISSION: Record<string, string> = {
  "Sohbet": "chat.use",
  "Projeler": "projects.view",
  "Hafıza": "memory.view",
  "Görevler": "work.plan",
  "Dosyalar": "files.preview",
  "Skills": "skills.preview",
  "Bilge Görevleri": "bilge.tasks",
  "Ayarlar": "settings.personal",
  "Admin Paneli": "admin.panel.view",
};
const BUCKETS = CHAT_TIME_BUCKETS;
const MENU = [
  { id: "Sohbet", name: "Sohbetler" },
  { id: "Hafıza", name: "Hafıza" },
  { id: "Dosyalar", name: "Dosyalar" },
  { id: "Skills", name: "Beceriler" },
  { id: "Bilge Görevleri", name: "Bilge Görevleri" },
  { id: "Ayarlar", name: "Kullanıcı Ayarları" },
  { id: "Admin Paneli", name: "Yönetim Merkezi" },
  { id: "Görevler", name: "Görevler" },
  { id: "Projeler", name: "Projeler" },
] as const;

export function ChatSidebar({
  selected, csrf, canAdmin, permissions, ownerMaintenance, calendarDue, entries, loading, unavailable, busy, collapsed, mobileOpen,
  onToggle, onCloseMobile, onNew, onOpen, onRename, onTogglePin, onArchive, onExport, onDelete, onMoveToProject, onEditSummary,
  projects, projectsLoading, projectsError, selectedProjectId, onSelectProject, onNewProject,
  onNewProjectChat, onProjectAction, onProjectPin, onNavigate, section, username, onProfile,
  onLogout, theme, onThemeChange, onAppearance,
}: Props) {
  const [search, setSearch] = useState("");
  const [tagFilter,setTagFilter]=useState("");
  const [searchResults, setSearchResults] = useState<{
    conversation_id: string; message_id: number; title: string; mode: "Auto" | "Ask" | "Reason" | "Work";
    project_id: string | null; role: "user" | "assistant"; excerpt: string; created_at: string;
  }[]>([]);
  const [searchError, setSearchError] = useState("");
  const [searchBusy, setSearchBusy] = useState(false);
  const [searched, setSearched] = useState(false);
  const [memoryCandidate, setMemoryCandidate] = useState<{
    conversation_id: string; message_id: number;
  } | null>(null);
  const [memoryDraft, setMemoryDraft] = useState("");
  const [memoryBusy, setMemoryBusy] = useState(false);
  const [memoryNotice, setMemoryNotice] = useState("");
  const [showSearch, setShowSearch] = useState(false);
  const [searchWithinProject, setSearchWithinProject] = useState(true);
  const [showArchived, setShowArchived] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);
  const [menuId, setMenuId] = useState("");
  const [projectSectionOpen, setProjectSectionOpen] = useState(true);
  const [accountOpen, setAccountOpen] = useState(false);
  const accountMenuRef = useRef<HTMLDivElement>(null);
  const accountButtonRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!accountOpen) return;
    const onDismiss = (event: PointerEvent) => {
      if (accountMenuRef.current && !accountMenuRef.current.contains(event.target as Node)) {
        setAccountOpen(false);
      }
    };
    const onEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setAccountOpen(false);
    };
    document.addEventListener("pointerdown", onDismiss);
    document.addEventListener("keydown", onEscape);
    return () => {
      document.removeEventListener("pointerdown", onDismiss);
      document.removeEventListener("keydown", onEscape);
    };
  }, [accountOpen]);
  const [projectMenuOpen, setProjectMenuOpen] = useState(false);
  const [projectSort, setProjectSort] = useState<"latest" | "name">("latest");
  const [projectMenuPage, setProjectMenuPage] = useState<"root" | "layout" | "sort">("root");
  const [showRecentChats, setShowRecentChats] = useState(true);
  const [expandedProjectId, setExpandedProjectId] = useState("");
  const [projectContext, setProjectContext] = useState<{ id: string; left: number; top: number } | null>(null);
  const [renameId, setRenameId] = useState("");
  const [renameDraft, setRenameDraft] = useState("");
  const [editError, setEditError] = useState("");
  useEffect(() => {
    if (!projectMenuOpen && !menuId) return;
    const dismiss = (event: PointerEvent) => {
      if (!(event.target instanceof Element)) return;
      if (!event.target.closest(".nova-projects-option-menu,.nova-sidebar-project-actions")) {
        setProjectMenuOpen(false); setProjectMenuPage("root");
      }
      if (!event.target.closest(".ow-history-menu,.ow-history-more")) setMenuId("");
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") { setProjectMenuOpen(false); setProjectMenuPage("root"); setMenuId(""); }
    };
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("pointerdown", dismiss); document.removeEventListener("keydown", escape); };
  }, [projectMenuOpen, menuId]);
  useEffect(() => {
    if (!projectContext) return;
    const close = (event: PointerEvent) => {
      if (!(event.target as Element).closest(".nova-project-context-menu,.nova-project-folder-more"))
        setProjectContext(null);
    };
    const esc = (event: KeyboardEvent) => {
      if (event.key === "Escape") setProjectContext(null);
    };
    const onScroll = () => setProjectContext(null);
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", esc);
    window.addEventListener("scroll", onScroll, true);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", esc);
      window.removeEventListener("scroll", onScroll, true);
    };
  }, [projectContext]);
  useEffect(() => {
    const onShortcut = (event: KeyboardEvent) => {
      if (section !== "Ayarlar" && section !== "Admin Paneli" && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (collapsed) onToggle();
        setShowSearch(true);
        window.setTimeout(() => searchRef.current?.focus(), 0);
      }
      if (event.key === "Escape" && showSearch) {
        setSearch("");
        setShowSearch(false);
      }
    };
    window.addEventListener("keydown", onShortcut);
    return () => window.removeEventListener("keydown", onShortcut);
  }, [collapsed, showSearch, onToggle, section]);

  const findHistory = async () => {
    const query = search.trim();
    if (query.length < 2 || query.length > 100 || searchBusy) {
      setSearchError("Arama 2–100 karakter olmalı.");
      return;
    }
    setSearchBusy(true); setSearchError(""); setSearchResults([]); setSearched(false);
    try {
      const response = await fetch("/api/conversations/search", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify(selectedProjectId && searchWithinProject ? { query, project_id: selectedProjectId } : { query }),
      });
      if (!response.ok) throw new Error("SEARCH_UNAVAILABLE");
      const raw: unknown = await response.json();
      if (typeof raw !== "object" || raw === null || !("ok" in raw) || raw.ok !== true ||
          !("results" in raw) || !Array.isArray(raw.results) || raw.results.length > 12)
        throw new Error("INVALID_RESULTS");
      const results = raw.results;
      for (const item of results) {
        if (typeof item !== "object" || item === null ||
            !("conversation_id" in item) || typeof item.conversation_id !== "string" ||
            !/^[A-Za-z0-9_-]{32}$/.test(item.conversation_id) ||
            !("message_id" in item) || typeof item.message_id !== "number" || !Number.isSafeInteger(item.message_id) || item.message_id <= 0 ||
            !("excerpt" in item) || typeof item.excerpt !== "string" || item.excerpt.length > 360 ||
            !("title" in item) || typeof item.title !== "string" ||
            !("mode" in item) || !["Auto", "Ask", "Reason", "Work"].includes(String(item.mode)) ||
            !("role" in item) || !["user", "assistant"].includes(String(item.role)) ||
            !("created_at" in item) || typeof item.created_at !== "string")
          throw new Error("INVALID_RESULTS");
      }
      setSearchResults(results);
      setSearched(true);
    } catch {
      setSearchError("Sohbet içeriğinde arama yapılamadı.");
    } finally { setSearchBusy(false); }
  };

  const saveSourcedMemory = async () => {
    if (!memoryCandidate || memoryBusy || !memoryDraft.trim() ||
        memoryDraft.trim().length > 400) return;
    setMemoryBusy(true); setMemoryNotice("");
    try {
      const response = await fetch("/api/memories", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify({
          content: memoryDraft.trim(),
          source_conversation_id: memoryCandidate.conversation_id,
          source_message_id: memoryCandidate.message_id,
        }),
      });
      if (response.status !== 201) throw new Error("MEMORY_NOT_SAVED");
      const value: unknown = await response.json();
      if (typeof value !== "object" || value === null || !("ok" in value) ||
          value.ok !== true || !("memory" in value) ||
          typeof value.memory !== "object" || value.memory === null ||
          !("enabled" in value.memory) || value.memory.enabled !== false) {
        throw new Error("MEMORY_NOT_CONFIRMED");
      }
      setMemoryCandidate(null); setMemoryDraft("");
      setMemoryNotice("Kaynaklı hafıza notu kaydedildi. Model erişimi varsayılan olarak kapalıdır.");
    } catch {
      setMemoryNotice("Not kaydedilemedi. Önceki kayıtlar değiştirilmedi.");
    } finally { setMemoryBusy(false); }
  };

  const filtered = entries.filter((chat) => {
    if (chat.archived !== showArchived || (tagFilter && !chat.tags.includes(tagFilter))) return false;
    const q = search.trim().toLocaleLowerCase("tr-TR");
    return !q || chat.title.toLocaleLowerCase("tr-TR").includes(q) ||
      chat.mode.toLocaleLowerCase("tr-TR").includes(q) || chat.tags.some(tag=>tag.toLocaleLowerCase("tr-TR").includes(q));
  }).sort((a, b) => projectSort === "name" ?
    a.title.localeCompare(b.title, "tr") : b.updated_at.localeCompare(a.updated_at));
  const grouped = [
    { title: "Sabitlenenler", entries: filtered.filter((chat) => chat.pinned && !chat.archived) },
    ...BUCKETS.map((title) => ({
      title, entries: filtered.filter((chat) => (showArchived || !chat.pinned) && timeBucket(chat.updated_at) === title),
    })),
  ].filter((group) => group.entries.length > 0);

  return (
    <>
      {mobileOpen && <button className="ow-sidebar-scrim" type="button"
        aria-label="Menüyü kapat" onClick={onCloseMobile} />}
      <aside className={`ow-sidebar${collapsed ? " is-collapsed" : ""}${mobileOpen ? " mobile-open" : ""}`}
        aria-label="Nova10 sohbet ve çalışma menüsü">
        <div className="ow-sidebar-top">
          <button className="ow-brand" type="button" title="Yeni sohbet" onClick={() => { onNew(); onCloseMobile(); }}>
            <span className="ow-brand-symbol" aria-hidden="true"><img src="/assets/nova10.svg" alt="" /></span>
            {!collapsed && <strong>nova<span>10</span></strong>}
          </button>
          <div className="ow-sidebar-top-controls">
            <button type="button" className="ow-icon-button ow-header-search"
              aria-label="Sohbetlerde ara" aria-expanded={showSearch}
              title="Sohbetlerde ara · Ctrl+K"
              onClick={() => { if (collapsed) onToggle(); setShowSearch((old) => !old); }}>
              <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor"
                strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
                <circle cx="10.5" cy="10.5" r="6.3" /><path d="m15.2 15.2 4.6 4.6" />
              </svg>
            </button>
            <button type="button" className="ow-icon-button ow-collapse"
              aria-label={collapsed ? "Kenar çubuğunu aç" : "Kenar çubuğunu daralt"}
              title={collapsed ? "Kenar çubuğunu aç" : "Kenar çubuğunu daralt"}
              onClick={onToggle}>☷</button>
          </div>
        </div>
        <div className="ow-sidebar-actions">
          <button type="button" className="ow-new-chat" onClick={() => { onNew(); onCloseMobile(); }}
            disabled={busy} title="Yeni sohbet">
            <span aria-hidden="true">＋</span>{!collapsed && "Yeni sohbet"}
          </button>
          {!collapsed && showSearch && <div className="nova-history-search">
            <form onSubmit={(event) => { event.preventDefault(); void findHistory(); }}>
              <input ref={searchRef} type="search" className="ow-sidebar-search"
                value={search} maxLength={100}
                onChange={(event) => { setSearch(event.target.value); setSearchResults([]); setSearchError(""); setSearched(false); }}
                placeholder="Geçmiş sohbetleri ara…" aria-label="Sohbet geçmişinde ara" />
              <button type="submit" disabled={searchBusy || search.trim().length < 2}
                title="Mesaj içeriklerinde ara">{searchBusy ? "…" : "Ara"}</button>
            </form>
            {selectedProjectId && <label className="nova-history-search-scope">
              <input type="checkbox" checked={searchWithinProject}
                onChange={(event) => { setSearchWithinProject(event.target.checked); setSearchResults([]); setSearched(false); }} />
              Yalnızca seçili projede ara
            </label>}
            {searchError && <p role="alert" className="nova-history-search-error">{searchError}</p>}
            {searched && searchResults.length === 0 && <p className="nova-history-search-empty">Eşleşen mesaj bulunamadı.</p>}
            {searchResults.length > 0 && <div className="nova-history-search-results" aria-label="Mesaj arama sonuçları">
              {searchResults.map((result, index) => (
                <div className="nova-history-search-result" key={result.conversation_id + ":" + result.message_id + ":" + index}>
                  <button type="button" disabled={busy} onClick={() => {
                    const chat = entries.find((item) => item.id === result.conversation_id);
                    if (chat) { onOpen(chat); onCloseMobile(); }
                    else setSearchError("Sohbet listesi güncel değil. Sayfayı yenile.");
                  }}>
                    <strong>{result.title}</strong>
                    <span>{result.excerpt}</span>
                    <small>{result.role === "user" ? "Kullanıcı mesajı" : "Nova10 yanıtı"}</small>
                  </button>
                  {permissions.includes("memory.write") && <button type="button" className="nova-history-memory-add" disabled={memoryBusy}
                    onClick={() => {
                      setMemoryCandidate({
                        conversation_id: result.conversation_id, message_id: result.message_id,
                      });
                      setMemoryDraft(result.excerpt.slice(0, 400));
                      setMemoryNotice("");
                    }}>Hafızaya not al</button>}
                </div>
              ))}
            </div>}
            {memoryCandidate && <form className="nova-sourced-memory-form" onSubmit={(event) => {
              event.preventDefault(); void saveSourcedMemory();
            }}>
              <label htmlFor="nova-sourced-memory-text">Kaynaklı hafıza notu (onay gerekli)</label>
              <textarea id="nova-sourced-memory-text" rows={3} maxLength={400}
                value={memoryDraft} disabled={memoryBusy}
                onChange={(event) => setMemoryDraft(event.target.value)} />
              <small>Not başlangıçta pasif olacak; Ayarlar → Hafıza bölümünde etkinleştirebilirsin.</small>
              <div>
                <button type="button" disabled={memoryBusy}
                  onClick={() => { setMemoryCandidate(null); setMemoryDraft(""); }}>Vazgeç</button>
                <button type="submit" disabled={memoryBusy || !memoryDraft.trim()}>
                  {memoryBusy ? "Kaydediliyor…" : "Kaydet"}
                </button>
              </div>
            </form>}
            {memoryNotice && <p role="status" className="nova-history-memory-notice">{memoryNotice}</p>}
          </div>}
        </div>
        <div className="ow-sidebar-scroll">
          <nav className="ow-sidebar-nav" aria-label="Nova10 bölümleri">
            {MENU.filter((item) => (collapsed || item.id !== "Projeler") &&
              (item.id === "Admin Paneli" ? managementAllowed(canAdmin,permissions,ownerMaintenance) : (permissions.includes(NAV_PERMISSION[item.id])||(item.id==="Görevler"&&permissions.includes("calendar.local"))))).map((item) =>
              <button type="button" key={item.id}
                className={section === item.id ? "ow-nav-link active" : "ow-nav-link"}
                onClick={() => { onNavigate(item.id); onCloseMobile(); }}
                title={item.name} aria-current={section === item.id ? "page" : undefined}
                aria-description={item.id==="Görevler"&&calendarDue>0?`Son kontrolde zamanı gelen ${calendarDue} hatırlatma`:undefined}>
                <span className="ow-nav-glyph" aria-hidden="true"><NavIcon name={item.id} /></span>
                {!collapsed && item.name}
                {item.id==="Görevler"&&calendarDue>0&&<span className="nova-calendar-badge" aria-hidden="true">{calendarDue}</span>}
              </button>,
            )}
          </nav>
          {!collapsed && <section className="nova-sidebar-projects" aria-label="Projeler">
            <div className="nova-sidebar-project-heading">
              <button type="button" className="nova-project-section-toggle"
                aria-expanded={projectSectionOpen} onClick={() => setProjectSectionOpen((old) => !old)}>
                Projeler <span aria-hidden="true">{projectSectionOpen ? "⌄" : "›"}</span>
              </button>
              <div className="nova-sidebar-project-actions">
                <button type="button" aria-label="Proje seçenekleri"
                  title="Proje seçenekleri" aria-expanded={projectMenuOpen}
                  onClick={() => { setProjectMenuOpen((old) => !old); setProjectMenuPage("root"); }}>⋯</button>
                <button type="button" aria-label="Yeni proje oluştur" title="Yeni proje oluştur"
                  onClick={onNewProject}>＋</button>
              </div>
            </div>
            {projectMenuOpen && <div className="nova-projects-option-menu">
              {projectMenuPage !== "root" && <button type="button" onClick={() => setProjectMenuPage("root")}>‹ Geri</button>}
              {projectMenuPage === "root" ? <>
                <button type="button" onClick={() => setProjectMenuPage("layout")}>
                  Kenar çubuğunu düzenle <span aria-hidden="true">›</span>
                </button>
                <button type="button" onClick={() => setProjectMenuPage("sort")}>
                  Sohbetleri sıralama ölçütü <span aria-hidden="true">›</span>
                </button>
                <button type="button" onClick={() => {
                  setProjectMenuOpen(false); onSelectProject("");
                }}>Tüm projeleri görüntüle</button>
              </> : projectMenuPage === "layout" ? <>
                <p>Kenar çubuğu</p>
                <button type="button" aria-pressed={showRecentChats} onClick={() => setShowRecentChats((old) => !old)}>
                  {showRecentChats ? "✓ " : ""}Son sohbetleri göster
                </button>
              </> : <>
                <p>Proje ve sohbet sırası</p>
                <button type="button" aria-pressed={projectSort === "latest"} onClick={() => {
                  setProjectSort("latest"); setProjectMenuOpen(false); setProjectMenuPage("root");
                }}>{projectSort === "latest" ? "✓ " : ""}En son güncellenen</button>
                <button type="button" aria-pressed={projectSort === "name"} onClick={() => {
                  setProjectSort("name"); setProjectMenuOpen(false); setProjectMenuPage("root");
                }}>{projectSort === "name" ? "✓ " : ""}Ada göre</button>
              </>}
            </div>}
            {projectSectionOpen && <div className="nova-sidebar-project-list">
              {projectsLoading && <p className="ow-sidebar-empty">Projeler yükleniyor…</p>}
              {projectsError && <p className="nova-sidebar-project-error" role="status">{projectsError}</p>}
              {[...projects].sort((a, b) => Number(b.pinned) - Number(a.pinned) ||
                (projectSort === "name" ? a.name.localeCompare(b.name, "tr") :
                  b.updated_at.localeCompare(a.updated_at))).map((project) => {
                const expanded = expandedProjectId === project.id;
                const chats = entries.filter((chat) => chat.project_id === project.id && !chat.archived);
                return <div className="nova-project-folder" key={project.id}>
                  <div className={selectedProjectId === project.id ? "nova-project-folder-row active" : "nova-project-folder-row"}>
                    <button type="button" className="nova-project-folder-link"
                      aria-expanded={expanded}
                      onClick={() => {
                        setExpandedProjectId(expanded ? "" : project.id);
                        onSelectProject(project.id); onCloseMobile();
                      }} title={project.name}>
                      <NavIcon name="Projeler" /><span>{project.name}</span>
                    </button>
                    <button type="button" className="nova-project-folder-more"
                      aria-label={project.name + " menüsü"} title="Proje seçenekleri"
                      aria-expanded={projectContext?.id === project.id}
                      onClick={(event) => {
                        const rect = event.currentTarget.getBoundingClientRect();
                        setProjectContext((current) => current?.id === project.id ? null : {
                          id: project.id,
                          left: Math.max(8, Math.min(window.innerWidth - 227, rect.right + 8)),
                          top: Math.max(8, Math.min(window.innerHeight - 315, rect.top - 8)),
                        });
                      }}>⋯</button>
                    <button type="button" className="nova-project-folder-home"
                      aria-label={project.name + " proje ana sayfasını aç"}
                      title="Proje ana sayfası"
                      onClick={() => { setExpandedProjectId(project.id); onSelectProject(project.id); onCloseMobile(); }}>
                      <ProjectMenuIcon name="compose" />
                    </button>
                  </div>
                  {expanded && <div className="nova-project-folder-chats">
                    {chats.length === 0 ? <span className="nova-project-folder-empty">Henüz sohbet yok</span> :
                      chats.map((chat) => <button key={chat.id} type="button"
                        className={selected === chat.id ? "nova-project-chat active" : "nova-project-chat"}
                        onClick={() => { onOpen(chat); onCloseMobile(); }} title={chat.title}
                        disabled={busy}><span aria-hidden="true">◇</span><span>{chat.title}</span></button>)}
                  </div>}
                </div>;
              })}
              {!projectsLoading && !projects.length && !projectsError &&
                <button type="button" className="nova-project-first"
                  onClick={onNewProject}>＋ İlk projeni oluştur</button>}
            </div>}
          </section>}
          {!collapsed && showRecentChats && <section className="ow-conversations" aria-label="Geçmiş sohbetler">
            <div className="ow-section-heading">SON SOHBETLER <span>{entries.filter((x) => !x.archived).length}</span></div>
            <button type="button" className="ow-archive-filter" onClick={() => setShowArchived((x) => !x)}>
              {showArchived ? "← Aktif sohbetler" : "▤ Arşivlenmiş sohbetler"}
            </button>
            {!!entries.some(c=>c.tags.length) && <label className="nova-chat-tag-filter">Etiket<select aria-label="Etiket filtrele" value={tagFilter} onChange={e=>setTagFilter(e.target.value)}><option value="">Tümü</option>{[...new Set(entries.flatMap(c=>c.tags))].sort().map(t=><option key={t} value={t}>{t}</option>)}</select></label>}
            {tagFilter && <button type="button" className="ow-archive-filter" onClick={()=>setTagFilter("")}>Etiket filtresini kaldır</button>}
            {loading && <p className="ow-sidebar-empty">Geçmiş yükleniyor…</p>}
            {unavailable && <p role="status" className="ow-sidebar-empty">Sohbet geçmişine erişilemiyor.</p>}
            {!loading && !unavailable && filtered.length === 0 && !search.trim() &&
              <p className="ow-sidebar-empty">{showArchived ? "Arşiv boş." : "Henüz sohbet yok. Yeni sohbet başlat."}</p>}
            {!loading && !unavailable && !!search.trim() && filtered.length === 0 &&
              <p className="ow-sidebar-empty">Bu aramayla eşleşen sohbet yok.</p>}
            {grouped.map((group) => <div className="ow-conversation-group" key={group.title}>
              <div className="ow-conversation-date">{group.title}</div>
              {group.entries.map((chat) => <div key={chat.id} className="ow-history-wrap">
                {renameId === chat.id ? (
                  <form className="ow-rename-form" onSubmit={(event) => {
                    event.preventDefault();
                    void onRename(chat, renameDraft).then((ok) => {
                      if (ok) { setRenameId(""); setMenuId(""); setEditError(""); }
                      else setEditError("Başlık kaydedilemedi.");
                    });
                  }}>
                    <input value={renameDraft} maxLength={120} autoFocus
                      onChange={(event) => setRenameDraft(event.target.value)}
                      aria-label="Yeni sohbet başlığı" />
                    <button type="submit" disabled={!renameDraft.trim()} aria-label="Başlığı kaydet">✓</button>
                    <button type="button" onClick={() => { setRenameId(""); setEditError(""); }}
                      aria-label="Vazgeç">×</button>
                    {editError && <small role="alert">{editError}</small>}
                  </form>
                ) : (
                  <div className="ow-history-row">
                    <button type="button"
                      className={selected === chat.id ? "ow-history-item selected" : "ow-history-item"}
                      aria-current={selected === chat.id ? "page" : undefined}
                      disabled={busy} title={chat.title}
                      onClick={() => { onOpen(chat); onCloseMobile(); }}>
                      <span className="ow-history-glyph" aria-hidden="true">{chat.pinned ? "✦" : "◇"}</span>
                      <span className="ow-history-title">{chat.title}{chat.tags.length>0 && <small className="nova-chat-tags">{chat.tags.join(" · ")}</small>}</span>
                      {chat.mode !== "Ask" && <span className="ow-history-mode">{chatModeLabel(chat.mode)}</span>}
                    </button>
                    <button type="button" className="ow-history-more"
                      title="Sohbet seçenekleri" aria-label={chat.title + " seçenekleri"}
                      aria-expanded={menuId === chat.id}
                      disabled={busy} onClick={() => setMenuId((value) => value === chat.id ? "" : chat.id)}>⋯</button>
                  </div>
                )}
                {menuId === chat.id && renameId !== chat.id && (
                  <div className="ow-history-menu">
                    <button type="button" onClick={() => {
                      setRenameId(chat.id); setRenameDraft(chat.title); setEditError(""); setMenuId("");
                    }}>✎ Yeniden adlandır</button>
                    <button type="button" onClick={() => {
                      setMenuId(""); void onTogglePin(chat);
                    }}>{chat.pinned ? "Sabitlemeyi kaldır" : "✦ Sabitle"}</button>
                    <button type="button" onClick={() => { setMenuId(""); void onArchive(chat); }}>
                      {chat.archived ? "↶ Arşivden çıkar" : "▤ Arşivle"}
                    </button>
                    <button type="button" onClick={() => { setMenuId(""); onMoveToProject(chat); }}>
                      ▣ Projeye taşı
                    </button>
                    <button type="button" onClick={() => { setMenuId(""); onEditSummary(chat); }}>
                      ✎ Sohbet özetini düzenle
                    </button>
                    <button type="button" className="ow-history-delete" onClick={() => { setMenuId(""); onDelete(chat); }}>
                      Sohbeti sil
                    </button>
                    <button type="button" onClick={() => { setMenuId(""); void onExport(chat); }}>
                      ↓ JSON dışa aktar
                    </button>
                  </div>
                )}
              </div>)}
            </div>)}
          </section>}

        </div>
        <div className="ow-account-area" ref={accountMenuRef}>
          {accountOpen && <div className="ow-account-popover" role="menu" aria-label="Hesap menüsü">
            <div className="ow-account-popover-heading"><strong>{username}</strong><small>Yerel Nova10 hesabı</small></div>
            <button type="button" role="menuitem" disabled={!permissions.includes("settings.personal")} onClick={() => {
              setAccountOpen(false); onProfile(); onCloseMobile();
            }}>Profil</button>
            <button type="button" role="menuitem" disabled={!permissions.includes("settings.personal")} onClick={() => {
              setAccountOpen(false); onNavigate("Ayarlar"); onCloseMobile();
            }}>Ayarlar</button>
            <button type="button" role="menuitem" onClick={() => {
              setAccountOpen(false); onAppearance(accountButtonRef.current);
            }}>Tema ve Görünüm</button>
            <button type="button" role="menuitem" onClick={() => {
              onThemeChange(theme === "dark" ? "light" : "dark");
            }}>{theme === "dark" ? "☼ Açık tema" : "☾ Koyu tema"}</button>
            <div className="ow-account-popover-divider" />
            <button type="button" role="menuitem" className="ow-account-signout" onClick={() => {
              setAccountOpen(false); onLogout();
            }}>Oturumu kapat</button>
          </div>}
          <button type="button" className="ow-sidebar-account ow-sidebar-profile" ref={accountButtonRef}
            onClick={() => { if (collapsed) onToggle(); setAccountOpen((old) => !old); }}
            title="Hesap menüsünü aç" aria-haspopup="menu" aria-expanded={accountOpen}>
            <span className="ow-avatar">{username.slice(0, 1).toLocaleUpperCase("tr-TR")}</span>
            {!collapsed && <div><strong>{username}</strong><small>Profil ve ayarlar</small></div>}
            {!collapsed && <span aria-hidden="true" className="ow-sidebar-profile-arrow">›</span>}
          </button>
        </div>
      </aside>
      {projectContext && (() => {
        const project = projects.find((item) => item.id === projectContext.id);
        if (!project) return null;
        const action = (kind: ProjectAction) => {
          setProjectContext(null); onProjectAction(project, kind);
        };
        return createPortal(<div role="menu" aria-label={project.name + " proje seçenekleri"}
          className="nova-project-context-menu"
          style={{ left: projectContext.left, top: projectContext.top }}>
          <button type="button" role="menuitem" onClick={() => action("share")}>
            <span aria-hidden="true"><ProjectMenuIcon name="share" /></span>Projeyi paylaş</button>
          <button type="button" role="menuitem" onClick={() => action("rename")}>
            <span aria-hidden="true"><ProjectMenuIcon name="rename" /></span>Projeyi yeniden adlandır</button>
          <button type="button" role="menuitem" onClick={() => action("settings")}>
            <span aria-hidden="true"><ProjectMenuIcon name="settings" /></span>Proje ayarları</button>
          <button type="button" role="menuitem" onClick={() => {
            setProjectContext(null); onSelectProject(project.id); onCloseMobile();
          }}><span aria-hidden="true"><ProjectMenuIcon name="home" /></span>Proje ana sayfası</button>
          <div className="nova-project-context-divider" />
          <button type="button" role="menuitem" onClick={() => {
            setProjectContext(null); onProjectPin(project);
          }}><span aria-hidden="true"><ProjectMenuIcon name="pin" /></span>
            {project.pinned ? "Sabitlemeyi kaldır" : "Projeyi sabitle"}</button>
          <div className="nova-project-context-divider" />
          <button type="button" role="menuitem" className="nova-project-context-danger"
            onClick={() => action("delete")}>
            <span aria-hidden="true"><ProjectMenuIcon name="trash" /></span>Projeyi sil</button>
        </div>, document.body);
      })()}
    </>
  );
}
