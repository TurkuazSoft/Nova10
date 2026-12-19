// Dosya Yolu: REPO_ROOT/webui/src/RecoveryLink.tsx
// Amac: Mail fragmentiyle dogrulama ve guvenli parola yenileme ekrani
// Modul - View TypeScript React
// Version: 0.1.1-preview
// Aciklama: Token URL fragmentinden aninda silinir, POST body ile iletilir
// Bagimli Oldugu Katman: local-auth /api/auth/recovery/verify | reset

import { useState } from "react";

const TOKEN = /^[A-Za-z0-9_-]{32,96}$/;

export type RecoveryLinkState = { purpose: "verify" | "reset"; token: string };

export function consumeRecoveryLink(): RecoveryLinkState | null {
  const hash = window.location.hash;
  const separator = hash.indexOf("?");
  const path = separator >= 0 ? hash.slice(0, separator) : hash;
  if (path !== "#/email/verify" && path !== "#/password/reset") return null;
  const qs = new URLSearchParams(separator >= 0 ? hash.slice(separator + 1) : "");
  const token = qs.get("token") || "";
  // The lazy React initializer may run twice in StrictMode; parsing must
  // stay pure. App calls redactRecoveryFragment in a layout effect before fetch.
  return { purpose: path === "#/email/verify" ? "verify" : "reset",
    token: TOKEN.test(token) ? token : "" };
}

export function redactRecoveryFragment(): void {
  if (window.location.hash.startsWith("#/email/verify") ||
      window.location.hash.startsWith("#/password/reset")) {
    window.history.replaceState(
      null, "", window.location.pathname + window.location.search
    );
  }
}

export function RecoveryLink({ request, onClose }: {
  request: RecoveryLinkState;
  onClose: () => void;
}) {
  const [token, setToken] = useState(request.token);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [complete, setComplete] = useState(false);
  const [message, setMessage] = useState("");
  const isReset = request.purpose === "reset";

  const submit = async () => {
    if (!token || busy) return;
    if (isReset && (password.length < 12 || password.length > 128 ||
                     password !== confirm)) {
      setMessage("Parolan 12–128 karakter olmalı ve iki kez aynı girilmeli.");
      return;
    }
    setBusy(true); setMessage("");
    try {
      const endpoint = isReset ? "/api/auth/recovery/reset" : "/api/auth/recovery/verify";
      const response = await fetch(endpoint, {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(isReset
          ? { token, new_password: password } : { token }),
      });
      if (!response.ok) throw new Error(response.status === 503
        ? "E-posta kurtarma servisi etkin değil."
        : "Bağlantı geçersiz, süresi dolmuş veya daha önce kullanılmış.");
      setComplete(true);
      setToken("");
      setPassword("");
      setConfirm("");
      setMessage(isReset
        ? "Parolan güncellendi. Eski oturumlar sonlandırıldı. Yeniden giriş yap."
        : "E-posta doğrulandı. Hesap ayarlarında doğrulanmış adres görünecek.");
    } catch (err) {
      setPassword(""); setConfirm("");
      setMessage(err instanceof Error ? err.message : "Bağlantı doğrulanamadı.");
    } finally {
      setBusy(false);
    }
  };

  return <main className="login-shell">
    <div className="login-card">
      <div className="login-brand">✦ <strong>NOVA<span>9</span></strong></div>
      <h1>{isReset ? "Parolanı sıfırla" : "Kurtarma e-postasını doğrula"}</h1>
      <p>{isReset
        ? "Yeni parolanı belirle. Bağlantı tek kullanımlıktır."
        : "Kurtarma adresini sadece e-postana gelen tek kullanımlık bağlantıyla doğrula."}</p>
      {!token && !complete && <p className="login-error" role="alert">Bağlantı eksik veya geçersiz.</p>}
      {!complete && token && <form onSubmit={(event) => { event.preventDefault(); void submit(); }}>
        {isReset && <>
          <label htmlFor="nova-reset-password">Yeni parola</label>
          <input id="nova-reset-password" type="password" autoComplete="new-password"
            minLength={12} maxLength={128} required disabled={busy}
            value={password} onChange={(event) => setPassword(event.target.value)} />
          <label htmlFor="nova-reset-confirm">Yeni parolayı tekrarla</label>
          <input id="nova-reset-confirm" type="password" autoComplete="new-password"
            minLength={12} maxLength={128} required disabled={busy}
            value={confirm} onChange={(event) => setConfirm(event.target.value)} />
        </>}
        <button type="submit" disabled={busy || (isReset && (!password || !confirm))}>
          {busy ? "İşleniyor…" : isReset ? "Parolayı değiştir" : "E-postamı doğrula"}
        </button>
      </form>}
      {message && <p role={complete ? "status" : "alert"}>{message}</p>}
      <button type="button" disabled={busy} onClick={() => {
        setToken(""); setPassword(""); setConfirm(""); onClose();
      }}>Nova10'a dön</button>
    </div>
  </main>;
}
