// Dosya Yolu: REPO_ROOT/webui/src/SettingsCenter.tsx
// Amac: Nova10 profil/kisisel ayarlar paneli, Open WebUI bilgi mimarisini ornek alir
// Modul - View TypeScript React
// Version: 0.5.2-preview
// Aciklama: Calisan tercihler PostgreSQL'dedir; OWNER ayarlari ve sahte kontroller yok
// Bagimli Oldugu Katman: App | AppearanceSettings | local-auth

import { useEffect, useState } from "react";
import { AppearanceSettings } from "./AppearanceSettings";
import { MemoryManager } from "./MemoryManager";
import { RecoveryEmailSettings } from "./RecoveryEmailSettings";
import { SmtpSettings } from "./SmtpSettings";
import type { NovaTheme } from "./theme";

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
  theme: NovaTheme;
  onThemeChange: (theme: NovaTheme) => void;
  username: string;
  csrf: string;
  canAdmin: boolean;
  preferences: UserPreferences;
  available: boolean;
  models: string[];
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
  tab, onTab, theme, onThemeChange, username, csrf, canAdmin, preferences, available, models,
  conversations, onSave, onPasswordChanged,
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
      setNotice(saved ? "Tercih hesabına kaydedildi." : "Tercih kaydedilemedi; bağlantıyı kontrol et.");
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
            PostgreSQL kullanıcı tercihleri okunamadı. Kaydetme işlemleri kapalı.
          </p>}
          {tab === "Genel" && <div className="nova-settings-panel">
            <h3>Genel</h3>
            <p>Günlük çalışma alanının başlangıç seçenekleri.</p>
            <div className="nova-settings-field">
              <label htmlFor="nova-default-model">Varsayılan Ollama modeli</label>
              <span>Yeni oturum açıldığında öncelikle bu model seçilir. Yalnızca kurulu modeller.</span>
              <select id="nova-default-model" value={models.includes(preferences.default_model) ? preferences.default_model : ""}
                disabled={!available || saving || !models.length}
                onChange={(event) => { void change({ default_model: event.target.value }); }}>
                <option value="">Otomatik seç</option>
                {models.map((m) => <option key={m} value={m}>{m}</option>)}
              </select>
              <span>Yeni model indirme ve sistem genelindeki model yönetimi Admin Paneli yetkisi gerektirir.</span>
            </div>
            <AppearanceSettings theme={theme} onThemeChange={onThemeChange} />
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
            <h3>Profil</h3><p>Yerel Nova10 hesabının kimliği ve parolası.</p>
            <div className="nova-settings-profile">
              <span className="nova-settings-avatar">{(preferences.display_name || username).slice(0,1).toUpperCase()}</span>
              <div><strong>{preferences.display_name || username}</strong><small>Yerel sohbet kullanıcısı · OWNER yetkisi değil</small></div>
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
              <label>Kullanıcı adı</label><strong>{username}</strong>
              <span>Giriş kullanıcı adı değişmez; görünen ad ayrı saklanır.</span>
            </div>
            <form className="nova-settings-password" onSubmit={(event) => {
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
            </form>
            <RecoveryEmailSettings csrf={csrf} />
          </div>}
          {tab === "Veriler" && <div className="nova-settings-panel">
            <h3>Veri kontrolleri</h3>
            <p>Konuşmaların PostgreSQL'de saklanır. Sol menüdeki sohbet seçeneklerinden tekil JSON dışa aktarabilir, sohbeti arşivleyip geri açabilirsin. İçe aktarma ve sohbet silme henüz sunulmuyor.</p>
            <div className="nova-settings-stat"><strong>{conversations}</strong><span>Arşivdekiler dahil listelenen kayıtlı sohbet</span></div>
            <p className="nova-settings-muted">NOVA10 yedekleme bağlantısı henüz doğrulanmadı. Bu panel verileri silme işlemi yapmaz.</p>
          </div>}
          {tab === "Kişiselleştirme" && <div className="nova-settings-panel">
            <h3>Kişiselleştirme ve hafıza</h3>
            <p>Elle oluşturduğun notları PostgreSQL'e kaydedip tek tek etkinleştirebilirsin. Henüz otomatik anı çıkarma veya pgvector araması yok.</p>
            <MemoryManager csrf={csrf} />
          </div>}
          {tab === "SMTP" && canAdmin && <SmtpSettings csrf={csrf} />}
          {tab === "Hakkında" && <div className="nova-settings-panel">
            <h3>Nova10</h3><p>Yerel Docker ve Ollama destekli, özgün Nova10 çalışma alanı.</p>
            <div className="nova-settings-field"><strong>Veritabanı</strong><span>PostgreSQL · sohbet ve kişisel tercihler</span></div>
            <div className="nova-settings-field"><strong>Model motoru</strong><span>Ollama · yerel GPU</span></div>
            <div className="nova-settings-field"><strong>Yetkiler</strong><span>Yerel sohbet hesabı; OWNER ve gerçek görev yürütme bağlı değil</span></div>
          </div>}
          {notice && <p className="nova-settings-notice" role="status">{notice}</p>}
        </div>
      </div>
    </div>
  );
}
