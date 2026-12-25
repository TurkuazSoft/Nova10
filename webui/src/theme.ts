// Dosya Yolu: REPO_ROOT/webui/src/theme.ts
// Amac: Nova10 uc temali gorunum tercihini guvenli sabit degerlerle yonetmek
// Modul - View TypeScript
// Version: 0.2.0
// Aciklama: Sadece tema bilgisini SameSite cookie'de tutar; auth ve chat verisi saklamaz
// Bagimli Oldugu Katman: Browser document | matchMedia

export type NovaTheme = "dark" | "light" | "turkuaz";

const COOKIE_NAME = "nova10_appearance";
const MAX_AGE = 60 * 60 * 24 * 365;

function isTheme(value: string | undefined): value is NovaTheme {
  return value === "dark" || value === "light" || value === "turkuaz";
}

export function readTheme(): NovaTheme {
  const saved = document.cookie.split(";").map((part) => part.trim())
    .find((part) => part.startsWith(COOKIE_NAME + "="))?.slice(COOKIE_NAME.length + 1);
  if (isTheme(saved)) return saved;
  return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

export function applyTheme(theme: NovaTheme, persist = false): void {
  document.documentElement.dataset.theme = theme;
  document.documentElement.style.colorScheme = theme === "dark" ? "dark" : "light";
  if (persist) {
    document.cookie = `${COOKIE_NAME}=${theme}; Path=/; SameSite=Strict; Max-Age=${MAX_AGE}`;
  }
}
