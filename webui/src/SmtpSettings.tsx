// Dosya Yolu: REPO_ROOT/webui/src/SmtpSettings.tsx
// Amac: Sadece web admin tarafindan saglayicidan bagimsiz SMTP hazirligi
// Modul - View TypeScript React
// Version: 0.1.2-preview
// Aciklama: Gizli bilgiler geri okunmaz; kaydetmek recovery veya Docker'i acmaz
// Bagimli Oldugu Katman: /api/admin/smtp | SettingsCenter

import { useEffect, useState } from "react";

type SmtpStatus = {
  configured: boolean;
  credentials_saved: boolean;
  active: boolean;
  host: string;
  port: number;
  tls_mode: "starttls" | "implicit";
  sender: string;
  origin: string;
};

const INITIAL: SmtpStatus = {
  configured: false, credentials_saved: false, active: false,
  host: "", port: 587, tls_mode: "starttls",
  sender: "", origin: "http://127.0.0.1:8766",
};

function isStatus(raw: unknown): raw is SmtpStatus {
  if (typeof raw !== "object" || raw === null) return false;
  const x = raw as Record<string, unknown>;
  return x.ok === true && typeof x.configured === "boolean" &&
    typeof x.credentials_saved === "boolean" && typeof x.active === "boolean" &&
    typeof x.host === "string" && typeof x.port === "number" &&
    (x.tls_mode === "starttls" || x.tls_mode === "implicit") &&
    typeof x.sender === "string" && typeof x.origin === "string" &&
    !("password" in x) && !("username" in x);
}

export function SmtpSettings({ csrf }: { csrf: string }) {
  const [settings, setSettings] = useState<SmtpStatus>(INITIAL);
  const [loading, setLoading] = useState(true);
  const [username, setUsername] = useState("");
  const [smtpPassword, setSmtpPassword] = useState("");
  const [adminPassword, setAdminPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [message, setMessage] = useState("");

  const refresh = async () => {
    const response = await fetch("/api/admin/smtp", {
      method: "GET", credentials: "same-origin", cache: "no-store",
    });
    if (!response.ok) throw new Error("SMTP ayarları okunamadı.");
    const raw: unknown = await response.json();
    if (!isStatus(raw)) throw new Error("Beklenmeyen SMTP durum yanıtı.");
    setSettings(raw);
  };

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const response = await fetch("/api/admin/smtp", {
          method: "GET", credentials: "same-origin", cache: "no-store",
        });
        if (!response.ok) throw new Error("SMTP ayarları okunamadı.");
        const raw: unknown = await response.json();
        if (!isStatus(raw)) throw new Error("Beklenmeyen SMTP durum yanıtı.");
        if (active) setSettings(raw);
      } catch {
        if (active) setMessage("SMTP ayarları okunamıyor. Yönetici oturumunu kontrol et.");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => { active = false; };
  }, []);

  function updateField<K extends keyof SmtpStatus>(
    key: K, value: SmtpStatus[K]
  ): void {
    setSettings((old) => ({ ...old, [key]: value }));
  }

  const save = async () => {
    if (saving || loading || !adminPassword) return;
    setSaving(true);
    setMessage("");
    try {
      const response = await fetch("/api/admin/smtp", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify({
          host: settings.host.trim(), port: settings.port,
          tls_mode: settings.tls_mode, sender: settings.sender.trim(),
          origin: settings.origin.trim(), smtp_username: username.trim(),
          smtp_password: smtpPassword, admin_password: adminPassword,
        }),
      });
      if (!response.ok) throw new Error(response.status === 403
        ? "Yönetici parolası veya yetkin doğrulanamadı."
        : response.status === 503
          ? "Gizli yapılandırma alanı hazır değil; kayıt yapılamadı."
          : "Alanları veya SMTP sunucusu bilgilerini kontrol et.");
      setUsername("");
      setSmtpPassword("");
      setMessage("SMTP ayarları özel dosyaya kaydedildi. Hesap kurtarma ve mail servisi otomatik etkinleşmedi.");
      try { await refresh(); } catch {
        setMessage("Kaydedildi ancak son durum tekrar okunamadı.");
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "SMTP ayarları kaydedilemedi.");
    } finally {
      setAdminPassword("");
      setSaving(false);
    }
  };

  const testConnection = async () => {
    if (testing || saving || !settings.configured || !adminPassword) return;
    setTesting(true);
    setMessage("");
    try {
      const response = await fetch("/api/admin/smtp/test", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify({ admin_password: adminPassword }),
      });
      if (!response.ok) throw new Error(response.status === 403
        ? "Yönetici parolası veya yetkin doğrulanamadı."
        : "SMTP bağlantısı doğrulanamadı. Ayrı posta servisi etkin olmayabilir ya da TLS/AUTH reddedilmiş olabilir.");
      const raw: unknown = await response.json();
      if (typeof raw !== "object" || raw === null ||
          !("smtp_tls_auth_verified" in raw) || raw.smtp_tls_auth_verified !== true) {
        throw new Error("Beklenmeyen SMTP test yanıtı.");
      }
      setMessage("TLS sertifikası ve SMTP kullanıcı girişi doğrulandı. E-posta gönderilmedi.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "SMTP bağlantısı kurulamadı.");
    } finally {
      setAdminPassword("");
      setTesting(false);
    }
  };

  return <div className="nova-settings-panel">
    <h3>SMTP ve kurtarma postaları</h3>
    <p>Kendi alan adının SMTP sunucusunu burada yapılandır. Bu ekran yalnızca yerel web yöneticisine açıktır; Nova10 modellerine bu bilgiler verilmez.</p>
    {loading ? <p role="status">Yapılandırma okunuyor…</p> : <>
      <p role="status">{settings.configured
        ? "SMTP ayarları kaydedilmiş. Parola güvenlik nedeniyle gösterilmez."
        : "Henüz SMTP ayarları kaydedilmedi."}</p>
      <p>{settings.credentials_saved
        ? "Kimlik bilgileri mevcut. Değiştirmeyeceksen yeni değer girme."
        : "İlk kayıtta SMTP kullanıcı adı ve parolası gereklidir."}</p>
      <form className="nova-settings-password" autoComplete="off"
        onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <label htmlFor="nova-smtp-host">SMTP sunucu adresi</label>
        <input id="nova-smtp-host" value={settings.host} maxLength={253} required
          placeholder="smtp.alanadiniz.com" disabled={saving}
          onChange={(event) => updateField("host", event.target.value)} />
        <label htmlFor="nova-smtp-port">SMTP portu</label>
        <input id="nova-smtp-port" type="number" min={1} max={65535} required
          value={settings.port} disabled={saving}
          onChange={(event) => updateField("port", Number(event.target.value))} />
        <label htmlFor="nova-smtp-tls">Bağlantı güvenliği</label>
        <select id="nova-smtp-tls" value={settings.tls_mode} disabled={saving}
          onChange={(event) => updateField("tls_mode", event.target.value as SmtpStatus["tls_mode"])}>
          <option value="starttls">STARTTLS (genellikle 587)</option>
          <option value="implicit">SSL/TLS (genellikle 465)</option>
        </select>
        <label htmlFor="nova-smtp-sender">Gönderen e-posta adresi</label>
        <input id="nova-smtp-sender" type="email" maxLength={254} required
          value={settings.sender} disabled={saving} placeholder="guvenlik@alanadiniz.com"
          onChange={(event) => updateField("sender", event.target.value)} />
        <label htmlFor="nova-smtp-origin">Kurtarma bağlantısının adresi</label>
        <input id="nova-smtp-origin" type="url" maxLength={256} required
          value={settings.origin} disabled={saving}
          onChange={(event) => updateField("origin", event.target.value)} />
        <label htmlFor="nova-smtp-user">SMTP kullanıcı adı</label>
        <input id="nova-smtp-user" autoComplete="off" value={username} maxLength={254}
          required={!settings.credentials_saved} disabled={saving}
          placeholder={settings.credentials_saved ? "Mevcut kullanıcıyı korumak için boş bırak" : "SMTP kullanıcı adı"}
          onChange={(event) => setUsername(event.target.value)} />
        <label htmlFor="nova-smtp-password">SMTP / uygulama parolası</label>
        <input id="nova-smtp-password" type="password" autoComplete="new-password"
          value={smtpPassword} maxLength={1024} required={!settings.credentials_saved}
          disabled={saving}
          placeholder={settings.credentials_saved ? "Mevcut parolayı korumak için boş bırak" : "SMTP uygulama parolası"}
          onChange={(event) => setSmtpPassword(event.target.value)} />
        <label htmlFor="nova-smtp-admin-password">Onay için mevcut Nova10 yönetici parolan</label>
        <input id="nova-smtp-admin-password" type="password" autoComplete="current-password"
          value={adminPassword} maxLength={128} required disabled={saving}
          onChange={(event) => setAdminPassword(event.target.value)} />
        <button type="submit" className="nova-settings-primary"
          disabled={saving || !adminPassword || !settings.host || !settings.sender}>
          {saving ? "Güvenli biçimde kaydediliyor…" : "SMTP yapılandırmasını kaydet"}
        </button>
        <button type="button" disabled={saving || testing ||
          !settings.configured || !adminPassword}
          onClick={() => { void testConnection(); }}>
          {testing ? "TLS ve kimlik doğrulama deneniyor…" : "SMTP bağlantısını test et (posta göndermez)"}
        </button>
      </form>
      <p className="nova-settings-muted">
        Kaydetmek yalnızca gizli yapılandırmayı hazırlar. SMTP servisi ve
        parola kurtarma varsayılan olarak kapalıdır; bağlantı ve teslim testleri
        ayrı doğrulanmalıdır. Tarayıcıya Docker yönetimi verilmez.
      </p>
      {message && <p role="status" className="nova-settings-notice">{message}</p>}
    </>}
  </div>;
}
