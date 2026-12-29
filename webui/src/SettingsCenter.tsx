// Dosya Yolu: REPO_ROOT/webui/src/SettingsCenter.tsx
// Amac: Nova10 profil/kisisel ayarlar paneli, Open WebUI bilgi mimarisini ornek alir
// Modul - View TypeScript React
// Version: 0.7.1-preview
// Aciklama: Hesap tercihleri mevcut API'den; gorunum yalniz tarayiciya ozeldir
// Bagimli Oldugu Katman: App | AppearanceSettings | local-auth

import { useEffect, useRef, useState } from "react";
import { ModelDownloads } from "./ModelDownloads";
import { AppearanceSettings } from "./AppearanceSettings";
import { MemoryManager } from "./MemoryManager";
import { TimeContext } from "./TimeContext";
import { RecoveryEmailSettings } from "./RecoveryEmailSettings";
import { WorkspaceBackup } from "./WorkspaceBackup";
import { SmtpSettings } from "./SmtpSettings";
import type { AppearanceControls } from "./useAppearance";

export type SettingsTab = "Model Kataloğu" | "Genel" | "Arayüz" | "Hesap" | "Veriler" | "Kişiselleştirme" | "SMTP" | "Hakkında";
export type UserPreferences = {
  display_name: string;
  default_model: string;
  ui_scale: 100 | 110 | 125 | 150;
  chat_bubbles: boolean;
  assistant_prompt: string;
};
export const DEFAULT_PREFERENCES: UserPreferences = {
  display_name: "", default_model: "", ui_scale: 100, chat_bubbles: false, assistant_prompt: "",
};
export function isPreferences(value: unknown): value is UserPreferences {
  if (typeof value !== "object" || value === null) return false;
  const obj = value as Record<string, unknown>;
  return typeof obj.display_name === "string" && obj.display_name.length <= 64 &&
    typeof obj.default_model === "string" && obj.default_model.length <= 128 &&
    [100, 110, 125, 150].includes(Number(obj.ui_scale)) &&
    typeof obj.ui_scale === "number" && typeof obj.chat_bubbles === "boolean" &&
    typeof obj.assistant_prompt === "string" && new TextEncoder().encode(obj.assistant_prompt).length <= 2048;
}

type Props = {
  tab: SettingsTab;
  onTab: (value: SettingsTab) => void;
  onClose: () => void;
  appearance: AppearanceControls;
  username: string;
  csrf: string;
  canAdmin: boolean;
  preferences: UserPreferences;
  available: boolean;
  models: string[];
  reasonSupported: boolean;
  workSupported: boolean;
  modelBusy: boolean;
  onModelActivated: () => void;
  permissions: string[];
  conversations: number;
  onSave: (patch: Partial<UserPreferences>) => Promise<boolean>;
  onPasswordChanged: () => void;
  onBackupRestored: () => void;
  onRefreshPermissions: () => void;
};

const TABS: { tab: SettingsTab; symbol: string; desc: string }[] = [
  { tab: "Genel", symbol: "◈", desc: "Model motoru ve etkin model" },
  { tab: "Model Kataloğu", symbol: "↓", desc: "Yerel model seç ve indir" },
  { tab: "Arayüz", symbol: "◫", desc: "Tema, yazı boyutu ve sohbet" },
  { tab: "Hesap", symbol: "◉", desc: "Profil ve güvenlik" },
  { tab: "Veriler", symbol: "▤", desc: "Yerel veriler" },
  { tab: "Kişiselleştirme", symbol: "✧", desc: "Sohbet talimatları ve hafıza" },
  { tab: "SMTP", symbol: "✉", desc: "Yönetici · kurtarma e-postaları" },
  { tab: "Hakkında", symbol: "ⓘ", desc: "Nova10 bilgileri" },
];

export function SettingsCenter({
  tab, onTab, onClose, appearance, username, csrf, canAdmin, preferences, available, models, reasonSupported, workSupported,
  conversations, onSave, onPasswordChanged, onBackupRestored, permissions, modelBusy, onModelActivated, onRefreshPermissions,
}: Props) {
  const modelAbort = useRef<AbortController | null>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  useEffect(() => () => modelAbort.current?.abort(), []);
  useEffect(() => { if (contentRef.current) contentRef.current.scrollTop = 0; }, [tab]);
  useEffect(() => {
    if ((tab === "SMTP" && !canAdmin) || (tab === "Model Kataloğu" && !permissions.includes("models.acquire"))) onTab("Genel");
  }, [tab, canAdmin, permissions, onTab]);
  const [installedModels, setInstalledModels] = useState<string[]>([]);
  const [chosenModel, setChosenModel] = useState("");
  const [loadingModels, setLoadingModels] = useState(false);
  const [modelNotice, setModelNotice] = useState("");
  const [displayName, setDisplayName] = useState(preferences.display_name);
  const [assistantPrompt, setAssistantPrompt] = useState(preferences.assistant_prompt);
  const promptBytes = new TextEncoder().encode(assistantPrompt.trim()).length;
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState("");
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  useEffect(() => setDisplayName(preferences.display_name), [preferences.display_name]);
  useEffect(() => setAssistantPrompt(preferences.assistant_prompt), [preferences.assistant_prompt]);

  const change = async (patch: Partial<UserPreferences>) => {
    if (saving || !available) return;
    setSaving(true); setNotice("");
    try {
      const saved = await onSave(patch);
      setNotice(saved ? "Tercih yerel çalışma alanına kaydedildi." : "Tercih kaydedilemedi; bağlantıyı kontrol et.");
    } finally { setSaving(false); }
  };

  const preparePortable = async (signal: AbortSignal) => {
    const read = async (start: boolean) => {
      const response = await fetch(start ? "/api/models/local/prepare" : "/api/models/local/portable", {
        method: start ? "POST" : "GET", credentials: "same-origin", cache: "no-store", signal,
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        ...(start ? { body: JSON.stringify({ confirm: true }) } : {}),
      });
      if (!response.ok) throw new Error("Portable Ollama oturumu doğrulanamadı. Yeniden eşleştirip dene.");
      const result = await response.json();
      if (result.ok !== true || typeof result.runtime !== "object" || result.runtime === null ||
          typeof result.runtime.phase !== "string") throw new Error("Ollama hazırlık durumu geçersiz.");
      return result.runtime;
    };
    let state = await read(true);
    const until = Date.now() + 3700_000;
    while (Date.now() < until) {
      if (signal.aborted) throw new Error("Hazırlık izleme kapatıldı.");
      if (state.phase === "ready") return;
      if (state.phase === "failed" || state.phase === "stopped") {
        const message: Record<string,string> = {
          OLLAMA_PORT_IN_USE: "11434 portu başka bir uygulama tarafından kullanılıyor. Mevcut Ollama'yı kapatıp yeniden dene; Nova10 onu kendiliğinden kapatmaz.",
          OLLAMA_DISK_SPACE: "Ollama motorunu indirmek ve açmak için Nova10'un diskinde yeterli boş alan yok.",
          OLLAMA_ARCHIVE_HASH: "İndirilen motorun SHA-256 değeri eşleşmedi; kurulmadı.",
          OLLAMA_PAYLOAD_HASH: "Motor dosyaları doğrulanamadı; kurulmadı.",
          OLLAMA_EXISTING_INVALID: "Mevcut portable motor doğrulanamadı. Dosyalar korunuyor.",
          OLLAMA_LEGACY_LAYOUT: "Eski Ollama klasörü bulundu. Nova10’u kapatıp ollama klasörünü runtime/ollama konumuna kopyalayın; mevcut dosyaları birleştirmeyin.",
          OLLAMA_PATH_REDIRECTED: "Motor klasörü başka bir konuma yönlendirilmiş; güvenli kurulum durduruldu.",
          OLLAMA_DOWNLOAD_UNAVAILABLE: "Resmî Ollama paketine ulaşılamadı. İnternet bağlantısını kontrol et.",
          OLLAMA_DOWNLOAD_TIMEOUT: "Ollama indirme zaman sınırı aşıldı; yeniden dene.",
          OLLAMA_READY_TIMEOUT: "Ollama işlemi zamanında hazır olamadı.",
          OLLAMA_PROCESS_LOST: "Portable Ollama işlemi durdu.",
        };
        throw new Error(message[String(state.error)] || "Portable Ollama hazırlanamadı. Mevcut dosyalar korunuyor.");
      }
      const phases: Record<string,string> = { checking:"Portable motor kontrol ediliyor…", downloading:"Ollama indiriliyor", verifying:"SHA-256 doğrulanıyor…", extracting:"Motor dosyaları açılıyor…", starting:"Ollama başlatılıyor…" };
      const ratio = Number(state.total) > 0 && Number.isFinite(Number(state.done)) ? Math.max(0, Math.min(100, Math.floor(Number(state.done) * 100 / Number(state.total)))) : null;
      setModelNotice((phases[state.phase] || "Ollama hazırlanıyor…") + (ratio !== null ? " %"+ratio : ""));
      await new Promise(resolve => window.setTimeout(resolve, 1000));
      state = await read(false);
    }
    throw new Error("İndirme izleme süresi doldu; modeli yeniden listeleyerek güncel durumu kontrol et.");
  };

  const modelAction = async (activate: boolean) => {
    if (loadingModels || modelBusy || (activate && !installedModels.includes(chosenModel))) return;
    setLoadingModels(true); setModelNotice("");
    const controller = new AbortController();
    modelAbort.current = controller;
    try {
      if (!activate && permissions.includes("models.portable")) await preparePortable(controller.signal);
      const response = await fetch(activate ? "/api/models/local/activate" : "/api/models/local/list", {
        method: "POST", credentials: "same-origin", cache: "no-store", signal: controller.signal,
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify(activate ? { model: chosenModel, confirm: true } : {}),
      });
      const raw = await response.json();
      if (!response.ok) {
        if (response.status === 429) throw new Error("Yanıt tamamlanmadan model değiştirilemez.");
        if (response.status === 403) throw new Error("Oturum veya model seçimi geçersiz. Yeniden eşleştirip modelleri listele.");
        if (raw.error === "MODEL_NOT_INSTALLED") throw new Error("Model değişmiş veya kaldırılmış. Kurulu modelleri yeniden listele.");
        if (raw.error === "MODEL_INVENTORY_LIMIT") throw new Error("Model envanteri desteklenen sınırı aşıyor.");
        if (raw.error === "PROVIDER_RESPONSE_INVALID") throw new Error("Ollama yanıtı geçersiz veya çok büyük.");
        if (raw.error === "PORTABLE_OLLAMA_NOT_READY") throw new Error("Portable Ollama hazır değil. Kurulu modelleri yeniden listele.");
        throw new Error("127.0.0.1:11434 üzerindeki Ollama servisine ulaşılamadı. Genel bölümünden portable motorun durumunu kontrol et.");
      }
      if (raw.ok !== true || !Array.isArray(raw.models) || raw.models.length > 64 ||
          !raw.models.every((m: unknown) => typeof m === "object" && m !== null && "name" in m &&
            typeof m.name === "string" && m.name.length <= 256)) throw new Error("Model listesi geçersiz.");
      const names: string[] = raw.models.map((m: {name: string}) => m.name);
      if (activate) {
        if (names.length !== 1 || names[0] !== chosenModel) throw new Error("Model etkinleştirmesi doğrulanamadı.");
        setModelNotice("Bu oturum için yerel model etkin. Sohbetler bölümüne geçebilirsin.");
        onModelActivated();
      } else {
        setInstalledModels(names); setChosenModel("");
        setModelNotice(names.length ? "Modeli seç ve etkinleştir." : permissions.includes("models.portable") ? "Portable Ollama hazır, fakat runtime/ollama/models içinde kurulu model yok. Model dosyaları otomatik indirilmez." : "Ollama yanıt verdi ancak kullanılabilir yerel model bulunamadı. Bulut veya geçersiz modeller gösterilmez.");
      }
    } catch (error) {
      if (!activate) { setInstalledModels([]); setChosenModel(""); }
      setModelNotice(error instanceof Error ? error.message : "Yerel model işlemi tamamlanamadı.");
    } finally { if (modelAbort.current === controller) modelAbort.current = null; setLoadingModels(false); }
  };

  const updatePassword = async () => {
    if (!oldPassword || newPassword.length < 12 || newPassword.length > 128 || newPassword !== confirm) {
      setNotice("Yeni parola 12–128 karakter olmalı ve iki kez aynı girilmeli.");
      return;
    }
    setSaving(true); setNotice("");
    try {
      const res = await fetch("/api/auth/password", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify({ current_password: oldPassword, new_password: newPassword }),
      });
      if (!res.ok) throw new Error("Mevcut parola yanlış veya değişiklik reddedildi.");
      setOldPassword(""); setNewPassword(""); setConfirm("");
      onPasswordChanged();
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Parola güncellenemedi.");
    } finally { setSaving(false); }
  };
  return (
    <div className="nova-settings-page">
      <header className="nova-settings-header">
        <div className="settings-heading-brand"><span className="ow-brand-symbol" aria-hidden="true">✦</span>
          <div><h1>Ayarlar</h1><span>Nova10 · Yerel çalışma alanı</span></div></div>
        <button type="button" className="settings-back" onClick={onClose}><span aria-hidden="true">←</span> Sohbete dön</button>
      </header>
      <div className="nova-settings-layout">
        <nav className="nova-settings-nav" aria-label="Ayar bölümleri">
          <span className="settings-nav-label">TERCİHLER</span>
          {TABS.filter((item) => (item.tab !== "SMTP" || canAdmin) && (item.tab !== "Model Kataloğu" || permissions.includes("models.acquire"))).map((item) => <button type="button" key={item.tab}
            className={tab === item.tab ? "active" : ""}
            aria-current={tab === item.tab ? "page" : undefined}
            onClick={() => { onTab(item.tab); setNotice(""); }}>
            <span aria-hidden="true">{item.symbol}</span>
            <span><strong>{item.tab}</strong></span>
          </button>)}
        </nav>
        <div ref={contentRef} className="nova-settings-content" tabIndex={-1}>
          <div className="settings-content-inner">
          {!available && <p className="nova-settings-warning" role="status">
            Yerel tercihler okunamadı. Kaydetme işlemleri kapalı; görünüm tercihi tarayıcıya özeldir.
          </p>}
          {tab === "Genel" && <div className="nova-settings-panel">
            <div className="settings-panel-heading"><h2>Genel</h2>
              <p>Yerel motoru, kurulu modelleri ve sohbet bağlantısını yönet.</p></div>
            <section className="settings-card settings-model-card" aria-label="Model ve Ollama">
              <div className="settings-card-header"><div><h3>Yerel model</h3>
                <p>Ollama · Bilgisayarında çalışır</p></div><span className="settings-status-pill" data-ready={!!models[0]}>
                  <span aria-hidden="true">●</span> {models[0] ? "Etkin" : "Model seçilmedi"}</span></div>
              <div className="settings-active-model"><span>Etkin model</span><strong>{models[0] || "Yok"}</strong></div>
              {models[0] && <p className="settings-inline-note">{workSupported ? "Çalışma planı desteği doğrulandı (yalnız taslak)." : "Çalışma planı için doğrulanmış Qwen3 1.7B gerekir."}</p>}
              {models[0] && <p className="settings-inline-note">{reasonSupported ? "Reason desteği doğrulandı." : "Reason desteği doğrulanmadı; normal sohbet kullanılabilir."}</p>}
              {permissions.includes("models.portable") && <p className="settings-inline-note">Motor eksikse ilk listelemede portable Ollama hazırlanır (yaklaşık 1,69 GB). Docker gerekmez.</p>}
              {permissions.includes("models.select") ? <>
                <div className="settings-card-actions">
                  <button type="button" className="model-refresh" disabled={loadingModels || modelBusy}
                    onClick={() => { void modelAction(false); }}>Kurulu modelleri listele</button>
                  {permissions.includes("models.acquire") && <button type="button" className="model-refresh" onClick={() => onTab("Model Kataloğu")}>Model kataloğunu aç</button>}
                </div>
                <div className="settings-model-selector"><label htmlFor="nova-default-model">Yerel model seç</label>
                <div className="settings-model-select-row">
                <select id="nova-default-model" value={chosenModel}
                  disabled={loadingModels || modelBusy || !installedModels.length}
                  onChange={(event) => setChosenModel(event.target.value)}>
                  <option value="">Model seç</option>
                  {installedModels.map((m) => <option key={m} value={m}>{m}</option>)}
                </select>
                <button type="button" className="model-refresh" disabled={loadingModels || modelBusy || !chosenModel}
                  onClick={() => { void modelAction(true); }}>Bu oturum için etkinleştir</button></div></div>
                {modelNotice && <p className="nova-settings-notice" role="status">{modelNotice}</p>}
              </> : <p>Bu çalışma modunda model seçimi kullanılamaz.</p>}
              <p className="settings-inline-note">Model otomatik seçilmez veya indirilmez. Bulut ve araç erişimi burada açılmaz.</p>
            </section>
            <section className="settings-card settings-quick-card">
              <div><h3>Görünüm ve sohbet</h3><p>Tema, arayüz ölçeği ve mesaj balonları.</p></div>
              <button type="button" className="model-refresh" onClick={() => onTab("Arayüz")}>Görünüm ayarları</button>
            </section>
          </div>}
          {tab === "Model Kataloğu" && permissions.includes("models.acquire") && <ModelDownloads csrf={csrf} onInstalled={onModelActivated} onOpenEngine={() => onTab("Genel")} />}
          {tab === "Arayüz" && <div className="nova-settings-panel">
            <div className="settings-panel-heading"><h2>Arayüz</h2><p>Tema, okuma ve mesaj görünümü.</p></div>
            <section className="settings-card settings-appearance-card"><AppearanceSettings appearance={appearance} /></section>
            <div className="nova-settings-field">
              <label htmlFor="nova-ui-scale">Arayüz ölçeği</label>
              <span>Metin ve panelleri genişletmek için.</span>
              <select id="nova-ui-scale" value={preferences.ui_scale}
                disabled={!available || saving}
                onChange={(event) => { void change({ ui_scale: Number(event.target.value) as UserPreferences["ui_scale"] }); }}>
                {[100,110,125,150].map((n) => <option key={n} value={n}>%{n}</option>)}
              </select>
            </div>
            <div className="nova-settings-field nova-settings-switch-row">
              <div><strong>Mesaj balonları</strong><span>Kullanıcı mesajlarını sağda baloncukla göster.</span></div>
              <input type="checkbox" aria-label="Mesaj balonlarını aç"
                checked={preferences.chat_bubbles} disabled={!available || saving}
                onChange={(event) => { void change({ chat_bubbles: event.target.checked }); }}/>
            </div>
            <p className="nova-settings-muted">Klavye: Enter gönderir, Shift+Enter satır ekler. Ctrl+K sohbetlerde aramayı açar.</p>
          </div>}
          {tab === "Hesap" && <div className="nova-settings-panel">
            <div className="settings-panel-heading"><h2>Hesap</h2><p>Profilini ve erişim ayarlarını yönet.</p></div>
            <div className="nova-settings-profile">
              <span className="nova-settings-avatar">{(preferences.display_name || username).slice(0,1).toUpperCase()}</span>
              <div><strong>{preferences.display_name || username}</strong><small>Yerel çalışma alanı · OWNER yetkisi değil</small></div>
            </div>
            <form className="nova-settings-field settings-profile-form" onSubmit={(event) => {
              event.preventDefault(); void change({ display_name: displayName });
            }}>
              <label htmlFor="nova-profile-name">Görünen ad</label>
              <input id="nova-profile-name" value={displayName} maxLength={64}
                onChange={(event) => setDisplayName(event.target.value)} />
              <button type="submit" className="nova-settings-primary"
                disabled={!available || saving || displayName === preferences.display_name}>Adı kaydet</button>
            </form>
            <div className="nova-settings-field">
              <label>Oturum kimliği</label><strong>{username}</strong>
              <span>Yerel eşleştirme kimliği; görünen ad ayrı saklanır.</span>
            </div>
            {permissions.includes("account.password") ? <form className="nova-settings-password" onSubmit={(event) => {
              event.preventDefault(); void updatePassword();
            }}>
              <h4>Parolayı değiştir</h4>
              <label htmlFor="nova-old-password">Mevcut parola</label>
              <input id="nova-old-password" type="password" autoComplete="current-password"
                value={oldPassword} maxLength={128} onChange={(event) => setOldPassword(event.target.value)} required />
              <label htmlFor="nova-new-password">Yeni parola</label>
              <input id="nova-new-password" type="password" autoComplete="new-password"
                value={newPassword} maxLength={128} minLength={12}
                onChange={(event) => setNewPassword(event.target.value)} required />
              <label htmlFor="nova-confirm-password">Yeni parolayı tekrarla</label>
              <input id="nova-confirm-password" type="password" autoComplete="new-password"
                value={confirm} maxLength={128} minLength={12}
                onChange={(event) => setConfirm(event.target.value)} required />
              <button type="submit" className="nova-settings-primary" disabled={saving}>Parolayı güncelle</button>
              <small>Başarılı değişiklik bütün yerel oturumları kapatır; tekrar giriş yapılır.</small>
            </form> : <p className="nova-settings-muted">Yerel masaüstü oturumu parola gerektirmez. Ayrı hesap parolası yönetimi etkin değil.</p>}
            {permissions.includes("account.recovery") ? <RecoveryEmailSettings csrf={csrf} /> : <p className="nova-settings-muted">E-posta kurtarma isteğe bağlıdır; bu yerel oturumda etkin değil.</p>}
          </div>}
          {tab === "Veriler" && <div className="nova-settings-panel">
            <div className="settings-panel-heading"><h2>Veriler</h2><p>Yerel çalışma alanının kayıtlarını ve dışa aktarma seçeneklerini gösterir.</p></div>
            <section className="settings-card"><h3>Sohbet geçmişi</h3>
            <p>Konuşmaların yerel SQLite veritabanında saklanır. Sohbet menüsünden tekil JSON dışa aktarabilir, sohbeti arşivleyip geri açabilirsin. Silme onay gerektirir.</p></section>
            <div className="nova-settings-stat"><strong>{conversations}</strong><span>Arşivdekiler dahil listelenen kayıtlı sohbet</span></div>
            {permissions.includes("workspace.backup") ? <WorkspaceBackup key={csrf} csrf={csrf} onRestored={onBackupRestored} modelBusy={modelBusy} /> : <p className="nova-settings-muted">Yedekleme bu oturumda kullanılamıyor.</p>}
          </div>}
          {tab === "Kişiselleştirme" && <div className="nova-settings-panel">
            <div className="settings-panel-heading"><h2>Kişiselleştirme</h2>
            <p>Nova10'un sohbet davranışını ve kalıcı proje hafızasını yönet.</p></div>
            <section className="settings-card">
              <h3>Asistan kimliği</h3>
              <p>Nova10 · yerel yapay zekâ asistanı. Sabit sistem talimatı kullanıcı tarafından değiştirilemez; seçilen modelin adı ayrı tutulur.</p>
              <form className="nova-settings-field settings-profile-form" onSubmit={(event) => {
                event.preventDefault();
                if (promptBytes <= 2048) void change({assistant_prompt: assistantPrompt.trim()});
              }}>
                <label htmlFor="nova-assistant-prompt">Ek sohbet talimatları (prompt)</label>
                <textarea id="nova-assistant-prompt" className="nova-assistant-prompt"
                  rows={5} maxLength={2048} value={assistantPrompt}
                  placeholder="Örnek: Türkçe yanıt ver, kısa ve anlaşılır konuş."
                  disabled={!available || saving}
                  onChange={(event) => setAssistantPrompt(event.target.value)} />
                <span>{promptBytes} / 2048 bayt · yerel olarak kaydedilir · Auto, Ask ve Reason</span>
                {promptBytes > 2048 && <p role="alert">Talimat çok uzun. Metni kısalt.</p>}
                <div className="nova-prompt-actions">
                  <button type="submit" className="nova-settings-primary" disabled={!available || saving || promptBytes > 2048 || assistantPrompt.trim() === preferences.assistant_prompt}>Talimatları kaydet</button>
                  <button type="button" disabled={!available || saving || (!assistantPrompt && !preferences.assistant_prompt)}
                    onClick={() => { setAssistantPrompt(""); if (preferences.assistant_prompt) void change({assistant_prompt:""}); }}>Varsayılana dön</button>
                </div>
                <small>Sonraki sohbet yanıtlarından itibaren uygulanır. Hafıza veya bilgisayar erişim izni vermez; Work görev planlama kurallarını değiştirmez. Parola veya gizli anahtar yazma.
                </small><small>Uzun sohbetlerde modele yalnız yakın konuşma geçmişi gönderilir; eski kayıtlar silinmez. Kaydettiğin proje ve sohbet özetleri ilgili sohbetin referans bağlamıdır. Ayrı proje hafızası ve dosyalar otomatik aktarılmaz.</small>
              </form>
            </section>
            {permissions.includes("time.context")&&<TimeContext key={csrf} csrf={csrf}/>}
            {permissions.includes("memory.view") ? <MemoryManager csrf={csrf} onPermissionCheck={onRefreshPermissions} /> :
              <section className="settings-card">
                <h3>Hafıza erişimi kapalı</h3>
                <p>Normal Nova10 oturumu hafıza izni istemez. Açmak için Nova10'u kapat, paket klasöründe PowerShell'den <code>.\nova10.exe --memory</code> çalıştır. Yerel Windows hesabını, projeyi ve kayıt izinlerini ayrı ayrı onayla. Tarayıcı otomatik açılır.</p>
                <p>Hafıza yalnız seçtiğin proje ve kayıtlarla sınırlıdır; model, yönetici veya görev yürütme izni vermez. Normal açılışta yeniden izin verilmez.</p>
              </section>}
          </div>}
          {tab === "SMTP" && canAdmin && <SmtpSettings csrf={csrf} />}
          {tab === "Hakkında" && <div className="nova-settings-panel">
            <div className="settings-panel-heading"><h2>Hakkında</h2><p>Nova10 · Yerel çalışma alanı</p></div>
            <section className="settings-card"><h3>Nova10</h3><p>Bu sürümde yönetici ve görev yürütme izinleri kapalı.</p></section>
            <div className="nova-settings-field"><strong>Veritabanı</strong><span>Yerel SQLite · proje ve sohbet kayıtları</span></div>
            <div className="nova-settings-field"><strong>Model motoru</strong><span>Ollama · yalnız açıkça etkinleştirilmiş yerel model</span></div>
            <div className="nova-settings-field"><strong>Yetkiler</strong><span>Yerel sohbet hesabı; OWNER ve gerçek görev yürütme bağlı değil</span></div>
          </div>}
          {notice && <p className="nova-settings-notice" role="status">{notice}</p>}
          </div>
        </div>
      </div>
    </div>
  );
}
