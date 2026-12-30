// Dosya Yolu: REPO_ROOT/webui/src/SettingsCenter.tsx
// Amac: Nova10 profil/kisisel ayarlar paneli, Open WebUI bilgi mimarisini ornek alir
// Modul - View TypeScript React
// Version: 0.7.1-preview
// Aciklama: Hesap tercihleri mevcut API'den; gorunum yalniz tarayiciya ozeldir
// Bagimli Oldugu Katman: App | AppearanceSettings | local-auth

import { useEffect, useRef, useState } from "react";
import { LocalModelSelection } from "./LocalModelSelection";
import { ModelDownloads } from "./ModelDownloads";
import { ModelProviders } from "./ModelProviders";
import { AppearanceSettings } from "./AppearanceSettings";
import { MemoryManager } from "./MemoryManager";
import { TimeContext } from "./TimeContext";
import { RecoveryEmailSettings } from "./RecoveryEmailSettings";
import { WorkspaceBackup } from "./WorkspaceBackup";
import { SmtpSettings } from "./SmtpSettings";
import type { AppearanceControls } from "./useAppearance";

export type SettingsTab = "Model Sağlayıcıları" | "Model Kataloğu" | "Genel" | "Arayüz" | "Hesap" | "Veriler" | "Kişiselleştirme" | "SMTP" | "Hakkında";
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
  { tab: "Model Sağlayıcıları", symbol: "◎", desc: "Model kaynakları ve API bağlantıları" },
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
  const contentRef = useRef<HTMLDivElement>(null);
  useEffect(() => { if (contentRef.current) contentRef.current.scrollTop = 0; }, [tab]);
  useEffect(() => {
    if ((tab === "SMTP" && !canAdmin) || (tab === "Model Kataloğu" && !permissions.includes("models.acquire")) || (tab === "Model Sağlayıcıları" && !permissions.includes("models.providers"))) onTab("Genel");
  }, [tab, canAdmin, permissions, onTab]);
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
        <div className="settings-heading-brand"><span className="ow-brand-symbol" aria-hidden="true"><img src="/assets/nova10.svg" alt="" /></span>
          <div><h1>Ayarlar</h1><span>Nova10 · Yerel çalışma alanı</span></div></div>
        <button type="button" className="settings-back" onClick={onClose}><span aria-hidden="true">←</span> Sohbete dön</button>
      </header>
      <div className="nova-settings-layout">
        <nav className="nova-settings-nav" aria-label="Ayar bölümleri">
          <span className="settings-nav-label">TERCİHLER</span>
          {TABS.filter((item) => (item.tab !== "SMTP" || canAdmin) && (item.tab !== "Model Kataloğu" || permissions.includes("models.acquire")) && (item.tab !== "Model Sağlayıcıları" || permissions.includes("models.providers"))).map((item) => <button type="button" key={item.tab}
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
            <LocalModelSelection csrf={csrf} permissions={permissions} models={models}
              reasonSupported={reasonSupported} workSupported={workSupported} modelBusy={modelBusy}
              onModelActivated={onModelActivated} onCatalog={() => onTab("Model Kataloğu")} />
            <section className="settings-card settings-quick-card">
              <div><h3>Görünüm ve sohbet</h3><p>Tema, arayüz ölçeği ve mesaj balonları.</p></div>
              <button type="button" className="model-refresh" onClick={() => onTab("Arayüz")}>Görünüm ayarları</button>
            </section>
          </div>}
          {tab === "Model Sağlayıcıları" && permissions.includes("models.providers") && <ModelProviders key={csrf} csrf={csrf} onCatalog={() => onTab("Model Kataloğu")} />}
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
