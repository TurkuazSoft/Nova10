// Dosya Yolu: REPO_ROOT/webui/src/RecoveryEmailSettings.tsx
// Amac: Yerel oturumda dogrulanmis email kurtarma ayarlari
// Modul - View TypeScript React
// Version: 0.1.0-preview
// Aciklama: Mevcut parola ile reauth ve sadece pending email dogrulamasi
// Bagimli Oldugu Katman: local-auth /api/auth/recovery/status | enroll

import { useEffect, useState } from "react";

type Status = { enabled: boolean; email: string | null };

export function RecoveryEmailSettings({ csrf }: { csrf: string }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const response = await fetch("/api/auth/recovery/status", {
          credentials: "same-origin", cache: "no-store",
        });
        if (!response.ok) throw new Error("UNAVAILABLE");
        const raw: unknown = await response.json();
        if (typeof raw !== "object" || raw === null ||
            !("ok" in raw) || raw.ok !== true ||
            !("enabled" in raw) || typeof raw.enabled !== "boolean" ||
            !("email" in raw) ||
            (raw.email !== null && typeof raw.email !== "string")) {
          throw new Error("INVALID_RESPONSE");
        }
        if (active) setStatus({ enabled: raw.enabled, email: raw.email });
      } catch {
        if (active) setMessage("Kurtarma e-postası durumu okunamadı.");
      }
    };
    void load();
    return () => { active = false; };
  }, []);

  const enroll = async () => {
    if (busy || !status?.enabled || !email || !password) return;
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch("/api/auth/recovery/enroll", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
        body: JSON.stringify({ email, current_password: password }),
      });
      if (!response.ok) throw new Error(
        response.status === 503
          ? "E-posta sunucusu hazır değil. Kurtarma adresi değiştirilmedi."
          : "Mevcut parola, adres veya gönderim sınırı nedeniyle işlem reddedildi."
      );
      setEmail("");
      setMessage("Doğrulama bağlantısı gönderim servisine iletildi. E-postandaki bağlantıyla adresi onayla.");
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Gönderim başarısız.");
    } finally {
      setPassword("");
      setBusy(false);
    }
  };

  return <div className="nova-settings-password">
    <h4>Kurtarma e-postası</h4>
    {status === null ? (
      <p>{message || "Kurtarma ayarları okunuyor…"}</p>
    ) : !status.enabled ? (
      <p>SMTP kurtarma özelliği henüz etkin değil. Önce yetkili Docker operatörü tarafından yapılandırılmalı ve güvenle açılmalıdır.</p>
    ) : <>
      <p>{status.email
        ? "Doğrulanmış kurtarma adresi: " + status.email
        : "Henüz doğrulanmış kurtarma e-postan yok."}</p>
      <p>Adres değiştirmek için mevcut parolan ve yeni adresin gerekir. Yeni adresi e-postadan doğrulayıncaya kadar mevcut doğrulanmış adres geçerli kalır.</p>
      <form onSubmit={(event) => { event.preventDefault(); void enroll(); }}>
        <label htmlFor="nova-recovery-email">Kurtarma e-posta adresi</label>
        <input id="nova-recovery-email" type="email" autoComplete="email"
          value={email} maxLength={254} disabled={busy}
          onChange={(event) => setEmail(event.target.value)} required />
        <label htmlFor="nova-recovery-current-password">Mevcut parola</label>
        <input id="nova-recovery-current-password" type="password" autoComplete="current-password"
          value={password} maxLength={128} disabled={busy}
          onChange={(event) => setPassword(event.target.value)} required />
        <button type="submit" className="nova-settings-primary"
          disabled={busy || !email || !password}>
          {busy ? "Gönderiliyor…" : "Doğrulama bağlantısı gönder"}
        </button>
      </form>
    </>}
    {status !== null && message && <p role="status">{message}</p>}
  </div>;
}
