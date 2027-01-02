// Dosya Yolu: REPO_ROOT/webui/src/App.tsx
// Amac: Nova10'in ilk gercek React Workspace arayuz kabugu
// Modul - View TypeScript React
// Version: 0.3.0-preview
// Aciklama: yerel veritabanı sohbetleri, Ask/Reason/Work ve Nova10 acik/koyu tema; OWNER cagrisi yapmaz
// Bagimli Oldugu Katman: View

import { calendarNoticeCount } from "./calendarNotice";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChatNotePicker,parseNoteRefs } from "./ProjectNotes";
import type { NoteMeta, NoteRef } from "./ProjectNotes";
import { ChatFilePicker, parseFileRefs } from "./ChatFilePicker";
import { KnowledgeLookup } from "./KnowledgeLookup";
import type { KnowledgeSelection } from "./KnowledgeLookup";
import type { FileRef } from "./ChatFilePicker";
import type { Resource } from "./ProjectFiles";
import type {IntakeOcrTransfer} from "./intakeOcr";
import { PromptLibrary } from "./PromptLibrary";
import { WebResearch } from "./WebResearch";
import { LocalModelSelection } from "./LocalModelSelection";
import { ProjectsPanel } from "./ProjectsPanel";
import { ProjectCreateDialog } from "./ProjectCreateDialog";
import { ProjectActionDialog } from "./ProjectActionDialog";
import { ChatSummaryDialog } from "./ChatSummaryDialog";
import type { ProjectAction } from "./ProjectActionDialog";
import { createProject, readProjects, patchProject, deleteProject } from "./projectApi";
import type { Project } from "./projectApi";
import { LocalLogin } from "./LocalLogin";
import { consumeRecoveryLink, redactRecoveryFragment } from "./RecoveryLink";
import { startDesktopHandoff } from "./DesktopHandoff";
import { ChatSidebar } from "./ChatSidebar";
import {FilesPanel} from "./ProjectFiles";
import { SkillsPanel } from "./SkillsPanel";
import {CalendarPanel} from "./CalendarPanel";
import { TasksPanel } from "./TasksPanel";
import { MemoryManager } from "./MemoryManager";
import { AdminPanel } from "./AdminPanel";
import { ManagementDialog } from "./ManagementDialog";
import { StudioPanel, useStudioLayout } from "./StudioPanel";
import { studioSources } from "./studioSources";
import { BilgeTasks } from "./BilgeTasks";
import { managementAllowed } from "./managementAccess";
import type { ManagementTab } from "./managementAccess";
import { RichMessage } from "./RichMessage";
import { parseKnowledgeCitation, type KnowledgeCitation } from "./knowledgeCitation";
import { parseCompletionStatus, type CompletionStatus } from "./completionStatus";
import { SettingsCenter, DEFAULT_PREFERENCES, isPreferences } from "./SettingsCenter";
import type { SettingsTab, UserPreferences } from "./SettingsCenter";
import { AppearanceDialog } from "./AppearanceSettings";
import { useAppearance } from "./useAppearance";
import type { AppearanceControls } from "./useAppearance";
import {isLocalClock,LOCAL_CONTEXT_MODEL} from "./localClock";
import { canSendMode, fitsChatMessage, CHAT_MAX_BYTES, chatModeLabel } from "./chatMode";

type Section = "Sohbet" | "Projeler" | "Hafıza" | "Görevler" | "Dosyalar" | "Skills" | "Bilge Görevleri" | "Ayarlar" | "Admin Paneli";
type WorkTab = "Durum" | "Plan" | "Aktivite";
type ConversationMode = "Auto" | "Ask" | "Reason" | "Work";
type ChatMessage = { role: "user" | "assistant"; content: string; mode: ConversationMode; autoSelected?: boolean; fileRefs?: FileRef[]; noteRefs?: NoteRef[]; knowledgeCitation?: KnowledgeCitation; completionStatus?: CompletionStatus };
type GenerationOptions = { temperature?: number; top_p?: number; num_predict?: number };
const EMPTY_GENERATION = {temperature:"",top_p:"",num_predict:""};

function parseGenerationOptions(input: typeof EMPTY_GENERATION): GenerationOptions | null {
  const result: GenerationOptions = {};
  for (const key of ["temperature","top_p","num_predict"] as const) {
    const raw=input[key].trim().replace(",",".");
    if(!raw) continue;
    if(!/^\d+(?:\.\d+)?$/.test(raw)) return null;
    const number=Number(raw);
    if(!Number.isFinite(number) || (key==="temperature" ? number<0||number>1.5 : key==="top_p" ? number<.05||number>1 : !Number.isInteger(number)||number<128||number>2048)) return null;
    result[key]=number;
  }
  return result;
}
type LocalModelsState = "loading" | "ready" | "inactive" | "unavailable";
type StoredConversation = { id: string; mode: ConversationMode; title: string; updated_at: string; pinned: boolean; archived: boolean; project_id: string | null; tags: string[]; fork_source_id: string | null; fork_kind: string; fork_start: number; fork_count: number };
const CHAT_ID = /^[A-Za-z0-9_-]{32}$/;

const suggestions = [
  { title: "Bir konuyu açıkla", symbol: "◇", prompt: "Yapay zekâ modellerinin nasıl çalıştığını basitçe açıklar mısın?" },
  { title: "Kod yardımcısı", symbol: "⌘", prompt: "Python'da basit bir dosya okuma örneği verir misin?" },
  { title: "Fikir üret", symbol: "◉", prompt: "Yaratıcı bir kişisel proje fikri önerir misin?" },
] as const;

function DraftContent({ content }: { content: string }) {
  try {
    const plan = JSON.parse(content);
    if (!plan || typeof plan.objective !== "string" || !Array.isArray(plan.steps)
        || !Array.isArray(plan.prerequisites) || !plan.steps.length || plan.steps.length > 8
        || plan.steps.some((step: any) => !step || typeof step.action !== "string" || typeof step.proposed_capability !== "string")
        || plan.prerequisites.some((item: unknown) => typeof item !== "string")) throw new Error("INVALID_DRAFT");
    return <div className="work-draft"><p><strong>Amaç:</strong> {plan.objective}</p>
      <h4>Önerilen adımlar</h4><ol>{plan.steps.map((step: {action:string;proposed_capability:string}, index: number) =>
        <li key={index}>{step.action}<br/><small>Önerilen yetenek: {step.proposed_capability}</small></li>)}</ol>
      <h4>Ön koşullar</h4>{plan.prerequisites.length ? <ul>{plan.prerequisites.map((item: string,index: number) => <li key={index}>{item}</li>)}</ul> : <p>Belirtilmedi.</p>}
      <p className="work-plan-warning">Taslak · çalıştırılmadı, onaylanmadı; hiçbir araç yetkisi verilmedi.</p></div>;
  } catch {
    return <p>Eski veya doğrulanmamış plan kaydı (yürütülemez): {content}</p>;
  }
}
function WorkPanel({ selected, onSelect, modelReady, latestWorkPlan, onRevise, busy }: { selected: WorkTab; onSelect: (tab: WorkTab) => void; modelReady: boolean; latestWorkPlan: string; onRevise: () => void; busy: boolean }) {
  return (
    <section className="work-panel" aria-label="İş paneli">
      <div className="work-heading"><div><h2>İş Paneli</h2><p>Workspace görünümü</p></div><span className="panel-icon" aria-hidden="true">◫</span></div>
      <div className="tablist" role="tablist" aria-label="İş paneli sekmeleri">
        {(["Durum", "Plan", "Aktivite"] as const).map((tab) => (
          <button
            id={`tab-${tab}`}
            key={tab}
            type="button"
            role="tab"
            aria-selected={selected === tab}
            aria-controls="work-tab-panel"
            className={selected === tab ? "work-tab is-active" : "work-tab"}
            onClick={() => onSelect(tab)}
          >{tab}</button>
        ))}
      </div>
      <div role="tabpanel" id="work-tab-panel" aria-labelledby={`tab-${selected}`} className="work-tab-content">
        {selected === "Durum" ? (
          <>
            <div className="panel-card">
              <h3>BAĞLANTI DURUMU</h3>
              <StatusRow text="OWNER WebSession yetkisi henüz bağlı değil" />
              <StatusRow text={modelReady ? "Yerel Ollama modelleri bağlı" : "Yerel model bekleniyor"} />
              <StatusRow text="Proje ve sohbet kayıtları bağlı; görev yürütme kapalı" />
            </div>
            <div className="panel-card"><h3>GÖREVLER</h3><p>Bu plan taslağı Run veya Goal oluşturmaz. Yürütme ve yetkilendirme ayrı bir aşamadır.</p></div>
            <div className="safe-note"><span aria-hidden="true">◇</span> <span>Kaydedilen plan taslağı<br /><small>Bu ekran komut çalıştırmaz.</small></span></div>
          </>
        ) : selected === "Plan" ? (
          <div className="panel-card"><h3>WORK · PLAN TASLAĞI</h3>{latestWorkPlan ?
            <><DraftContent content={latestWorkPlan}/><button type="button" disabled={busy || !modelReady} onClick={onRevise}>Revizyon iste</button>
              <small className="work-plan-warning">Sadece öneri · hiçbir görev çalıştırılmadı veya dosya değiştirilmedi.</small></> :
            <p>Bu kayıt için tamamlanmış bir plan taslağı yok.</p>}</div>
        ) : (
          <div className="panel-card"><h3>AKTİVİTE</h3><p>Taslak oluşturma ve revizyonlar sohbet kaydında görünür. Yürütme etkinliği bu aşamada gösterilmez.</p></div>
        )}
      </div>
    </section>
  );
}

function StatusRow({ text }: { text: string }) {
  return <div className="status-row"><span className="status-dot" aria-hidden="true" />{text}</div>;
}

function Composer({ csrf, projectId, filesEnabled, researchEnabled, draft, onDraft, mode, onMode, model, models, modelState, busy, onSend, onSelectModel, onRetryModels, canOpenModelCenter, reasonSupported, workSupported, permissions, onModelActivated, onOpenModelCatalog, onOpenModelEngine, landing = false }: {
  csrf: string;
  projectId: string;
  filesEnabled: boolean;
  researchEnabled: boolean;
  draft: string;
  onDraft: (text: string) => void;
  mode: ConversationMode;
  onMode: (mode: ConversationMode) => void;
  model: string;
  models: string[];
  modelState: LocalModelsState;
  busy: boolean;
  onSend: (files: Resource[], notes: NoteMeta[], generation?: GenerationOptions, knowledge?: KnowledgeSelection) => void;
  onSelectModel: (name: string) => void;
  onRetryModels: () => void;
  canOpenModelCenter: boolean;
  permissions: string[];
  onModelActivated: () => void;
  onOpenModelCatalog: () => void;
  onOpenModelEngine: () => void;
  reasonSupported: boolean;
  workSupported: boolean;
  landing?: boolean;
}) {
  const [modelPanelOpen,setModelPanelOpen]=useState(false);
  const [selectedFiles,setSelectedFiles]=useState<Resource[]>([]);
  const [selectedNotes,setSelectedNotes]=useState<NoteMeta[]>([]);
  const [knowledge,setKnowledge]=useState<{selection:KnowledgeSelection;label:string}|null>(null);
  const canAttach=!!projectId && filesEnabled && mode!=="Work" && model!=="FIXTURE - AI modeli değil";
  const fixture = model === "FIXTURE - AI modeli değil";
  const canSelectKnowledge=permissions.includes("knowledge.lookup")&&modelState==="ready"&&!!model&&!fixture&&mode!=="Work"&&!busy;
  const [generationInput,setGenerationInput]=useState(EMPTY_GENERATION);
  const canCustomize=modelState==="ready" && !!model && !fixture && mode!=="Work";
  const generation=canCustomize?parseGenerationOptions(generationInput):{};
  const submit=()=>{
    if(generation===null) return;
    onSend(canAttach&&!knowledge?selectedFiles:[],canAttach&&!knowledge?selectedNotes:[],Object.keys(generation).length?generation:undefined,knowledge?.selection);
    setKnowledge(null);
    setSelectedFiles([]);setSelectedNotes([]);setGenerationInput(EMPTY_GENERATION);
  };
  const clockReady=!fixture && !knowledge && isLocalClock(draft,mode) && !selectedFiles.length && !selectedNotes.length && generation!==null && !Object.keys(generation).length;
  const canSend = generation!==null && !busy && (clockReady || (modelState === "ready" && model !== "")) && fitsChatMessage(draft) && canSendMode(mode, reasonSupported, workSupported);
  const tooLong = !!draft.trim() && !fitsChatMessage(draft);
  return (
    <div className={landing ? "composer-wrap nova-home-composer" : "composer-wrap"}>
      <form className="composer-card" onSubmit={(event) => { event.preventDefault(); if (canSend) submit(); }}>
        <label className="sr-only" htmlFor="nova10-draft">Nova10'a soru sor</label>

        <textarea
          id="nova10-draft"
          value={draft}
          onChange={(event) => onDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              if (canSend) submit();
            }
          }}
          placeholder={!canSendMode(mode, reasonSupported, workSupported) ? "Bu mod için etkin ve desteklenen model gerekli." : "Nova10'a mesaj gönder…"}
          rows={landing ? 1 : 2}
          maxLength={CHAT_MAX_BYTES}
          disabled={busy || !canSendMode(mode, reasonSupported, workSupported)}
          aria-describedby="composer-message"
        />
        {landing ? <div className="nova-home-composer-actions">
          <label className="sr-only" htmlFor="nova-home-mode">Konuşma modu</label>
          <select className="nova-composer-mode" id="nova-home-mode" value={mode} disabled={busy}
            title="Yerel sohbet modunu seç"
            onChange={(event) => onMode(event.target.value as ConversationMode)}>
            <option value="Auto">Otomatik</option>
            <option value="Ask">Sohbet</option>
            <option value="Reason" disabled={!reasonSupported}>Reason{!reasonSupported && " (model desteği gerekli)"}</option>
            <option value="Work" disabled={!workSupported}>Çalışma (plan taslağı)</option>
          </select>
          {modelState === "ready" && models.length ? <>
            <label className="sr-only" htmlFor="nova-home-model">Yerel model</label>
            <select className="nova-composer-model" id="nova-home-model" value={model}
              title="Yerel Ollama modelini seç" disabled={busy} onChange={(event) => onSelectModel(event.target.value)}>
              {models.map((name) => <option key={name} value={name}>{name}</option>)}
            </select>
            {canOpenModelCenter && <button type="button" className="nova-composer-retry" aria-label="Modeli değiştir" aria-expanded={modelPanelOpen} disabled={busy} onClick={()=>setModelPanelOpen(old=>!old)}>Değiştir</button>}
          </> : <button type="button" className="nova-composer-retry" aria-expanded={canOpenModelCenter ? modelPanelOpen : undefined}
            onClick={() => canOpenModelCenter ? setModelPanelOpen(old=>!old) : onRetryModels()}
            disabled={busy || modelState === "loading"}>
            {modelState === "loading" ? "Yükleniyor…" : canOpenModelCenter ? "Model seç" : "Modelleri yenile"}
          </button>}
          <button type="submit" className="nova-home-submit" disabled={!canSend}
            aria-label="Mesajı gönder" title="Mesajı gönder">↑</button>
        </div> : <div className="composer-bottom">
          <div className="mode-list" aria-label="Konuşma modu">
            {(["Auto", "Ask", "Reason", "Work"] as const).map((value) => (
              <button
                key={value}
                type="button"
                onClick={() => onMode(value)}
                disabled={busy || !canSendMode(value, reasonSupported, workSupported)}
                title={!canSendMode(value, reasonSupported, workSupported) ? "Bu konuşma modu veya model desteği mevcut değil" : value === "Auto" ? "Yerel otomatik metin sohbeti" : value === "Reason" ? "Desteklenen yerel model ile akıl yürütme; araç yetkisi yok" : value === "Work" ? "Yerel plan taslağı; yürütme yok" : "Yerel soru-cevap"}
                aria-pressed={mode === value}
                className={mode === value ? "mode is-selected" : "mode"}
              >
                {chatModeLabel(value)}
              </button>
            ))}
          </div>
          <div className="nova-chat-composer-tools">
            {modelState === "ready" && models.length ? <>
              <label className="sr-only" htmlFor="nova-chat-model">Yerel model</label>
              <select className="nova-composer-model" id="nova-chat-model" value={model}
                title="Yerel Ollama modelini seç" disabled={busy} onChange={(event) => onSelectModel(event.target.value)}>
                {models.map((name) => <option key={name} value={name}>{name}</option>)}
              </select>
              {canOpenModelCenter && <button type="button" className="nova-composer-retry" aria-label="Modeli değiştir" aria-expanded={modelPanelOpen} disabled={busy} onClick={()=>setModelPanelOpen(old=>!old)}>Değiştir</button>}
            </> : <button type="button" className="nova-composer-retry" aria-expanded={canOpenModelCenter ? modelPanelOpen : undefined}
              onClick={() => canOpenModelCenter ? setModelPanelOpen(old=>!old) : onRetryModels()}
              disabled={busy || modelState === "loading"}>
              {modelState === "loading" ? "Yükleniyor…" : canOpenModelCenter ? "Model seç" : "Modelleri yenile"}
            </button>}
            <button type="submit" className="send-button" disabled={!canSend}>
              {busy ? "Yanıt hazırlanıyor…" : "Gönder"} <span aria-hidden="true">↑</span>
            </button>
          </div>
        </div>}
      </form>
      {modelPanelOpen && canOpenModelCenter && <div className="nova-quick-model" aria-label="Sohbet modeli paneli">
        <LocalModelSelection csrf={csrf} permissions={permissions} models={models}
          reasonSupported={reasonSupported} workSupported={workSupported} modelBusy={busy} compact
          onModelActivated={()=>{setModelPanelOpen(false);onModelActivated();}}
          onCatalog={onOpenModelCatalog} onOpenEngine={onOpenModelEngine}/>
      </div>}
      {permissions.includes("knowledge.lookup")&&<KnowledgeLookup csrf={csrf} onSelect={canSelectKnowledge?(selection,label)=>{
        setSelectedFiles([]);setSelectedNotes([]);setKnowledge({selection,label});
      }:undefined}/>}
      {knowledge&&<div className="nova-generation-options"><strong>Seçilen kaynak: {knowledge.label}</strong>
        <p>Yalnız bu mesajla seçilen metin yerel modele gönderilir. Yanıt ve kaynak kimliği sohbet geçmişine kaydolur. Bulut veya otomatik arama kullanılmaz.</p>
        <button type="button" disabled={busy} onClick={()=>setKnowledge(null)}>Kaynağı kaldır</button></div>}
      {canAttach&&!knowledge&&<ChatFilePicker csrf={csrf} projectId={projectId} selected={selectedFiles} onChange={setSelectedFiles} busy={busy} maxCount={2-selectedNotes.length}/>}
      {canAttach&&!knowledge&&<ChatNotePicker csrf={csrf} projectId={projectId} selected={selectedNotes} onChange={setSelectedNotes} busy={busy} maxCount={2-selectedFiles.length}/>}
      {canCustomize&&<details className="nova-generation-options">
        <summary>Model ayarları (bu mesaj)</summary>
        <p>Boş alanlar modelin varsayılanını kullanır. Bu seçim sonraki mesajlara aktarılmaz.</p>
        <div className="nova-generation-fields">
          <label>Sıcaklık (0–1,5)<input aria-label="Sıcaklık" inputMode="decimal" maxLength={12} placeholder="Varsayılan" value={generationInput.temperature} disabled={busy} onChange={e=>setGenerationInput(old=>({...old,temperature:e.target.value}))}/></label>
          <label>Top-p (0,05–1)<input aria-label="Top-p" inputMode="decimal" maxLength={12} placeholder="Varsayılan" value={generationInput.top_p} disabled={busy} onChange={e=>setGenerationInput(old=>({...old,top_p:e.target.value}))}/></label>
          <label>En fazla üretim tokenı (128–2048)<input aria-label="En fazla üretim tokenı" inputMode="numeric" maxLength={4} placeholder={mode==="Reason"?"2048":"512"} value={generationInput.num_predict} disabled={busy} onChange={e=>setGenerationInput(old=>({...old,num_predict:e.target.value}))}/></label>
        </div>
        <p>Reason modunda düşük sınır, modelin son yanıtı tamamlamasını engelleyebilir.</p>
        {generation===null&&<p role="alert">Ayarlar belirtilen aralıkta ve token sayısı tam sayı olmalı.</p>}
        <button type="button" disabled={busy} onClick={()=>setGenerationInput(EMPTY_GENERATION)}>Varsayılan ayarlara dön</button>
      </details>}
      <div className="nova-composer-tool-strip" aria-label="Sohbet araçları">
        {researchEnabled&&mode!=="Work"&&!fixture&&<WebResearch csrf={csrf} draft={draft} onDraft={onDraft} busy={busy}/>}
        <PromptLibrary csrf={csrf} draft={draft} onDraft={onDraft} busy={busy}/>
      </div>
      <p id="composer-message" className="composer-caption" role="status">
        {clockReady ? "Yerel zaman ve konum bilgisi; yapay zekâ modeli gerekmez." : tooLong ? "Mesaj 4096 UTF-8 bayt sınırını aşıyor. Metni kısalt." : !canSendMode(mode, reasonSupported, workSupported) ? "Bu konuşma modu etkin değil. Reason veya Çalışma için doğrulanmış yerel model gerekli." : modelState === "ready" && model ? (
          fixture ? "Test modu: gerçek AI yanıtı değildir. Yalnız Sohbet ve Otomatik modları açık." :
          mode === "Auto" ? "Otomatik: Şu anda yerel metin sohbeti kullanılır; araç yetkisi yok." :
          mode === "Work" ? "Çalışma: yalnızca yerel plan taslağı üretir; yürütme kapalıdır." :
          mode === "Reason" ? "Reason: Modelin akıl yürütme desteği doğrulandı; sadece son yanıt kaydedilir." :
          "Yanıtlar yanlış olabilir. Sohbet geçmişi yerel veritabanında saklanır."
        ) : modelState === "loading" ? "Yerel model kontrol ediliyor…" : modelState === "unavailable" ?
          "Model bağlantısı doğrulanamadı. Taslağın korunur; model durumunu kontrol et." :
          "Bu oturumda etkin model yok. Mesajını yazabilir, göndermeden önce yerel model seçebilirsin."}
      </p>
    </div>
  );
}

function Workspace({ username, csrf, canAdmin, permissions, ownerMaintenance, ownerMaintenanceAdvice, ownerMaintenanceHistory, ownerMaintenanceScheduler, calendarDue, onLogout, onReauthRequired, onRefreshPermissions, appearance }: { username: string; csrf: string; canAdmin: boolean; permissions: string[]; ownerMaintenance:boolean; ownerMaintenanceAdvice:boolean; ownerMaintenanceHistory:boolean; ownerMaintenanceScheduler:boolean; calendarDue:number; onLogout: () => void; onReauthRequired: () => void; onRefreshPermissions: () => void; appearance: AppearanceControls }) {
  const theme = appearance.effective.theme;
  const onThemeChange = appearance.selectTheme;
  const [appearanceOpen, setAppearanceOpen] = useState(false);
  const appearanceReturnFocus = useRef<HTMLButtonElement | null>(null);
  const [section, setSection] = useState<Section>("Sohbet");
  const pgDataOnly = permissions.includes("postgresql.data_only");
  const pgModel = permissions.includes("postgresql.local_model");
  const memoryGranted = permissions.includes("memory.view");
  const settingsGranted = permissions.includes("settings.personal");
  const canManage = managementAllowed(canAdmin,permissions,ownerMaintenance);
  const bilgeGranted = permissions.includes("bilge.tasks");
  const calendarGranted=permissions.includes("calendar.local");
  const workGranted=permissions.includes("work.plan");
  const [managementTab,setManagementTab]=useState<ManagementTab>("overview");
  const [managementOpen,setManagementOpen]=useState(false);
  const [intakeTransfer,setIntakeTransfer]=useState<{session:string;value:IntakeOcrTransfer}|null>(null);
  const intakeAllowed=permissions.includes("files.preview")&&permissions.includes("knowledge.manage");
  const intakePng=intakeAllowed&&permissions.includes("knowledge.ocr.preview");
  const intakePdf=intakeAllowed&&permissions.includes("knowledge.ocr.pdf_preview");
  const currentIntake=useRef({csrf,intakePng,intakePdf,managementOpen});
  useLayoutEffect(()=>{currentIntake.current={csrf,intakePng,intakePdf,managementOpen};},[csrf,intakePng,intakePdf,managementOpen]);
  const allowedTransfer=intakeTransfer?.session===csrf&&(intakeTransfer.value.source.kind==="png"?intakePng:intakePdf)?intakeTransfer.value:null;
  useEffect(()=>{if(section!=="Dosyalar"||!allowedTransfer)setIntakeTransfer(null);},[section,allowedTransfer]);
  function openIntake(value:IntakeOcrTransfer){
    const active=currentIntake.current;
    if(active.csrf!==csrf||!active.managementOpen||!(value.source.kind==="png"?active.intakePng:active.intakePdf))return;
    setIntakeTransfer({session:csrf,value});setSection("Dosyalar");setManagementOpen(false);
  }
  useEffect(() => {
    if ((section === "Hafıza" && !memoryGranted) || (section === "Ayarlar" && !settingsGranted) || (section === "Bilge Görevleri" && !bilgeGranted) || (section==="Görevler"&&!calendarGranted&&!workGranted)) setSection("Sohbet");
  }, [section, memoryGranted, settingsGranted,bilgeGranted,calendarGranted,workGranted]);
  useEffect(()=>{ if(!canManage) setManagementOpen(false); },[canManage]);
  const [settingsTab, setSettingsTab] = useState<SettingsTab>("Genel");
  const [preferences, setPreferences] = useState<UserPreferences>(DEFAULT_PREFERENCES);
  const [preferencesReady, setPreferencesReady] = useState(false);
  const [workspaceEpoch,setWorkspaceEpoch]=useState(0);
  const [tab, setTab] = useState<WorkTab>("Durum");
  const studio=useStudioLayout();
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [copiedIndex, setCopiedIndex] = useState<number | null>(null);
  const [mode, setMode] = useState<ConversationMode>("Auto");
  const [draft, setDraft] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversations, setConversations] = useState<StoredConversation[]>([]);
  const [tagTarget,setTagTarget]=useState<StoredConversation|null>(null);
  const [tagDraft,setTagDraft]=useState("");
  const [tagError,setTagError]=useState("");
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [projectsError, setProjectsError] = useState("");
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [activeProjectId, setActiveProjectId] = useState("");
  const [projectCreateOpen, setProjectCreateOpen] = useState(false);
  const [projectDialog, setProjectDialog] = useState<{ project: Project; action: ProjectAction } | null>(null);
  const [activeConversationId, setActiveConversationId] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<StoredConversation | null>(null);
  const [moveTarget, setMoveTarget] = useState<StoredConversation | null>(null);
  const [summaryTarget, setSummaryTarget] = useState<StoredConversation | null>(null);
  const [summaryProposal,setSummaryProposal]=useState<{text:string;branchId:string;sha:string}|null>(null);
  const [moveProjectId, setMoveProjectId] = useState("");
  const [moveError, setMoveError] = useState("");
  const [movingConversation, setMovingConversation] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [sidebarNotice, setSidebarNotice] = useState("");
  const [memoryStatus, setMemoryStatus] = useState<"loading" | "ready" | "failed">("loading");
  const [models, setModels] = useState<string[]>([]);
  const [selectedModel, setSelectedModel] = useState("");
  const [reasonModels, setReasonModels] = useState<string[]>([]);
  const reasonSupported = reasonModels.includes(selectedModel);
  const [workModels, setWorkModels] = useState<string[]>([]);
  const workSupported = workModels.includes(selectedModel);
  const [modelState, setModelState] = useState<LocalModelsState>("loading");
  const [reloadModels, setReloadModels] = useState(0);
  const [sending, setSending] = useState(false);
  const [waitSeconds, setWaitSeconds] = useState(0);
  const [chatError, setChatError] = useState("");
  const latestWorkPlan = mode === "Work" ? [...messages].reverse().find(item => item.role === "assistant")?.content ?? "" : "";
  const [workJobId, setWorkJobId] = useState("");
  const lastMessageRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let active = true;
    const load = async () => {
      if (!settingsGranted) { setPreferencesReady(false); return; }
      try {
        const res = await fetch("/api/settings", {
          method: "GET", credentials: "same-origin", cache: "no-store",
          headers: { Accept: "application/json", "X-Nova10-CSRF": csrf },
        });
        if (!res.ok) throw new Error("PREFERENCES_UNAVAILABLE");
        const raw: unknown = await res.json();
        if (typeof raw !== "object" || raw === null || !("ok" in raw) || raw.ok !== true ||
            !("settings" in raw) || !isPreferences(raw.settings))
          throw new Error("INVALID_PREFERENCES");
        if (active) { setPreferences(raw.settings); setPreferencesReady(true); }
      } catch { if (active) setPreferencesReady(false); }
    };
    void load();
    return () => { active = false; };
  }, [csrf, settingsGranted, workspaceEpoch]);

  useEffect(() => {
    const pct = preferencesReady ? preferences.ui_scale : 100;
    document.documentElement.style.setProperty("--nova-ui-scale", String(pct / 100));
    return () => { document.documentElement.style.removeProperty("--nova-ui-scale"); };
  }, [preferences.ui_scale, preferencesReady]);

  const savePreferences = async (patch: Partial<UserPreferences>): Promise<boolean> => {
    if (!preferencesReady || Object.keys(patch).length !== 1) return false;
    try {
      const res = await fetch("/api/settings", {
        method: "PATCH", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify(patch),
      });
      if (!res.ok) return false;
      const raw: unknown = await res.json();
      if (typeof raw !== "object" || raw === null || !("ok" in raw) || raw.ok !== true ||
          !("settings" in raw) || !isPreferences(raw.settings)) return false;
      setPreferences(raw.settings);
      return true;
    } catch { return false; }
  };

  const readConversationList = async (): Promise<StoredConversation[]> => {
    const response = await fetch("/api/conversations", {
      credentials: "same-origin", cache: "no-store",
      headers: { Accept: "application/json", "X-Nova10-CSRF": csrf },
    });
    if (!response.ok) throw new Error("MEMORY_UNAVAILABLE");
    const raw: unknown = await response.json();
    if (typeof raw !== "object" || raw === null || !("ok" in raw) ||
        raw.ok !== true || !("conversations" in raw) ||
        !Array.isArray(raw.conversations) || raw.conversations.length > 200) {
      throw new Error("INVALID_CONVERSATION_LIST");
    }
    const validated: StoredConversation[] = [];
    for (const item of raw.conversations) {
      if (typeof item !== "object" || item === null ||
          !("id" in item) || typeof item.id !== "string" || !CHAT_ID.test(item.id) ||
          !("mode" in item) || !["Auto", "Ask", "Reason", "Work"].includes(String(item.mode)) ||
          !("title" in item) || typeof item.title !== "string" ||
          !("pinned" in item) || typeof item.pinned !== "boolean" ||
          !("archived" in item) || typeof item.archived !== "boolean" ||
          !("updated_at" in item) || typeof item.updated_at !== "string" ||
          !("tags" in item) || !Array.isArray(item.tags) || item.tags.length>8 || item.tags.some((tag:unknown)=>typeof tag!=="string" || tag.length>32) ||
          !("fork_source_id" in item) || (item.fork_source_id!==null && (typeof item.fork_source_id!=="string" || !CHAT_ID.test(item.fork_source_id))) ||
          !("fork_kind" in item) || !["","fork","edit","regenerate","continue"].includes(String(item.fork_kind)) ||
          !("fork_start" in item) || typeof item.fork_start!=="number" || !Number.isInteger(item.fork_start) || item.fork_start<0 || item.fork_start>200 ||
          !("fork_count" in item) || typeof item.fork_count!=="number" || !Number.isInteger(item.fork_count) || item.fork_count<0 || item.fork_count>198 ||
          !("project_id" in item) || (item.project_id !== null &&
            (typeof item.project_id !== "string" || !CHAT_ID.test(item.project_id)))) {
        throw new Error("INVALID_CONVERSATION_LIST");
      }
      validated.push(item as StoredConversation);
    }
    return validated;
  };

  const updateConversation = async (
    conversation: StoredConversation, patch: { title: string } | { pinned: boolean } | { archived: boolean } | { project_id: string | null } | { tags: string[] },
  ): Promise<boolean> => {
    if (!CHAT_ID.test(conversation.id) || sending) return false;
    try {
      const response = await fetch("/api/conversations/" + conversation.id, {
        method: "PATCH", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify(patch),
      });
      if (!response.ok) throw new Error("PATCH_UNAVAILABLE");
      setConversations(await readConversationList());
      return true;
    } catch {
      setSidebarNotice("Sohbet değişikliği yerel veritabanına kaydedilemedi.");
      return false;
    }
  };

  const exportConversation = async (chat: StoredConversation): Promise<void> => {
    if (!CHAT_ID.test(chat.id)) return;
    try {
      const response = await fetch("/api/conversations/" + chat.id + "/export", {
        credentials: "same-origin", cache: "no-store", headers: { "X-Nova10-CSRF": csrf },
      });
      if (response.status === 413) throw new Error("Dışa aktarım 4 MB sınırını aşıyor. ");
      if (!response.ok) throw new Error("Sohbet dışa aktarılamadı.");
      const raw: unknown = await response.json();
      if (typeof raw !== "object" || raw === null || !("ok" in raw) || raw.ok !== true ||
          !("export" in raw) || typeof raw.export !== "object" || raw.export === null) {
        throw new Error("Geçersiz sohbet dışa aktarımı.");
      }
      const content = JSON.stringify(raw.export, null, 2);
      const blob = new Blob([content], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      try {
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = "nova10-sohbet-" + chat.id + ".json";
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
      } finally {
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
    } catch (error) {
      setSidebarNotice(error instanceof Error ? error.message : "Dışa aktarım başarısız.");
    }
  };

  const readConversationMessages = async (conversationId: string, conversationMode: ConversationMode): Promise<ChatMessage[]> => {
    const response = await fetch("/api/conversations/" + conversationId, {
      credentials: "same-origin", cache: "no-store", headers: { "X-Nova10-CSRF": csrf },
    });
    if (!response.ok) throw new Error("MEMORY_NOT_FOUND");
    const raw: unknown = await response.json();
    if (typeof raw !== "object" || raw === null || !("ok" in raw) ||
        raw.ok !== true || !("messages" in raw) || !Array.isArray(raw.messages) ||
        raw.messages.length > 200) throw new Error("INVALID_HISTORY");
    const parsed: ChatMessage[] = [];
    for (const item of raw.messages) {
      if (typeof item !== "object" || item === null || !("role" in item) ||
          !["user", "assistant"].includes(String(item.role)) ||
          !("content" in item) || typeof item.content !== "string")
        throw new Error("INVALID_HISTORY");
      const actualMode = conversationMode === "Auto" && "inference_mode" in item &&
        (item.inference_mode === "Ask" || item.inference_mode === "Reason") ?
        item.inference_mode : conversationMode;
      if(item.role==="user"&&"knowledge_citation" in item)throw new Error("INVALID_HISTORY");
      const citation="knowledge_citation" in item?parseKnowledgeCitation(item.knowledge_citation):undefined;
      const completion="completion_status" in item?parseCompletionStatus(item.completion_status,item.role,actualMode):undefined;
      parsed.push({ role: item.role as "user" | "assistant", content: item.content,
        ...(citation?{knowledgeCitation:citation}:{}), ...(completion?{completionStatus:completion}:{}),
        mode: actualMode, autoSelected: conversationMode === "Auto", ...(item.role==="user" && "file_refs" in item ? {fileRefs:parseFileRefs(item.file_refs)} : {}), ...(item.role==="user" && "note_refs" in item ? {noteRefs:parseNoteRefs(item.note_refs)} : {}) });
    }
    return parsed;
  };

  const openConversation = async (conversation: StoredConversation) => {
    if (sending) return;
    try {
      const parsed = await readConversationMessages(conversation.id, conversation.mode);
      setActiveConversationId(conversation.id);
      setActiveProjectId(conversation.project_id ?? "");
      setSelectedProjectId(conversation.project_id ?? "");
      setMode(conversation.mode);
      setMessages(parsed);
      setDraft("");
      setChatError("");
      setSection("Sohbet");
    } catch {
      setSidebarNotice("Kayıtlı sohbet yerel veritabanından okunamadı.");
    }
  };

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const items = await readConversationList();
        if (active) {
          setConversations(items);
          setMemoryStatus("ready");
        }
      } catch {
        if (active) setMemoryStatus("failed");
      }
    };
    void load();
    return () => { active = false; };
  }, [csrf, workspaceEpoch]);

  useEffect(() => {
    const controller = new AbortController();
    void readProjects(csrf, controller.signal).then((items) => {
      if (!controller.signal.aborted) {
        setProjects(items); setProjectsError("");
        const match = window.location.hash.match(/^#project\/([A-Za-z0-9_-]{32})$/);
        if (match && items.some((project) => project.id === match[1])) {
          setSelectedProjectId(match[1]);
          setSection("Projeler");
          window.history.replaceState(null, "", window.location.pathname + window.location.search);
        }
      }
    }).catch(() => {
      if (!controller.signal.aborted) setProjectsError("Projeler yüklenemedi.");
    }).finally(() => {
      if (!controller.signal.aborted) setProjectsLoading(false);
    });
    return () => controller.abort();
  }, [csrf,workspaceEpoch]);

  // A local project URL can be pasted into an already authenticated tab.
  // Consume only a recognized project hash, never auth/recovery fragments.
  useEffect(() => {
    const openProjectLink = () => {
      const match = window.location.hash.match(/^#project\/([A-Za-z0-9_-]{32})$/);
      if (!match || !projects.some(project => project.id === match[1])) return;
      setSelectedProjectId(match[1]);
      setSection("Projeler");
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
    };
    window.addEventListener("hashchange", openProjectLink);
    return () => window.removeEventListener("hashchange", openProjectLink);
  }, [projects]);

  const selectProject = (id: string) => {
    setSelectedProjectId(id);
    setSection("Projeler");
  };

  const createEmptyConversation = async (projectId: string, requestedMode: ConversationMode) => {
    if (sending || !canSendMode(requestedMode, reasonSupported, workSupported)) return;
    setSending(true);
    try {
      const response = await fetch("/api/conversations", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify(projectId ? { mode: requestedMode, project_id: projectId } : { mode: requestedMode }),
      });
      const raw: unknown = await response.json();
      if (!response.ok || typeof raw !== "object" || raw === null ||
          !("conversation" in raw) || typeof raw.conversation !== "object" || raw.conversation === null ||
          !("id" in raw.conversation) || typeof raw.conversation.id !== "string" ||
          !CHAT_ID.test(raw.conversation.id)) throw new Error("CONVERSATION_CREATE_FAILED");
      setActiveProjectId(projectId);
      setSelectedProjectId(projectId);
      setMode(requestedMode);
      setActiveConversationId(raw.conversation.id);
      setMessages([]);
      setDraft("");
      setChatError("");

      setSection("Sohbet");
      try { setConversations(await readConversationList()); } catch { setMemoryStatus("failed"); }
    } catch {
      setSidebarNotice("Sohbet kaydı oluşturulamadı veya doğrulanamadı. Tekrar denemeden önce geçmişi kontrol et.");
    } finally { setSending(false); }
  };

  const newProjectConversation = (projectId: string, requestedMode: ConversationMode = "Auto") => {
    void createEmptyConversation(projectId, requestedMode);
  };

  const submitProject = async (name: string) => {
    const id = await createProject(csrf, name);
    setProjects((existing) => [{ id, name, pinned: false, description: "", summary: "", instructions: "", preferred_model: "", updated_at: new Date().toISOString() }, ...existing]);
    setProjectsError("");
    setSelectedProjectId(id);
    setProjectCreateOpen(false);
    setSection("Projeler");
    try { setProjects(await readProjects(csrf)); } catch { /* Created project is still visible. */ }
  };

  const toggleProjectPin = async (project: Project) => {
    try {
      const updated = await patchProject(csrf, project.id, { pinned: !project.pinned });
      setProjects((items) => items.map((item) => item.id === updated.id ? updated : item));
      setProjectsError("");
    } catch {
      setProjectsError("Proje sabitleme işlemi kaydedilemedi.");
    }
  };

  const saveProjectDetails = async (project: Project, name: string, description: string, summary: string, instructions: string, preferredModel: string) => {
    if (name !== project.name || description !== project.description || summary !== project.summary || instructions !== project.instructions || preferredModel !== project.preferred_model) {
      const updated = await patchProject(csrf, project.id, { name, description, summary, instructions, ...(preferredModel !== project.preferred_model ? { preferred_model: preferredModel } : {}) });
      setProjects((items) => items.map((item) => item.id === updated.id ? updated : item));
    }
    setProjectDialog(null);
  };

  const deleteProjectFolder = async (project: Project) => {
    await deleteProject(csrf, project.id);
    setProjects((items) => items.filter((item) => item.id !== project.id));
    setConversations((items) => items.map((item) =>
      item.project_id === project.id ? { ...item, project_id: null } : item));
    if (selectedProjectId === project.id) { setSelectedProjectId(""); setSection("Projeler"); }
    if (activeProjectId === project.id) setActiveProjectId("");
    setProjectDialog(null);
  };

  const forkConversation = async (kind: "fork" | "edit" | "regenerate" | "continue", index: number, summaryDraft=false) => {
    if (sending || !CHAT_ID.test(activeConversationId) || mode==="Work") return;
    if (draft.trim()) { setChatError("Mevcut taslağını önce gönder veya temizle. Eski sohbet korunuyor."); return; }
    setSending(true); setChatError("");
    let created=false;
    try {
      const response = await fetch("/api/conversations/continue", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify({source_id:activeConversationId,kind,index,expected_count:messages.length}),
      });
      if (!response.ok) throw new Error("FORK_FAILED");
      const raw=await response.json();
      if (raw?.ok!==true || !CHAT_ID.test(raw.conversation?.id ?? "") || typeof raw.draft!=="string") throw new Error("FORK_RESPONSE");
      created=true;
      const fresh = await readConversationList();
      const branch=fresh.find(c=>c.id===raw.conversation.id);
      if (!branch || branch.fork_source_id!==activeConversationId || branch.fork_kind!==kind) throw new Error("FORK_UNVERIFIED");
      const copied=await readConversationMessages(branch.id,branch.mode);
      if (copied.length!==branch.fork_count) throw new Error("FORK_UNVERIFIED");
      setConversations(fresh);
      setActiveConversationId(branch.id);setActiveProjectId(branch.project_id??"");setSelectedProjectId(branch.project_id??"");
      setMode(branch.mode);setMessages(copied);setDraft(summaryDraft?"Yalnızca yukarıdaki son sohbet mesajlarından, kararları, kısıtları ve açık işleri içeren en fazla 1200 karakterlik kısa bir özet öner. Yeni bilgi uydurma.":raw.draft);setCopiedIndex(null);
      setChatError("");setSection("Sohbet");
    } catch {
      setChatError(created?"Yeni sohbet açılışı doğrulanamadı; geçmişi kontrol et. Eski sohbet korunuyor.":"Yeni sohbet oluşturma doğrulanamadı. Tekrar denemeden önce geçmişi kontrol et.");
      try {setConversations(await readConversationList());} catch {setMemoryStatus("failed");}
    } finally {setSending(false);}
  };

  const useSummaryResponse=async(index:number)=>{
    const branch=conversations.find(c=>c.id===activeConversationId);
    const source=conversations.find(c=>c.id===branch?.fork_source_id);
    if(!source||branch?.fork_kind!=="continue"||index!==messages.length-1||messages[index]?.role!=="assistant")return;
    try{
      const text=messages[index].content;
      const digest=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(text))),b=>b.toString(16).padStart(2,"0")).join("");
      setSummaryProposal({text,branchId:branch.id,sha:digest});setSummaryTarget(source);
    }catch{setChatError("Özet kaynağı doğrulanamadı.");}
  };
  const continueInNewConversation=()=>forkConversation("continue",messages.length-1);

  const moveConversationToProject = async () => {
    if (!moveTarget || sending || movingConversation) return;
    const targetId = moveProjectId || null;
    setMovingConversation(true);
    setMoveError("");
    try {
      const success = await updateConversation(moveTarget, { project_id: targetId });
      if (!success) {
        setMoveError("Sohbet taşınamadı. yerel veritabanı bağlantısını kontrol et.");
        return;
      }
      if (activeConversationId === moveTarget.id) {
        setActiveProjectId(targetId ?? "");
        setSelectedProjectId(targetId ?? "");
      }
      setMoveTarget(null);
    } finally {
      setMovingConversation(false);
    }
  };

  const deleteConversation = async () => {
    if (!deleteTarget || sending || deleting) return;
    setDeleting(true);
    setDeleteError("");
    try {
      const response = await fetch("/api/conversations/delete", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify({ id: deleteTarget.id, confirm: true }),
      });
      if (!response.ok) throw new Error("DELETE_FAILED");
      if (activeConversationId === deleteTarget.id) {
        setActiveConversationId("");
        setMessages([]);
        setDraft("");

      }
      setConversations(await readConversationList());
      setDeleteTarget(null);
    } catch {
      setDeleteError("Sohbet silinemedi. Veritabanı bağlantısını kontrol et.");
    } finally {
      setDeleting(false);
    }
  };

  const newConversation = () => {
    void createEmptyConversation("", "Auto");
  };


  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort(), 12000);
    const loadModels = async () => {
      setModelState("loading");
      try {
        const response = await fetch("/api/models", {
          method: "GET",
          credentials: "same-origin",
          cache: "no-store",
          headers: { Accept: "application/json", "X-Nova10-CSRF": csrf },
          signal: controller.signal,
        });
        if (response.status === 404) {
          if (active) {setModels([]); setReasonModels([]); setWorkModels([]); setSelectedModel(""); setModelState("inactive");}
          return;
        }
        if (!response.ok) throw new Error("MODEL_INVENTORY_FAILED");
        const data: unknown = await response.json();
        if (typeof data !== "object" || data === null || !("ok" in data) || data.ok !== true ||
          !("models" in data) || !Array.isArray(data.models) || data.models.length > 64) {
          throw new Error("INVALID_MODEL_INVENTORY");
        }
        const names: string[] = [];
        const reasoning: string[] = [];
        const working: string[] = [];
        for (const item of data.models) {
          if (typeof item !== "object" || item === null || !("name" in item) ||
              typeof item.name !== "string" || item.name.length > 256) {
            throw new Error("INVALID_MODEL_NAME");
          }
          names.push(item.name);
          if ("reason_supported" in item && item.reason_supported === true) reasoning.push(item.name);
          if ("work_supported" in item && item.work_supported === true) working.push(item.name);
        }
        if (active) {
          setModels(names);
          setReasonModels(reasoning);
          setWorkModels(working);
          setSelectedModel((old) => names.includes(old) ? old : (names[0] ?? ""));
          setModelState("ready");
        }
      } catch {
        if (active) {
          setModelState("unavailable");
          setSelectedModel("");
          setModels([]);
          setReasonModels([]);
          setWorkModels([]);
        }
      } finally {
        window.clearTimeout(timeout);
      }
    };
    void loadModels();
    return () => { active = false; controller.abort(); window.clearTimeout(timeout); };
  }, [reloadModels, csrf]);

  useEffect(() => {
    if (messages.length > 0) lastMessageRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, sending]);

  useEffect(() => {
    if (!sending) {
      setWaitSeconds(0);
      return;
    }
    const since = Date.now();
    const ticker = window.setInterval(() => setWaitSeconds(Math.floor((Date.now() - since) / 1000)), 1000);
    return () => window.clearInterval(ticker);
  }, [sending]);

  const sendMessage = async (projectStart?: { projectId: string; question: string; messageMode: ConversationMode }, selectedFiles: Resource[] = [], selectedNotes: NoteMeta[] = [], generation?: GenerationOptions, knowledge?: KnowledgeSelection) => {
    if (pgDataOnly) return false;
    const question = (projectStart?.question ?? draft).trim();
    const sendMode = projectStart?.messageMode ?? mode;
    if (pgModel && isLocalClock(question,sendMode)) { setChatError("Doğrulanmış yerel saat bağlamı bu PostgreSQL oturumunda henüz bağlı değil."); return; }
    const localClock=selectedModel!=="FIXTURE - AI modeli değil" && isLocalClock(question,sendMode) && !knowledge && !selectedFiles.length && !selectedNotes.length && !generation;
    if (sending || (!localClock && (modelState !== "ready" || !selectedModel)) || !fitsChatMessage(question)) return;
    if (!canSendMode(sendMode, reasonSupported, workSupported)) return;
    if(generation&&(sendMode==="Work"||selectedModel==="FIXTURE - AI modeli değil")) return;
    if(knowledge&&(sendMode==="Work"||selectedModel==="FIXTURE - AI modeli değil"||selectedFiles.length||selectedNotes.length))return;
    const projectId = projectStart?.projectId ?? activeProjectId;
    if((selectedFiles.length||selectedNotes.length)&&(sendMode==="Work"||[...selectedFiles,...selectedNotes].some(f=>f.project_id!==projectId)||selectedFiles.length+selectedNotes.length>2)) {setChatError("Dosya veya not seçimi bu projeye ait değil ya da seçim sınırı aşıldı.");return;}
    const initialMessages = projectStart ? [] : messages;
    const model = localClock ? LOCAL_CONTEXT_MODEL : selectedModel;
    let conversationId = projectStart ? "" : activeConversationId;
    if (projectStart) {
      setActiveProjectId(projectId);
      setSelectedProjectId(projectId);
      setMode(sendMode);
      setActiveConversationId("");
      setMessages([]);
      setSection("Sohbet");
    }
    setSending(true);
    setChatError("");
    setDraft("");
    setMessages((old) => [...(projectStart ? [] : old), { role: "user", content: question, mode: sendMode }]);

    const controller = new AbortController();
    // A model cold-start took ~80 seconds on the operator's RTX laptop.
    // Poll a short-lived job instead of holding one long POST connection.
    const timeout = window.setTimeout(() => controller.abort(), 240000);
    try {
      if (!conversationId) {
        const create = await fetch("/api/conversations", {
          method: "POST", credentials: "same-origin", cache: "no-store",
          headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
          body: JSON.stringify(projectId ? { mode: sendMode, project_id: projectId } : { mode: sendMode }),
          signal: controller.signal,
        });
        if (!create.ok) throw new Error("yerel veritabanı üzerinde yeni sohbet oluşturulamadı.");
        const body: unknown = await create.json();
        if (typeof body !== "object" || body === null || !("conversation" in body) ||
            typeof body.conversation !== "object" || body.conversation === null ||
            !("id" in body.conversation) || typeof body.conversation.id !== "string" ||
            !CHAT_ID.test(body.conversation.id)) throw new Error("Geçersiz konuşma kaydı.");
        conversationId = body.conversation.id;
        setActiveConversationId(conversationId);
      }
      // Generate the job ID BEFORE POST: losing its HTTP reply must not
      // make an already persisted question impossible to find.
      const requestId = crypto.randomUUID().replace(/-/g, "");
      let postUncertain = false;
      try {
        const response = await fetch("/api/chat", {
          method: "POST",
          credentials: "same-origin",
          cache: "no-store",
          headers: { "Content-Type": "application/json", "Accept": "application/json", "X-Nova10-CSRF": csrf },
          body: JSON.stringify({ model, mode: sendMode, conversation_id: conversationId,
            request_id: requestId,
            messages: [{ role: "user", content: question }], ...(selectedFiles.length ? {file_refs:selectedFiles.map(({id,sha256})=>({id,sha256}))} : {}), ...(selectedNotes.length ? {note_refs:selectedNotes.map(({id,sha256})=>({id,sha256}))} : {}), ...(generation?{generation_options:generation}:{}), ...(knowledge?{knowledge_selection:knowledge}:{}) }),
          signal: controller.signal,
        });
        if (!response.ok) {
          if(knowledge&&(response.status===400||response.status===403||response.status===409))throw new Error("Kaynak veya koleksiyon izni artık geçerli değil. Kaynağı yeniden seç.");
          if (response.status === 409 && (selectedFiles.length||selectedNotes.length)) throw new Error("Dosya veya not seçimi artık geçerli değil. Proje kaynaklarını kontrol edip yeniden seç.");
          if (response.status === 429) throw new Error("Yerel model başka bir soruyu yanıtlıyor; mevcut işlem bitmeden yeni istek başlatılamaz.");
          if (response.status === 403 || response.status === 503) {
            setModelState("loading"); setReloadModels(old => old + 1);
            throw new Error(response.status === 403
              ? "Seçili model veya oturum artık doğrulanamıyor. Ayarlar → Genel bölümünü kontrol et."
              : "Yerel motor hazır değil veya bağlantı kesildi. Ayarlar → Genel bölümünden kontrol et.");
          }
          if (response.status === 400) {
            setModelState("loading"); setReloadModels(old => old + 1);
            throw new Error("Seçili model bulunamadı veya soru biçimi geçersiz.");
          }
          throw new Error("Yerel sohbet isteği kabul edilmedi.");
        }
        const accepted: unknown = await response.json();
        if (response.status !== 202 || typeof accepted !== "object" || accepted === null ||
            !("ok" in accepted) || accepted.ok !== true ||
            !("job_id" in accepted) || accepted.job_id !== requestId) {
          throw new Error("Model işlem kimliği geçersiz.");
        }
      } catch (error) {
        if (controller.signal.aborted) throw new Error("ASK_TIMEOUT");
        // Only transport-level failures are ambiguous; never retry a POST.
        // The same request ID is safe to POLL even if the 202 was lost.
        if (!(error instanceof TypeError || error instanceof SyntaxError)) throw error;
        postUncertain = true;
        setChatError("Gönderim yanıtı kesildi; aynı işlem kimliğiyle yanıt aranıyor. Soru tekrar gönderilmiyor.");
      }
      const jobId = requestId;
      if (sendMode === "Work") setWorkJobId(jobId);
      let transientFailures = 0;
      let missingJobPolls = 0;

      // Once accepted, do not submit another inference for the same question.
      // A job keeps running server-side even if a status HTTP request drops.
      for (;;) {
        if (controller.signal.aborted) throw new Error("ASK_TIMEOUT");
        await new Promise<void>((resolve) => window.setTimeout(resolve, 1800));
        if (controller.signal.aborted) throw new Error("ASK_TIMEOUT");

        let state: unknown;
        try {
          const poll = await fetch(`/api/chat/${jobId}`, {
            method: "GET",
            credentials: "same-origin",
            cache: "no-store",
            headers: { "Accept": "application/json", "X-Nova10-CSRF": csrf },
            signal: controller.signal,
          });
          if (!poll.ok) {
            if (poll.status === 404) {
              missingJobPolls += 1;
              // The POST may still be reaching the gateway. Never submit it
              // a second time, even if Varnish/Nginx restarted.
              if (postUncertain && missingJobPolls <= 12) continue;
              throw new Error("İşlem kimliği bulunamadı. Soru yeniden gönderilmedi; sohbet geçmişini kontrol et.");
            }
            throw new Error("POLL_RETRYABLE");
          }
          state = await poll.json();
          transientFailures = 0;
          if (postUncertain) setChatError("");
        } catch (error) {
          if (controller.signal.aborted) throw new Error("ASK_TIMEOUT");
          if (error instanceof Error && error.message !== "POLL_RETRYABLE") {
            if (error.message.startsWith("İşlem kimliği")) throw error;
          }
          transientFailures += 1;
          if (transientFailures === 2) {
            setChatError("Bağlantı geçici olarak kesildi. Nova10 aynı işlem kimliğiyle yanıtı aramaya devam ediyor.");
          }
          // Bounded by the existing 240-second AbortController timeout.
          // Do not abandon a committed inference after just four failed polls.
          continue;
        }
        if (typeof state !== "object" || state === null || !("status" in state)) {
          throw new Error("Geçersiz model işlem durumu.");
        }
        if (state.status === "running") continue;
        if (state.status === "completed" && "ok" in state && state.ok === true &&
            "answer" in state && typeof state.answer === "string" && state.answer.trim()) {
          const answer = state.answer as string;
          const citation="knowledge_citation" in state?parseKnowledgeCitation(state.knowledge_citation):undefined;
          if(!!knowledge!==!!citation || (knowledge&&citation&&(
            citation.collection!==knowledge.collection||citation.query!==knowledge.query||
            Object.keys(knowledge.ref).some(k=>citation.ref[k as keyof typeof citation.ref]!==knowledge.ref[k as keyof typeof knowledge.ref]))))
            throw new Error("Kaynaklı yanıtın kayıt kimliği doğrulanamadı. Sohbet geçmişini kontrol et.");
          if (sendMode === "Work" && (!("inference_mode" in state) || state.inference_mode !== "Work")) throw new Error("Plan taslağı doğrulanamadı.");
          if (sendMode === "Reason" && (!("inference_mode" in state) || state.inference_mode !== "Reason")) {
            throw new Error("Reason yanıt modu doğrulanamadı.");
          }
          if (sendMode === "Auto" &&
              (!("inference_mode" in state) ||
                (state.inference_mode !== "Ask" && state.inference_mode !== "Reason"))) {
            throw new Error("Otomatik mod yanıtında seçilen mod doğrulanamadı.");
          }
          if (sendMode === "Work") setTab("Plan");
          const actualMode = sendMode === "Auto" && "inference_mode" in state ?
            state.inference_mode as "Ask" | "Reason" : sendMode;
          const completion="completion_status" in state?parseCompletionStatus(state.completion_status,"assistant",actualMode):undefined;
          if(completion&&(!("provider" in state)||state.provider!=="ollama-local"))throw new Error("CHAT_COMPLETION_INVALID");
          setMessages((old) => [
            ...old.map((entry, index) => index === old.length - 1 &&
              entry.role === "user" && entry.mode === "Auto" ?
              { ...entry, mode: actualMode, autoSelected: true } : entry),
            { role: "assistant", content: answer, mode: actualMode,
              autoSelected: sendMode === "Auto", ...(citation?{knowledgeCitation:citation}:{}), ...(completion?{completionStatus:completion}:{}) },
          ]);
          try {
            const saved = await readConversationList();
            setConversations(saved);
            if(selectedFiles.length||selectedNotes.length) setMessages(await readConversationMessages(conversationId,sendMode));
          } catch {
            if(selectedFiles.length||selectedNotes.length) setChatError("Yanıt kaydedildi; kaynak etiketlerini doğrulamak için sohbeti yeniden aç.");
            // Inference is already durable, do not turn a successful answer
            // into an error because sidebar history refresh failed.
            setMemoryStatus("failed");
          }
          break;
        }
        if (state.status === "failed") {
          if ("error" in state && state.error === "KNOWLEDGE_CONTEXT_CHANGED") throw new Error("Seçilen belge sayfası değişti; yanıt kaydedilmedi. Güncel kaynağı yeniden seç.");
          if ("error" in state && state.error === "KNOWLEDGE_CONTEXT_REVOKED") throw new Error("Koleksiyon izni kaldırıldı veya oturum değişti; kaynaklı yanıt kaydedilmedi.");
          if ("error" in state && state.error === "WORK_CANCELLED") throw new Error("Plan taslağı iptal edildi; kaydedilmedi. Model işlemi tamamlanana kadar yeni istek bekleyebilir.");
          if ("error" in state && state.error === "WORK_DRAFT_INVALID") throw new Error("Model geçerli bir plan taslağı üretmedi; hiçbir öneri kaydedilmedi.");
          if ("error" in state && state.error === "MODEL_WORK_UNSUPPORTED") throw new Error("Bu model doğrulanmış Çalışma taslağı desteğine sahip değil. Qwen3 1.7B modelini etkinleştir.");
          if ("error" in state && state.error === "JOB_INTERRUPTED") {
            throw new Error("Model servisi yeniden başlatıldı; tamamlanmayan soru ve yanıt sohbet geçmişine eklenmedi.");
          }
          if ("error" in state && state.error === "PERSISTENCE_UNAVAILABLE") {
            throw new Error("Model yanıtı üretildi ancak yerel veritabanına kaydedilemedi. Yanıt kaydedilmiş sayılmıyor.");
          }
          if ("error" in state && state.error === "MODEL_NOT_INSTALLED") {
            setModelState("loading"); setReloadModels(old => old + 1);
            throw new Error("Seçili model artık doğrulanamıyor. Ayarlar → Genel bölümünden yeniden listele ve etkinleştir.");
          }
          if ("error" in state && (state.error === "PORTABLE_OLLAMA_NOT_READY" || state.error === "PROVIDER_UNAVAILABLE")) {
            setModelState("loading"); setReloadModels(old => old + 1);
            throw new Error("Yerel motor yanıt vermiyor. Ayarlar → Genel bölümünden kontrol et.");
          }
          if ("error" in state && state.error === "MODEL_REASON_UNSUPPORTED") {
            throw new Error("Seçili model Reason desteğini artık doğrulayamıyor. Model merkezinden yeniden etkinleştir.");
          }
          if ("error" in state && state.error === "MODEL_NO_FINAL_ANSWER") {
            throw new Error("Model düşünme çıktısı üretti ancak son yanıt vermedi. Sohbete kaydedilmedi.");
          }
          if ("error" in state && state.error === "MESSAGE_CONTEXT_TOO_LONG") {
            throw new Error("Mesaj bu modelin güvenli bağlam sınırını aşıyor. Soruyu kısalt veya yeni sohbet aç.");
          }
          throw new Error("Yerel model yanıt oluşturamadı. Modelin durumunu kontrol et.");
        }
        throw new Error("Model beklenmeyen bir işlem durumu döndürdü.");
      }
    } catch (error) {
      const reason = error instanceof Error ? error.message : "Bilinmeyen bağlantı hatası.";
      setChatError(controller.signal.aborted || reason === "ASK_TIMEOUT"
        ? "Yanıt izleme zaman aşımına uğradı. Sohbet geçmişini kontrol etmeden soruyu yeniden gönderme."
        : reason);
      // Reconcile the optimistic user bubble against durable yerel veritabanı history.
      // The server might have committed the question (or even the answer) before
      // a network failure. Never show an uncommitted message as saved.
      if (conversationId) {
        try {
          const durable = await readConversationMessages(conversationId, sendMode);
          setMessages(durable);
          const last = durable[durable.length - 1];
          const lastUser = [...durable].reverse().find((item) => item.role === "user");
          const historyChanged = durable.length !== initialMessages.length ||
            durable.some((entry, index) => entry.role !== initialMessages[index]?.role ||
              entry.content !== initialMessages[index]?.content);
          // Identical text may have been asked before. Never mistake an old
          // occurrence for the question whose latest POST failed.
          const questionSaved = lastUser?.content === question &&
            historyChanged && durable.length > initialMessages.length;
          setDraft(questionSaved ? "" : question);
          if (questionSaved && last?.role === "assistant") setChatError("");
        } catch {
          setMessages(initialMessages);
          setDraft(question);
          setChatError("Sohbet kaydı doğrulanamadı. Tekrar göndermeden önce bağlantıyı ve geçmişi kontrol et.");
          setMemoryStatus("failed");
        }
        try {
          const saved = await readConversationList();
          setConversations(saved);
        } catch { setMemoryStatus("failed"); }
      } else {
        setMessages(initialMessages);
        setDraft(question);
      }
    } finally {
      window.clearTimeout(timeout);
      setWorkJobId("");
      setSending(false);
    }
  };

  const chatReady = modelState === "ready" && models.length > 0;
  const changeConversationMode = (next: ConversationMode) => {
    if (sending || next === mode || !canSendMode(next, reasonSupported, workSupported)) return;
    setMode(next);
    if (!activeConversationId && messages.length === 0) return;
    setActiveConversationId("");
    setMessages([]);

  };
  const renderComposer = (landing = false) => pgDataOnly ? <p className="composer-caption" role="status">PostgreSQL deneme alanında model çalıştırma henüz kapalı. Mevcut sohbetler ve projeler kullanılabilir.</p> : <Composer key={activeConversationId+":"+activeProjectId+":"+mode+":"+selectedModel+":"+workspaceEpoch}
    projectId={activeProjectId} filesEnabled={permissions.includes("files.preview")} researchEnabled={permissions.includes("research.configure")}
    landing={landing}
    csrf={csrf}
    draft={draft}
    onDraft={setDraft}
    mode={mode}
    onMode={changeConversationMode}
    model={selectedModel}
    models={models}
    modelState={modelState}
    busy={sending}
    onSelectModel={setSelectedModel}
    canOpenModelCenter={permissions.includes("models.select")}
    permissions={permissions}
    onModelActivated={()=>setReloadModels(old=>old+1)}
    onOpenModelCatalog={()=>{if(canManage){setManagementTab(canAdmin?"models":"catalog");setManagementOpen(true);}}}
    onOpenModelEngine={()=>{if(canManage&&permissions.includes("models.portable")){setManagementTab("engine");setManagementOpen(true);}}}
    reasonSupported={reasonSupported} workSupported={workSupported}
    onRetryModels={() => setReloadModels((old) => old + 1)}
    onSend={(files,notes,generation,knowledge) => { void sendMessage(undefined,files,notes,generation,knowledge); }}
  />;

  return (
    <div className={`app-shell ow-shell${sidebarCollapsed ? " ow-collapsed" : ""}${section === "Sohbet" && studio.wide && studio.open ? " ow-with-studio" : ""}${preferences.chat_bubbles ? " ow-chat-bubbles" : ""}${section === "Ayarlar" ? " ow-settings-open" : ""}`}>
      <ChatSidebar section={managementOpen&&canManage?"Admin Paneli":section} username={preferences.display_name || username} selected={activeConversationId} csrf={csrf} canAdmin={canAdmin} permissions={permissions} ownerMaintenance={ownerMaintenance} calendarDue={calendarGranted?calendarDue:0}
        entries={conversations} loading={memoryStatus === "loading"}
        unavailable={memoryStatus === "failed"} busy={sending}
        collapsed={sidebarCollapsed} mobileOpen={mobileSidebarOpen}
        onToggle={() => setSidebarCollapsed((old) => !old)}
        onCloseMobile={() => setMobileSidebarOpen(false)}
        onNew={newConversation} onOpen={(chat) => { void openConversation(chat); }}
        onRename={(chat, title) => updateConversation(chat, { title })}
        onTogglePin={async (chat) => { await updateConversation(chat, { pinned: !chat.pinned }); }}
        onArchive={async (chat) => { await updateConversation(chat, { archived: !chat.archived }); }}
        onExport={async (chat) => { await exportConversation(chat); }}
        onDelete={(chat) => { setDeleteError(""); setDeleteTarget(chat); }}
        onEditSummary={chat=>{setSummaryProposal(null);setSummaryTarget(chat);}}
        onMoveToProject={(chat) => {
          setMoveTarget(chat);
          setMoveProjectId(chat.project_id ?? "");
          setMoveError("");
        }}
        projects={projects} projectsLoading={projectsLoading} projectsError={projectsError}
        selectedProjectId={selectedProjectId} onSelectProject={selectProject}
        onNewProject={() => setProjectCreateOpen(true)}
        onNewProjectChat={newProjectConversation}
        onProjectAction={(project, action) => setProjectDialog({ project, action })}
        onProjectPin={(project) => { void toggleProjectPin(project); }}
        onNavigate={(next) => {
          const required: Record<Section, string> = {"Sohbet":"chat.use","Projeler":"projects.view","Hafıza":"memory.view",
            "Görevler":"work.plan","Dosyalar":"files.preview","Skills":"skills.preview","Bilge Görevleri":"bilge.tasks",
            "Ayarlar":"settings.personal","Admin Paneli":"admin.panel.view"};
          if (next === "Admin Paneli") { if (canManage) {setManagementTab("overview");setManagementOpen(true);} }
          else if (permissions.includes(required[next])||(next==="Görevler"&&calendarGranted)) setSection(next);
        }}
        onProfile={() => { if (permissions.includes("settings.personal")) { setSettingsTab("Hesap"); setSection("Ayarlar"); } }}
        onAppearance={(returnFocus) => { appearanceReturnFocus.current = returnFocus; setAppearanceOpen(true); }}
        onLogout={onLogout} theme={theme} onThemeChange={onThemeChange} />
      {appearanceOpen && <AppearanceDialog appearance={appearance} onDismiss={() => {
        setAppearanceOpen(false);
        requestAnimationFrame(() => appearanceReturnFocus.current?.focus());
      }}/>}
      <main className={`main-area ow-main${section === "Sohbet" && messages.length === 0 ? " ow-home-active" : ""}`}>
        {(pgDataOnly || pgModel) && <p className="composer-caption" role="status">Ayrı PostgreSQL deneme alanı · Mevcut SQLite verilerine dokunulmaz. {pgDataOnly ? "Model ve sistem yönetimi kapalı." : "Yerel model seçimi açık; sistem yönetimi kapalı."} {permissions.includes("knowledge.manage") ? "PDF bilgi tabanı Yönetim Merkezi’nde kullanılabilir." : "PDF bilgi tabanı kapalı."} {permissions.includes("knowledge.ocr.preview") ? "Seçili PNG için yerel OCR önizlemesi açık." : "OCR kapalı."} {permissions.includes("knowledge.ocr.pdf_preview") ? " Seçili metinsiz PDF sayfası için OCR açık." : ""} {permissions.includes("workspace.backup") ? "Boş çalışma alanına onaylı yedek geri yükleme açık." : "Çalışma alanı geri yükleme kapalı."}</p>}
        {calendarGranted&&calendarDue>0&&section!=="Görevler"&&section!=="Ayarlar"&&<div className="nova-calendar-notice" role="region" aria-label="Hatırlatma bildirimi">
          <span role="status">Son kontrolde zamanı gelen {calendarDue} hatırlatma var.</span>
          <button type="button" onClick={()=>{setSection("Görevler");setMobileSidebarOpen(false);}}>Görevleri aç</button>
        </div>}
        {section === "Sohbet" && messages.length === 0 && !pgDataOnly && (
          <div className="nova-home-modes" role="group" aria-label="Sohbet veya çalışma">
            <button type="button" className={mode === "Work" ? "" : "active"}
              aria-pressed={mode !== "Work"} disabled={sending}
              onClick={() => changeConversationMode("Auto")}>Sohbet</button>
            <button type="button" className={mode === "Work" ? "active" : ""}
              aria-pressed={mode === "Work"} disabled={sending || !workSupported} onClick={() => changeConversationMode("Work")} title="Plan taslağı; yürütme kapalı">Çalışma</button>
          </div>
        )}
        <header className={`top-bar ow-top-bar${section === "Sohbet" ? " ow-chat-top-bar" : ""}`}>
          <div className="ow-top-left">
            <button type="button" className="ow-mobile-menu"
              aria-label="Sohbet menüsünü aç"
              aria-expanded={mobileSidebarOpen}
              onClick={() => { if (sidebarCollapsed) setSidebarCollapsed(false); setMobileSidebarOpen((old) => !old); }}>☰</button>
            {section !== "Sohbet" && <h1 className="ow-section-title">{section === "Skills" ? "Beceriler" : section}</h1>}
          </div>
        </header>
        {sidebarNotice && <div className="chat-error nova-sidebar-notice" role="alert">
          {sidebarNotice} <button type="button" onClick={() => setSidebarNotice("")}>Kapat</button>
        </div>}
        {section === "Sohbet" ? (
          <>
            <div className="nova-studio-toolbar">
              <button id="nova10-studio-toggle" type="button" aria-expanded={studio.open}
                aria-controls={studio.open?"nova10-studio-panel":undefined}
                onClick={studio.toggle}>{studio.open?"Odak moduna geç":"Studio panelini aç"}</button>
            </div>
            <div className="ow-chat-context">
              <span>{activeConversationId ? "Kayıtlı konuşma" : "Yeni konuşma"}</span>
              <span aria-hidden="true">·</span>
              <span>{chatModeLabel(mode)}</span>
              {activeProjectId && <>
                <span aria-hidden="true">·</span>
                <span>Proje: {projects.find((project) => project.id === activeProjectId)?.name ?? "Proje"}</span>
                {projects.find(p=>p.id===activeProjectId)?.preferred_model && <span>Tercih: {projects.find(p=>p.id===activeProjectId)?.preferred_model} · Etkin: {selectedModel||"Yok"}</span>}
              </>}
              <span aria-hidden="true">·</span>
              <span>{memoryStatus === "ready" ? "yerel veritabanına kaydedilir" :
                memoryStatus === "loading" ? "Sohbet geçmişi yükleniyor" : "Geçmiş bağlantısı yok"}</span>
            </div>
            {activeConversationId && conversations.find(c=>c.id===activeConversationId) && <div className="nova-variant-tools">
              {conversations.find(c=>c.id===activeConversationId)?.fork_source_id && <span>
                Kaynak sohbetten kopyalanan mesaj: {conversations.find(c=>c.id===activeConversationId)?.fork_count}.
                {conversations.find(c=>c.id===conversations.find(c=>c.id===activeConversationId)?.fork_source_id) && <button type="button" disabled={sending} onClick={()=>{const source=conversations.find(c=>c.id===conversations.find(c=>c.id===activeConversationId)?.fork_source_id); if(source)void openConversation(source);}}>Kaynak sohbeti aç</button>}
              </span>}
              <button type="button" disabled={sending} onClick={()=>{const c=conversations.find(c=>c.id===activeConversationId);if(c){setTagTarget(c);setTagDraft(c.tags.join(", "));setTagError("");}}}>Etiketleri düzenle</button>
              <span>{conversations.find(c=>c.id===activeConversationId)?.tags.join(" · ")}</span>
            </div>}
            {tagTarget && tagTarget.id===activeConversationId && <form className="nova-variant-tools" onSubmit={e=>{e.preventDefault();const values=tagDraft.split(",").map(x=>x.trim()).filter(Boolean);void updateConversation(tagTarget,{tags:values}).then(ok=>{if(ok){setTagTarget(null);setTagError("");}else setTagError("Etiketler kaydedilemedi.");});}}>
              <label>Etiketler (virgülle ayır)<input aria-label="Sohbet etiketleri" maxLength={280} value={tagDraft} onChange={e=>setTagDraft(e.target.value)}/></label>
              <button type="submit" disabled={sending}>Etiketleri kaydet</button><button type="button" onClick={()=>setTagTarget(null)}>Vazgeç</button>{tagError&&<span role="alert">{tagError}</span>}
            </form>}
            {messages.length === 0 ? (
              <div className="nova-home">
                <div className="nova-home-inner">
                  <h2>{preferences.display_name?.trim() ? `Merhaba, ${preferences.display_name.trim()}.` : "Merhaba."} Nasıl yardımcı olayım?</h2>
                  {activeProjectId && <p className="nova-home-project-context">
                    <span aria-hidden="true">▣</span> {projects.find((project) => project.id === activeProjectId)?.name ?? "Proje"} içinde yeni sohbet
                  </p>}
                  {renderComposer(true)}

                  {chatError && <div className="chat-error" role="alert">{chatError}</div>}
                  {!activeConversationId && !activeProjectId && chatReady && !draft.trim() && <div className="nova-home-shortcuts" aria-label="Başlangıç önerileri">
                    {suggestions.map((item) => (
                      <button type="button" key={item.title} className="nova-home-shortcut"
                        onClick={() => setDraft(item.prompt)}>
                        <span className="nova-home-shortcut-icon" aria-hidden="true">{item.symbol}</span>
                        <span className="nova-home-shortcut-title">{item.title}</span>
                      </button>
                    ))}
                  </div>}
                </div>
              </div>            ) : (
              <div className="chat-transcript" aria-live="polite" aria-label="Yerel sohbet mesajları">
                {messages.map((message, index) => (
                  <article key={index} className={message.role === "user" ? "chat-item chat-user" : "chat-item chat-assistant"}>
                    <div className="ow-message-meta">
                      <span className="ow-message-avatar" aria-hidden="true">{message.role === "user" ? username.slice(0, 1).toUpperCase() : <img src="/assets/nova10.svg" alt="" />}</span>
                      <div className="chat-item-label">{message.role === "user" ? "Sen" : "Nova10"} <small>· {message.autoSelected ?
                        "Otomatik → " + (message.mode === "Ask" ? "Sohbet" : message.mode === "Reason" ? "Reason" : "Seçiliyor") :
                        message.mode === "Ask" ? "Sohbet" : message.mode === "Auto" ? "Otomatik" : message.mode}</small></div>
                    </div>
                    {!!message.noteRefs?.length&&<div className="nova-chat-file-labels" aria-label="Bu mesajın not kaynakları">{message.noteRefs.map(n=><span key={n.id}>{n.title} · {n.excerpt_bytes} bayt{n.truncated?" (kısmi referans)":""}</span>)}</div>}
                    {!!message.fileRefs?.length&&<div className="nova-chat-file-labels" aria-label="Bu mesajın dosya kaynakları">{message.fileRefs.map(f=><span key={f.id}>{f.name} · {f.excerpt_bytes} bayt{f.truncated?" (kısmi referans)":""}</span>)}</div>}
                    {message.role === "assistant" && message.mode === "Reason" &&
                      <p className="nova-reasoning-unavailable">Reason · yalnızca modelin son yanıtı kaydedilir.</p>}
                    {message.role === "assistant" && message.mode === "Work" ? <DraftContent content={message.content}/> : <RichMessage content={message.content} coding={message.role==="assistant" && !message.completionStatus && activeConversationId && !sending && permissions.includes("coding.save") ? {csrf,conversation:activeConversationId,runQa:permissions.includes("coding.run.qa")} : undefined} />}
                    {message.completionStatus==="length"&&<div className="chat-error" role="status">
                      <strong>Yanıt yarıda kaldı.</strong> Model yanıt uzunluğu sınırına ulaştı. Oluşturulan bölüm kaydedildi.
                      {index===messages.length-1&&activeConversationId&&!sending&&!conversations.find(c=>c.id===activeConversationId)?.archived&&
                      <button type="button" onClick={()=>{
                        if(draft.trim()){setChatError("Mevcut taslağını önce gönder veya temizle.");return;}
                        setDraft("Kaldığın yerden devam et. Önceki yanıtı tekrarlama.");
                        document.getElementById("nova10-draft")?.focus();
                      }}>Devam etme isteği hazırla</button>}
                    </div>}
                    {message.knowledgeCitation&&<details className="nova-knowledge-citation" open>
                      <summary>Belge kaynağı · sayfa {message.knowledgeCitation.ref.page} · revizyon {message.knowledgeCitation.ref.revision}</summary>
                      <p>{message.knowledgeCitation.text}</p>
                      <small>Geçmiş kaynak kimliği; güncel belgeye erişim izni değildir.</small>
                    </details>}
                    <button type="button" className="ow-copy" title="Mesajı kopyala"
                      aria-label={message.role === "user" ? "Soruyu kopyala" : "Yanıtı kopyala"}
                      onClick={() => {
                        if (!navigator.clipboard?.writeText) { setChatError("Pano kullanılamıyor. Mesajı seçip elle kopyala."); return; }
                        void navigator.clipboard.writeText(message.content+(message.knowledgeCitation?"\n\n"+message.knowledgeCitation.text:""))
                          .then(() => setCopiedIndex(index))
                          .catch(() => setChatError("Mesaj kopyalanamadı. Tarayıcının pano iznini kontrol edin."));
                      }}>{copiedIndex === index ? "✓ Kopyalandı" : "⧉ Kopyala"}</button>
                    {mode!=="Work" && activeConversationId && !sending && !conversations.find(c=>c.id===activeConversationId)?.archived && <div className="nova-variant-tools">
                      {message.role==="user" ? <button type="button" onClick={()=>void forkConversation("edit",index)}>Yeni dalda düzenle</button> : <>
                        <button type="button" onClick={()=>void forkConversation("regenerate",index-1)}>Yeni dalda yeniden yanıtla</button>
                        <button type="button" onClick={()=>void forkConversation("fork",index)}>Buradan dallandır</button>
                        {index===messages.length-1&&conversations.find(c=>c.id===activeConversationId)?.fork_kind==="continue"&&<button type="button" onClick={()=>void useSummaryResponse(index)}>Yanıtı kaynak sohbet özeti olarak düzenle</button>}
                      </>}
                    </div>}
                  </article>
                ))}
                {workJobId && <button type="button" onClick={async () => {
                    try {
                      const res = await fetch("/api/chat/"+workJobId+"/cancel", {method:"POST",credentials:"same-origin",
                        headers:{"Content-Type":"application/json","X-Nova10-CSRF":csrf},body:"{}"});
                      if (!res.ok) throw new Error();
                    } catch { setChatError("İptal doğrulanamadı. İşlem durumu izleniyor."); }
                  }}>Plan taslağını iptal et</button>}
                {sending && <div className="chat-thinking" role="status">Model yükleniyor veya yanıt üretiyor · {waitSeconds} sn. İşlem devam ediyor…</div>}
                <div ref={lastMessageRef} />
              </div>
            )}
            {activeConversationId&&mode!=="Work"&&messages.length>=2&&messages.length%2===0&&!sending&&<div className="nova-variant-tools"><button type="button" onClick={()=>void forkConversation("continue",messages.length-1,true)}>Son mesajlardan özet taslağı oluştur</button><span>Son 14 mesajı yeni sohbete kopyalar; seçili modelle gönder ve onayla. Geçmiş silinmez.</span></div>}
            {activeConversationId && mode!=="Work" && messages.length >= 24 && (
              <div className="chat-error" role="status">
                <strong>Uzun sohbet</strong> · Sohbeti yeni bir konuşmada sürdürebilirsin.
                Son 14 mesaj yeni sohbete kopyalanır. Kaynak sohbet ve proje bağlantısı korunur.
                <button type="button" disabled={sending} onClick={() => { void continueInNewConversation(); }}>
                  Yeni sohbette devam et
                </button>
              </div>
            )}
            {messages.length > 0 && chatError && <div className="chat-error" role="alert">{chatError}</div>}
            {messages.length > 0 && renderComposer()}
          </>
        ) : section === "Projeler" ? (
          <ProjectsPanel csrf={csrf} filesEnabled={permissions.includes("files.preview")} projects={projects} selectedId={selectedProjectId}
            conversations={conversations} loading={projectsLoading} error={projectsError}
            modelReady={chatReady} reasonSupported={reasonSupported} workSupported={workSupported} sending={sending}
            onCreate={() => setProjectCreateOpen(true)} onSelect={selectProject}
            onNewChat={newProjectConversation}
            onSubmitPrompt={(id, question, messageMode) => {
              if (pgDataOnly || (pgModel && isLocalClock(question,messageMode)) || sending || (!isLocalClock(question,messageMode) && (!chatReady || !selectedModel)) || !canSendMode(messageMode, reasonSupported, workSupported) || !fitsChatMessage(question)) return false;
              void sendMessage({ projectId: id, question, messageMode });
              return true;
            }}
            onOpenChat={(chat) => { void openConversation(chat); }}
            onProjectAction={(project, action) => setProjectDialog({ project, action })}
            onProjectPin={(project) => { void toggleProjectPin(project); }} />
        ) : section === "Hafıza" ? (
          memoryGranted ? <section className="nova-memory-page" aria-label="Proje hafızası">
            <h2>Proje hafızası</h2>
            <p>İzinli kayıtları yönet. Bu panel, açık sohbet veya proje klasörü seçimine göre izin genişletmez; kayıtlar modele otomatik gönderilmez.</p>
            <MemoryManager csrf={csrf} onPermissionCheck={onRefreshPermissions} />
          </section> : <div className="empty-page" role="alert">Hafıza izni artık geçerli değil.</div>
        ) : section === "Dosyalar" ? (
          permissions.includes("files.preview") ? <FilesPanel csrf={csrf} projects={projects} intakeTransfer={allowedTransfer} onIntakeHandled={()=>setIntakeTransfer(null)} intakePng={intakePng} intakePdf={intakePdf}/> : <div role="alert">Dosya erişimi yok.</div>
        ) : section === "Skills" ? (
          permissions.includes("skills.preview") ? <SkillsPanel key={csrf} csrf={csrf}/> : <div role="alert">Beceri kataloğu erişimi yok.</div>
        ) : section === "Görevler" ? (
          <>{calendarGranted&&<CalendarPanel key={csrf} csrf={csrf} onNoticeRefresh={onRefreshPermissions}/>}{workGranted&&<TasksPanel csrf={csrf} canCreate={workSupported && !sending} canOpen={!sending}
            onCreate={()=>{void createEmptyConversation("", "Work");}}
            onOpen={(id)=>{void readConversationList().then(rows=>{
              const chat=rows.find(row=>row.id===id);
              if(chat) void openConversation(chat);
              else setSidebarNotice("Görev sohbeti bulunamadı.");
            }).catch(()=>setSidebarNotice("Görev sohbeti okunamadı."));}} />}</>
        ) : section === "Bilge Görevleri" ? (
          bilgeGranted ? <BilgeTasks key={csrf} csrf={csrf} onModels={canManage&&permissions.includes("models.providers")?()=>{setManagementTab("providers");setManagementOpen(true);}:undefined}/> : <div role="alert">Bilge görevi erişimi yok.</div>
        ) : section === "Ayarlar" ? (
          <SettingsCenter tab={settingsTab} onTab={setSettingsTab}
            onClose={() => {setMobileSidebarOpen(false); setSection("Sohbet");}}
            appearance={appearance}
            username={username} csrf={csrf} onOpenEngine={()=>{if(canManage){setManagementTab("engine");setManagementOpen(true);}}}
            onOpenCatalog={()=>{if(canManage){setManagementTab(canAdmin?"models":"catalog");setManagementOpen(true);}}} preferences={preferences}
            available={preferencesReady} models={models} reasonSupported={reasonSupported} workSupported={workSupported} permissions={permissions}
            modelBusy={sending} onModelActivated={() => setReloadModels((old) => old + 1)}
            conversations={conversations.length}
            onSave={savePreferences}
            onRefreshPermissions={onRefreshPermissions} onBackupRestored={()=>setWorkspaceEpoch(n=>n+1)} onPasswordChanged={onReauthRequired} />
        ) : null}
      </main>
      {managementOpen&&canManage&&<ManagementDialog onDismiss={()=>setManagementOpen(false)}>
        <AdminPanel csrf={csrf} canAdmin={canAdmin} permissions={permissions} ownerMaintenance={ownerMaintenance} ownerMaintenanceAdvice={ownerMaintenanceAdvice} ownerMaintenanceHistory={ownerMaintenanceHistory} ownerMaintenanceScheduler={ownerMaintenanceScheduler} tab={managementTab}
          onTab={setManagementTab} onClose={()=>setManagementOpen(false)} returnToChat={section==="Sohbet"} modelBusy={sending}
          onOpenSelection={()=>{if(settingsGranted){setManagementOpen(false);setSettingsTab("Genel");setSection("Ayarlar");}}}
          onModelsInstalled={() => setReloadModels((old) => old + 1)} onIntake={intakeAllowed?openIntake:undefined} />
      </ManagementDialog>}
      {projectCreateOpen && <ProjectCreateDialog onClose={() => setProjectCreateOpen(false)}
        onCreate={submitProject} />}
      {projectDialog && <ProjectActionDialog key={projectDialog.project.id + projectDialog.action}
        project={projectDialog.project} action={projectDialog.action} activeModel={chatReady && permissions.includes("models.select") ? selectedModel : ""}
        conversationCount={conversations.filter((chat) => chat.project_id === projectDialog.project.id).length}
        onClose={() => setProjectDialog(null)}
        onSave={(name, description, summary, instructions, preferredModel) => saveProjectDetails(projectDialog.project, name, description, summary, instructions, preferredModel)}
        onDelete={() => deleteProjectFolder(projectDialog.project)} />}
      {summaryTarget && <ChatSummaryDialog key={summaryTarget.id}
        chat={{ id: summaryTarget.id, title: summaryTarget.title }} csrf={csrf} proposal={summaryProposal}
        onClose={() => setSummaryTarget(null)}
        onSaved={() => { void readConversationList().then(setConversations)
          .catch(() => setMemoryStatus("failed")); }} />}
      {moveTarget && <div className="nova-modal-backdrop" role="presentation">
        <div className="nova-confirm-dialog" role="dialog" aria-modal="true"
          aria-labelledby="nova-move-title" aria-describedby="nova-move-desc">
          <h2 id="nova-move-title">Sohbeti projeye taşı</h2>
          <p id="nova-move-desc"><strong>{moveTarget.title}</strong> sohbetinin mesajları korunur.
            Yalnızca bağlı olduğu proje değişir.</p>
          <label htmlFor="nova-move-project" className="nova-move-project-label">Hedef proje</label>
          <select id="nova-move-project" className="nova-move-project-select"
            value={moveProjectId} onChange={(event) => setMoveProjectId(event.target.value)}>
            <option value="">Projesiz sohbetler</option>
            {projects.map((project) => (
              <option key={project.id} value={project.id}>{project.name}</option>
            ))}
          </select>
          {moveError && <p role="alert" className="nova-project-dialog-error">{moveError}</p>}
          <div className="nova-confirm-actions">
            <button type="button" disabled={movingConversation} onClick={() => setMoveTarget(null)}>Vazgeç</button>
            <button type="button" disabled={movingConversation || sending || (moveProjectId || null) === moveTarget.project_id}
              onClick={() => { void moveConversationToProject(); }}>Taşı</button>
          </div>
        </div>
      </div>}
      {deleteTarget && <div className="nova-modal-backdrop" role="presentation">
        <div className="nova-confirm-dialog" role="alertdialog" aria-modal="true"
          aria-labelledby="nova-delete-title" aria-describedby="nova-delete-description">
          <div className="nova-confirm-symbol" aria-hidden="true">!</div>
          <h2 id="nova-delete-title">Sohbet silinsin mi?</h2>
          <p id="nova-delete-description"><strong>{deleteTarget.title}</strong> adlı sohbet ve mesajları kalıcı olarak silinecek. Bu işlem geri alınamaz.</p>
          {deleteError && <p role="alert" className="nova-project-dialog-error">{deleteError}</p>}
          <div className="nova-confirm-actions">
            <button type="button" disabled={deleting} onClick={() => setDeleteTarget(null)}>Vazgeç</button>
            <button type="button" className="nova-confirm-danger" disabled={deleting}
              onClick={() => { void deleteConversation(); }}>{deleting ? "Siliniyor…" : "Sohbeti sil"}</button>
          </div>
        </div>
      </div>}
      {section==="Sohbet"&&studio.open&&<StudioPanel wide={studio.wide} model={selectedModel} modelReady={chatReady}
        project={activeProjectId?projects.find(p=>p.id===activeProjectId)?.name??"Proje":null} sources={studioSources(messages)}
        onDismiss={()=>{studio.close();requestAnimationFrame(()=>document.getElementById("nova10-studio-toggle")?.focus());}}>
        {mode==="Work"&&messages.length>0&&<WorkPanel selected={tab} onSelect={setTab} modelReady={chatReady}
          latestWorkPlan={latestWorkPlan} busy={sending||!workSupported} onRevise={()=>{
            setDraft("Planı şu şekilde güncelle: ");
            if(!studio.wide)studio.close();
            requestAnimationFrame(()=>document.getElementById("nova10-draft")?.focus());
          }}/>}
      </StudioPanel>}
    </div>
  );
}

type Auth =
  | { state: "loading" }
  | { state: "signed-out"; setupRequired: boolean; desktopHandoff: boolean }
  | { state: "signed-in"; username: string; csrf: string; role: "user" | "admin"; permissions: string[]; workspaceReady: boolean; ownerMaintenance:boolean; ownerMaintenanceAdvice:boolean; ownerMaintenanceHistory:boolean; ownerMaintenanceScheduler:boolean; calendarDue:number }
  | { state: "unavailable" };

export function App() {
  const appearance = useAppearance();
  const theme = appearance.effective.theme;
  const setTheme = appearance.selectTheme;
  const [auth, setAuth] = useState<Auth>({ state: "loading" });
  const handoffRef = useRef<Promise<string | null> | null>(null);
  useLayoutEffect(() => {
    // Fragment is removed before exchange; share one promise across StrictMode.
    if (handoffRef.current === null) handoffRef.current = startDesktopHandoff();
    // Runs before useEffect/network requests and is repeat-safe in StrictMode.
    if (consumeRecoveryLink()) redactRecoveryFragment();
  }, []);
  const [version, setVersion] = useState(0);
  const [proof, setProof] = useState("");
  useLayoutEffect(() => {
    // A tray Open can target an existing local tab, not just a fresh document.
    const onHandoff = () => {
      if (!window.location.hash.startsWith("#nova10-pair=")) return;
      handoffRef.current = startDesktopHandoff();
      setVersion(v => v + 1);
    };
    window.addEventListener("hashchange", onHandoff);
    return () => window.removeEventListener("hashchange", onHandoff);
  }, []);
  const refreshPermissions = useCallback(() => setVersion(v => v + 1), []);
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timer = window.setTimeout(() => controller.abort(), 12000);
    const load = async () => {
      try {
        const desktopProof = await handoffRef.current;
        if (!active) return;
        if (desktopProof) {
          handoffRef.current = Promise.resolve(null);
          setProof(desktopProof);
          return;
        }
        const response = await fetch("/api/auth/me", {
          credentials: "same-origin", cache: "no-store", signal: controller.signal,
          headers: { Accept: "application/json", "X-Nova10-CSRF": proof },
        });
        if (!response.ok) throw new Error("AUTH_UNAVAILABLE");
        const raw: unknown = await response.json();
        if (typeof raw !== "object" || raw === null || !("ok" in raw) || raw.ok !== true ||
            !("product" in raw) || raw.product !== "nova10")
          throw new Error("INVALID_AUTH");
        if ("authenticated" in raw && raw.authenticated === true &&
            "username" in raw && typeof raw.username === "string" &&
            "csrf" in raw && typeof raw.csrf === "string" && raw.csrf === proof &&
            "role" in raw && (raw.role === "user" || raw.role === "admin") &&
            "permissions" in raw && Array.isArray(raw.permissions) &&
            raw.permissions.length <= 20 &&
            raw.permissions.every((item) => typeof item === "string" && item.length <= 64)) {
          if (active) setAuth({ state: "signed-in", username: raw.username,
            csrf: raw.csrf, role: raw.role, permissions: raw.permissions,
            ownerMaintenance:"owner_maintenance" in raw && raw.owner_maintenance === true,
            ownerMaintenanceScheduler:"owner_maintenance" in raw && raw.owner_maintenance===true && "owner_maintenance_scheduler" in raw && raw.owner_maintenance_scheduler===true,
            ownerMaintenanceHistory:"owner_maintenance" in raw && raw.owner_maintenance === true && "owner_maintenance_history" in raw && raw.owner_maintenance_history === true,
            ownerMaintenanceAdvice:"owner_maintenance" in raw && raw.owner_maintenance === true && "owner_maintenance_advice" in raw && raw.owner_maintenance_advice === true,
            calendarDue:calendarNoticeCount("calendar_notice" in raw?raw.calendar_notice:null,raw.permissions),
            workspaceReady: "workspace_ready" in raw && raw.workspace_ready === true });
        } else if ("authenticated" in raw && raw.authenticated === false) {
          if (active) setAuth({ state: "signed-out", setupRequired:
            "setup_required" in raw && raw.setup_required === true,
            desktopHandoff: "desktop_handoff" in raw && raw.desktop_handoff === true });
        } else throw new Error("INVALID_AUTH_STATE");
      } catch {
        if (active) setAuth({ state: "unavailable" });
      } finally {
        window.clearTimeout(timer);
      }
    };
    void load();
    return () => { active = false; controller.abort(); window.clearTimeout(timer); };
  }, [version, proof]);

  useEffect(() => {
    if (!proof) return;
    const timer = window.setInterval(() => setVersion((v) => v + 1), 30000);
    return () => window.clearInterval(timer);
  }, [proof]);

  const logout = async () => {
    if (auth.state !== "signed-in") return;
    try {
      const response = await fetch("/api/auth/logout", {
        method: "POST", credentials: "same-origin",
        headers: { "X-Nova10-CSRF": auth.csrf },
      });
      if (!response.ok) throw new Error("LOGOUT_FAILED");
      setProof("");
      setVersion((v) => v + 1);
    } catch {
      // An unsuccessful server-side revocation must never appear as a logout.
      setVersion((v) => v + 1);
    }
  };

  if (auth.state === "loading") {
    return <main className="login-shell"><p role="status">Yerel oturum doğrulanıyor…</p></main>;
  }
  if (auth.state === "unavailable") {
    return <main className="login-shell"><div className="login-card">
      <h1>Giriş servisine erişilemiyor</h1>
      <p>NOVA10 oturum servisi henüz bağlanmadı veya doğrulanamadı. Yetkili işlem açılmadı.</p>
      <button type="button" onClick={() => setVersion((v) => v + 1)}>Tekrar bağlan</button>
    </div></main>;
  }
  if (auth.state === "signed-out") {
    return <LocalLogin theme={theme} onThemeChange={setTheme} setupRequired={auth.setupRequired} desktopHandoff={auth.desktopHandoff}
      onRefresh={() => setVersion((v) => v + 1)}
      onAuthenticated={(value) => { setProof(value); setVersion((v) => v + 1); }} />;
  }
  if (!auth.workspaceReady) {
    return <main className="login-shell"><div className="login-card">
      <h1>NOVA10 oturumu eşleştirildi</h1>
      <p>Sohbet, proje ve hafıza API'leri henüz bağlı değil. Bu oturum çalışma veya yönetim yetkisi vermez.</p>
      <button type="button" onClick={() => setVersion((v) => v + 1)}>Oturumu kontrol et</button>
      <button type="button" onClick={() => { void logout(); }}>Çıkış yap</button>
    </div></main>;
  }
  return <Workspace key={auth.username} username={auth.username} csrf={auth.csrf}
    canAdmin={auth.role === "admin" && auth.permissions.includes("admin.panel.view")}
    permissions={auth.permissions} ownerMaintenance={auth.ownerMaintenance} ownerMaintenanceAdvice={auth.ownerMaintenanceAdvice} ownerMaintenanceHistory={auth.ownerMaintenanceHistory} ownerMaintenanceScheduler={auth.ownerMaintenanceScheduler} calendarDue={auth.calendarDue}
    appearance={appearance}
    onLogout={() => { void logout(); }}
    onRefreshPermissions={refreshPermissions}
    onReauthRequired={() => { setProof(""); setVersion((v) => v + 1); }} />;
}
