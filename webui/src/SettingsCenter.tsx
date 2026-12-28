// Dosya Yolu: REPO_ROOT/webui/src/SettingsCenter.tsx
// Amac: Nova10 profil/kisisel ayarlar paneli, Open WebUI bilgi mimarisini ornek alir
// Modul - View TypeScript React
// Version: 0.7.1-preview
// Aciklama: Hesap tercihleri mevcut API'den; gorunum yalniz tarayiciya ozeldir
// Bagimli Oldugu Katman: App | AppearanceSettings | local-auth

import { useEffect, useState } from "react";
import { AppearanceSettings } from "./AppearanceSettings";
import { MemoryManager } from "./MemoryManager";
import { RecoveryEmailSettings } from "./RecoveryEmailSettings";
import { SmtpSettings } from "./SmtpSettings";
import type { AppearanceControls } from "./useAppearance";

export type SettingsTab = "Genel" | "Arayüz" | "Hesap" | "Veriler" | "Kişiselleştirme" | "SMTP" | "Hakkında";
export type UserPreferences = {
  display_name: string;
  default_model: string;
  ui_scale: 100 | 110 | 125 | 150;
  chat_bubbles: boolean;
};
export const DEFAULT_PREFERENCES: UserPreferences = {
  display_name: "", default_model: "", ui_scale: 100, chat_bubbles: false,
};
export function isPreferences(value: unknown): value is UserPreferences {
  if (typeof value !== "object" || value === null) return false;
  const obj = value as Record<string, unknown>;
  return typeof obj.display_name === "string" && obj.display_name.length <= 64 &&
    typeof obj.default_model === "string" && obj.default_model.length <= 128 &&
    [100, 110, 125, 150].includes(Number(obj.ui_scale)) &&
    typeof obj.ui_scale === "number" && typeof obj.chat_bubbles === "boolean";
}

type Props = {
  tab: SettingsTab;
  onTab: (value: SettingsTab) => void;
  appearance: AppearanceControls;
  username: string;
  csrf: string;
  canAdmin: boolean;
  preferences: UserPreferences;
  available: boolean;
  models: string[];
  permissions: string[];
  conversations: number;
  onSave: (patch: Partial<UserPreferences>) => Promise<boolean>;
  onPasswordChanged: () => void;
};

const TABS: { tab: SettingsTab; symbol: string; desc: string }[] = [
  { tab: "Genel", symbol: "◈", desc: "Varsayılan model, tema ve tercih" },
  { tab: "Arayüz", symbol: "◫", desc: "Okuma ve görünüm" },
  { tab: "Hesap", symbol: "◉", desc: "Profil ve güvenlik" },
  { tab: "Veriler", symbol: "▤", desc: "Yerel veriler" },
  { tab: "Kişiselleştirme", symbol: "✧", desc: "Hafıza yönetimi" },
  { tab: "SMTP", symbol: "✉", desc: "Yönetici · kurtarma e-postaları" },
  { tab: "Hakkında", symbol: "ⓘ", desc: "Nova10 bilgileri" },
];

export function SettingsCenter({
  tab, onTab, appearance, username, csrf, canAdmin, preferences, available, models,
  conversations, onSave, onPasswordChanged, permissions,
}: Props) {
  const [displayName, setDisplayName] = useState(preferences.display_name);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState("");
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  useEffect(() => setDisplayName(preferences.display_name), [preferences.display_name]);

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
        <p className="model-overline">NOVA10 · KULLANICI TERCİHLERİ</p>
        <h2>Ayarlar</h2>
        <p>Profilini, görünümü ve yerel sohbet tercihlerini tek yerden yönet.</p>
      </header>
      <div className="nova-settings-layout">
        <nav className="nova-settings-nav" aria-label="Ayar bölümleri">
          {TABS.filter((item) => item.tab !== "SMTP" || canAdmin).map((item) => <button type="button" key={item.tab}
            className={tab === item.tab ? "active" : ""}
            aria-current={tab === item.tab ? "page" : undefined}
            onClick={() => { onTab(item.tab); setNotice(""); }}>
            <span aria-hidden="true">{item.symbol}</span>
            <span><strong>{item.tab}</strong><small>{item.desc}</small></span>
          </button>)}
        </nav>
        <div className="nova-settings-content">
          {!available && <p className="nova-settings-warning" role="status">
            Yerel tercihler okunamadı. Kaydetme işlemleri kapalı; görünüm tercihi tarayıcıya özeldir.
          </p>}
          {tab === "Genel" && <div className="nova-settings-panel">
            <h3>Genel</h3>
            <p>Günlük çalışma alanının başlangıç seçenekleri.</p>
            <div className="nova-settings-field">
              <label htmlFor="nova-default-model">Varsayılan Ollama modeli</label>
              <span>Yeni oturum açıldığında öncelikle bu model seçilir. Yalnızca kurulu modeller.</span>
              <select id="nova-default-model" value={models.includes(preferences.default_model) ? preferences.default_model : ""}
                disabled={!available || saving || !models.length || !permissions.includes("models.select")}
                onChange={(event) => { void change({ default_model: event.target.value }); }}>
                <option value="">Otomatik seç</option>
                {models.map((m) => <option key={m} value={m}>{m}</option>)}
              </select>
              <span>{permissions.includes("models.select") ? "Yalnızca doğrulanmış yerel modeller seçilebilir." : "Model seçimi henüz bağlı değil; otomatik indirme veya etkinleştirme yapılmaz."}</span>
            </div>
            <AppearanceSettings appearance={appearance} />
          </div>}
          {tab === "Arayüz" && <div className="nova-settings-panel">
            <h3>Arayüz</h3><p>Sohbet ve metin sunumunu kişiselleştir.</p>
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
            <h3>Profil</h3><p>Yerel Nova10 çalışma alanının görüntülenen adı. Hesap yönetimi ayrı bir yetkilendirme gerektirir.</p>
            <div className="nova-settings-profile">
              <span className="nova-settings-avatar">{(preferences.display_name || username).slice(0,1).toUpperCase()}</span>
              <div><strong>{preferences.display_name || username}</strong><small>Yerel çalışma alanı · OWNER yetkisi değil</small></div>
            </div>
            <form className="nova-settings-field" onSubmit={(event) => {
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
            </form> : <p className="nova-settings-muted">Parola yönetimi bu yerel eşleştirme sürümünde henüz bağlı değil.</p>}
            {permissions.includes("account.recovery") ? <RecoveryEmailSettings csrf={csrf} /> : <p className="nova-settings-muted">E-posta kurtarma henüz bağlı değil.</p>}
          </div>}
          {tab === "Veriler" && <div className="nova-settings-panel">
            <h3>Veri kontrolleri</h3>
            <p>Konuşmaların yerel SQLite veritabanında saklanır. Sol menüdeki sohbet seçeneklerinden tekil JSON dışa aktarabilir, sohbeti arşivleyip geri açabilirsin. Sohbet silme onay gerektirir; içe aktarma henüz sunulmuyor.</p>
            <div className="nova-settings-stat"><strong>{conversations}</strong><span>Arşivdekiler dahil listelenen kayıtlı sohbet</span></div>
            <p className="nova-settings-muted">NOVA10 yedekleme bağlantısı henüz doğrulanmadı. Bu panel verileri silme işlemi yapmaz.</p>
          </div>}
          {tab === "Kişiselleştirme" && <div className="nova-settings-panel">
            <h3>Kişiselleştirme ve hafıza</h3>
            <p>Kalıcı hafızayı proje kapsamına ve açık yerel yetkilendirmeye göre görüntüleyebilir veya yönetebilirsin.</p>
            {permissions.includes("memory.view") ? <MemoryManager csrf={csrf} /> : <p className="nova-settings-muted">Hafıza için ayrı yerel onay gerekir; bu oturumda erişim verilmedi.</p>}
          </div>}
          {tab === "SMTP" && canAdmin && <SmtpSettings csrf={csrf} />}
          {tab === "Hakkında" && <div className="nova-settings-panel">
            <h3>Nova10</h3><p>Yerel Nova10 çalışma alanı. Bu sürümde yönetici ve görev yürütme izinleri kapalı.</p>
            <div className="nova-settings-field"><strong>Veritabanı</strong><span>Yerel SQLite · proje ve sohbet kayıtları</span></div>
            <div className="nova-settings-field"><strong>Model motoru</strong><span>Ollama · yalnız açıkça etkinleştirilmiş yerel model</span></div>
            <div className="nova-settings-field"><strong>Yetkiler</strong><span>Yerel sohbet hesabı; OWNER ve gerçek görev yürütme bağlı değil</span></div>
          </div>}
          {notice && <p className="nova-settings-notice" role="status">{notice}</p>}
        </div>
      </div>
    </div>
  );
}
