// Dosya Yolu: REPO_ROOT/webui/src/LocalLogin.tsx
// Amac: Yerel Docker operator girisi ve ilk hesap kurulum bilgilendirmesi
// Modul - View TypeScript React
// Version: 0.2.0-preview
// Aciklama: Oturum HttpOnly cookie, CSRF yalniz React bellekte
// Bagimli Oldugu Katman: local-auth same-origin endpointleri

import { useState } from "react";
import type { NovaTheme } from "./theme";

export function LocalLogin({ setupRequired, onAuthenticated, onRefresh, theme, onThemeChange }: {
  setupRequired: boolean;
  theme: NovaTheme;
  onThemeChange: (theme: NovaTheme) => void;
  onAuthenticated: (username: string, csrf: string) => void;
  onRefresh: () => void;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [forgot, setForgot] = useState(false);
  const [recoveryEmail, setRecoveryEmail] = useState("");
  const [recoveryNotice, setRecoveryNotice] = useState("");
  const [recoverySent, setRecoverySent] = useState(false);

  const signIn = async () => {
    if (busy || setupRequired || !username || !password) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/auth/login", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      const raw: unknown = await response.json();
      if (!response.ok || typeof raw !== "object" || raw === null ||
          !("ok" in raw) || raw.ok !== true ||
          !("username" in raw) || typeof raw.username !== "string" ||
          !("csrf" in raw) || typeof raw.csrf !== "string") {
        throw new Error("Kullanıcı adı veya parola hatalı; çok sayıda denemede hesap kısa süre kilitlenebilir.");
      }
      setPassword("");
      onAuthenticated(raw.username, raw.csrf);
    } catch (reason) {
      setPassword("");
      setError(reason instanceof Error ? reason.message : "Giriş servisine erişilemiyor.");
    } finally {
      setBusy(false);
    }
  };

  const requestRecovery = async () => {
    if (busy || !recoveryEmail) return;
    setBusy(true); setRecoveryNotice("");
    try {
      const response = await fetch("/api/auth/recovery/request", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: recoveryEmail }),
      });
      if (!response.ok) throw new Error(response.status === 503
        ? "E-posta kurtarma henüz etkin değil. Yetkili operatörden yardım al."
        : "İşlem şu anda tamamlanamadı.");
      setRecoverySent(true);
      setRecoveryNotice("Bu adres doğrulanmış bir hesaba aitse kurtarma bağlantısı gönderilecektir.");
    } catch (reason) {
      setRecoveryNotice(reason instanceof Error ? reason.message : "Kurtarma servisine erişilemiyor.");
    } finally {
      setBusy(false);
      setRecoveryEmail("");
    }
  };

  return (
    <main className="login-shell">
      <button type="button" className="login-theme-toggle"
        aria-label={theme === "dark" ? "Açık temaya geç" : "Koyu temaya geç"}
        onClick={() => onThemeChange(theme === "dark" ? "light" : "dark")}>
        <span aria-hidden="true">{theme === "dark" ? "☼" : "☾"}</span>
        {theme === "dark" ? "Açık tema" : "Koyu tema"}
      </button>
      <div className="login-card">
        <div className="login-brand">✦ <strong>NOVA<span>10</span></strong></div>
        <p className="model-overline">YEREL OPERATÖR OTURUMU</p>
        <h1>{setupRequired ? "İlk kullanıcıyı oluştur" : forgot ? "Parolamı unuttum" : "Nova10'a giriş yap"}</h1>
        <p>Bu oturum yerel sohbet ve model yönetimi içindir. OWNER yetkisi veya bilgisayarda komut çalıştırma izni vermez.</p>
        {setupRequired ? (
          <>
            <p>NOVA10 hesap kurulumu henüz bağlanmadı. NOVA9 hesap veya verilerini kullanma.</p>
            <button type="button" onClick={onRefresh}>Tekrar kontrol et</button>
          </>
        ) : forgot ? (
          <form onSubmit={(event) => { event.preventDefault(); void requestRecovery(); }}>
            <p>Kurtarma bağlantısı yalnızca önceden doğrulanmış e-posta adresine gönderilir.</p>
            <label htmlFor="local-recovery-email">Doğrulanmış e-posta adresi</label>
            <input id="local-recovery-email" type="email" autoComplete="email"
              value={recoveryEmail} maxLength={254} disabled={busy || recoverySent}
              onChange={(event) => setRecoveryEmail(event.target.value)} required />
            {recoveryNotice && <p role="status">{recoveryNotice}</p>}
            <button type="submit" disabled={busy || recoverySent || !recoveryEmail}>
              {busy ? "İstek alınıyor…" : "Kurtarma bağlantısı iste"}
            </button>
            <button type="button" disabled={busy} onClick={() => {
              setForgot(false); setRecoveryNotice(""); setRecoverySent(false);
            }}>Girişe dön</button>
          </form>
        ) : (
          <form onSubmit={(event) => { event.preventDefault(); void signIn(); }}>
            <label htmlFor="local-username">Kullanıcı adı</label>
            <input id="local-username" autoComplete="username" value={username}
              onChange={(event) => setUsername(event.target.value)} maxLength={32}
              disabled={busy} required />
            <label htmlFor="local-password">Parola</label>
            <input id="local-password" type="password" autoComplete="current-password"
              value={password} onChange={(event) => setPassword(event.target.value)}
              minLength={1} maxLength={128} disabled={busy} required />
            {error && <p className="login-error" role="alert">{error}</p>}
            <button disabled={busy || !username || !password} type="submit">
              {busy ? "Doğrulanıyor…" : "Giriş yap"}
            </button>
            <p className="login-hint">Oturum 8 saat geçerlidir; şifren tarayıcıda saklanmaz.</p>
            <button type="button" onClick={() => {
              setForgot(true); setError(""); setPassword("");
            }}>Şifremi unuttum</button>
          </form>
        )}
      </div>
    </main>
  );
}
