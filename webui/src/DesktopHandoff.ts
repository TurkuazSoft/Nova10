// Dosya Yolu: REPO_ROOT/webui/src/DesktopHandoff.ts
// Amac: Windows tray yerel tarayici eslemesini otomatik yap
// Modul - TypeScript
// Version: 0.1.0
// Aciklama: Tek kullanımlık fragment hemen silinir; mevcut login API/CSRF korunur
// Bagimli Oldugu Katman: View | WorkspaceSession

const TOKEN = /^[A-Za-z0-9_-]{43}$/;

export function takeDesktopPairing(href: string, redact: () => void): string | null {
  try {
    const url = new URL(href);
    if (url.protocol !== "http:" || url.hostname !== "127.0.0.1" ||
        !url.port || url.username || url.password || url.pathname !== "/" || url.search ||
        !url.hash.startsWith("#nova10-pair=")) return null;
    const code = url.hash.slice("#nova10-pair=".length);
    // Redact even a malformed local candidate. Never store in browser storage or history.
    redact();
    return TOKEN.test(code) ? code : null;
  } catch { return null; }
}

export function startDesktopHandoff(): Promise<string | null> {
  const code = takeDesktopPairing(window.location.href,
    () => window.history.replaceState(null, "", "/"));
  if (!code) return Promise.resolve(null);
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 8000);
  return fetch("/api/auth/login", {
    method: "POST", credentials: "same-origin", cache: "no-store",
    headers: {"Content-Type": "application/json"}, signal: controller.signal,
    body: JSON.stringify({code}),
  }).then(async res => {
    const raw: unknown = await res.json();
    return res.ok && typeof raw === "object" && raw !== null &&
      "ok" in raw && raw.ok === true && "product" in raw && raw.product === "nova10" &&
      "csrf" in raw && typeof raw.csrf === "string" && TOKEN.test(raw.csrf) ? raw.csrf : null;
  }).catch(() => null).finally(() => window.clearTimeout(timeout));
}
