// Dosya Yolu: REPO_ROOT/webui/src/LocalLogin.tsx
// Amac: Yerel operatorden tek kullanimlik WebUI esleme kodu
// Modul - View TypeScript React
// Version: 0.4.0-preview
// Aciklama: Parola veya native bearer istenmez, oturum HttpOnly
// Bagimli Oldugu Katman: WebWorkspaceController

import { useState } from "react";
import type { NovaTheme } from "./theme";

export function LocalLogin({ setupRequired, desktopHandoff, onAuthenticated, onRefresh, theme, onThemeChange }: {
  setupRequired: boolean;
  desktopHandoff: boolean;
  theme: NovaTheme;
  onThemeChange: (theme: NovaTheme) => void;
  onAuthenticated: (proof: string) => void;
  onRefresh: () => void;
}) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const signIn = async () => {
    if (busy || setupRequired || !/^[A-Za-z0-9_-]{43}$/.test(code)) return;
    setBusy(true); setError("");
    try {
      const response = await fetch("/api/auth/login", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code }),
      });
      const raw: unknown = await response.json();
      if (!response.ok || typeof raw !== "object" || raw === null ||
          !("ok" in raw) || raw.ok !== true ||
          !("product" in raw) || raw.product !== "nova10" ||
          !("csrf" in raw) || typeof raw.csrf !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(raw.csrf)) throw new Error();
      onAuthenticated(raw.csrf);
    } catch {
      setError("Eşleme başarısız veya kodun süresi doldu.");
    } finally {
      setCode(""); setBusy(false);
    }
  };
  return <main className="login-shell">
    <button type="button" className="login-theme-toggle"
      onClick={() => onThemeChange(theme === "dark" ? "light" : "dark")}>
      {theme === "dark" ? "Açık tema" : "Koyu tema"}
    </button>
    <div className="login-card">
      <div className="login-brand"><img className="nova-login-mark" src="/assets/nova10.svg" alt="" /> <strong>NOVA<span>10</span></strong></div>
      <p className="model-overline">YEREL OPERATÖR OTURUMU</p>
      <h1>{desktopHandoff ? "Nova10'u aç" : "Tarayıcıyı eşleştir"}</h1>
      {desktopHandoff ? <>
        <p>Sistem tepsisindeki Nova10 simgesine çift tıkla veya <strong>Nova10'u Aç</strong> seçeneğini kullan. Oturum otomatik bağlanır; kod girmen gerekmez.</p>
        <button type="button" onClick={onRefresh}>Tekrar kontrol et</button>
      </> : <>
      <p>Yalnızca NOVA10 terminalinde gösterilen tek kullanımlık eşleme kodunu gir. Bu oturum komut çalıştırma izni vermez.</p>
      {setupRequired ? <>
        <p>Etkin eşleme kodu yok. Sayfa yenilendiğinde güvenlik nedeniyle yeniden eşleme gerekir. Yerel operatörün yeni bir NOVA10 oturumu başlatması gerekiyor.</p>
        <button type="button" onClick={onRefresh}>Tekrar kontrol et</button>
      </> : <form onSubmit={(event) => { event.preventDefault(); void signIn(); }}>
        <label htmlFor="local-pairing-code">Eşleme kodu</label>
        <input id="local-pairing-code" type="password" autoComplete="off"
          value={code} onChange={(event) => setCode(event.target.value)}
          minLength={43} maxLength={43} disabled={busy} required />
        {error && <p className="login-error" role="alert">{error}</p>}
        <button disabled={busy || !/^[A-Za-z0-9_-]{43}$/.test(code)} type="submit">
          {busy ? "Doğrulanıyor…" : "Eşleştir"}
        </button>
        <p className="login-hint">Kod 5 dakika, oturum 15 dakika geçerlidir.</p>
        <button type="button" onClick={onRefresh} disabled={busy}>Oturumu kontrol et</button>
      </form>}</>}
    </div>
  </main>;
}
