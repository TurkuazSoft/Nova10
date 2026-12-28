// Dosya Yolu: REPO_ROOT/webui/src/theme.ts
// Amac: Nova10 kalici tema tercihi ve otomatik cozumleyici
// Modul - View TypeScript
// Version: 0.3.0
// Aciklama: BURAK-THEME-001; uc tema, otomatik saat/sistem, yalniz gorunum cookie'si
// Bagimli Oldugu Katman: Browser document | matchMedia

export type NovaTheme = "dark" | "light" | "turkuaz";
export type ThemeSelection = NovaTheme | "auto";
export type ThemeMethod = "time" | "system";
export type SystemTheme = "light" | "dark" | null;
export type ThemePreference = Readonly<{
  selection: ThemeSelection;
  method: ThemeMethod;
  lightStart: string;
  darkStart: string;
}>;
export type ThemeResolution = Readonly<{ theme: NovaTheme; fallback: boolean }>;
export type LiveAppearance = ThemeResolution & Readonly<{ systemAvailable: boolean }>;

export const DEFAULT_THEME_PREFERENCE: ThemePreference = Object.freeze({
  selection: "auto", method: "time", lightStart: "07:00", darkStart: "19:00",
});

const COOKIE_NAME = "nova10_appearance";
const MAX_AGE = 60 * 60 * 24 * 365;
const MAX_COOKIE_LENGTH = 512;
const LIGHT_QUERY = "(prefers-color-scheme: light)";
const DARK_QUERY = "(prefers-color-scheme: dark)";

function isTheme(value: unknown): value is NovaTheme {
  return value === "dark" || value === "light" || value === "turkuaz";
}

export function minuteOfDay(value: unknown): number | null {
  if (typeof value !== "string" || !/^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/.test(value)) return null;
  return Number(value.slice(0, 2)) * 60 + Number(value.slice(3, 5));
}

export function isThemePreference(value: unknown): value is ThemePreference {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return false;
  const p = value as Record<string, unknown>;
  if (Object.keys(p).length !== 4) return false;
  return (p.selection === "auto" || isTheme(p.selection)) &&
    (p.method === "time" || p.method === "system") &&
    minuteOfDay(p.lightStart) !== null && minuteOfDay(p.darkStart) !== null &&
    p.lightStart !== p.darkStart;
}

// @dev-id NOVA10-WEB-THEME-001
// @contract The stored selection is never overwritten by the effective theme.
// End boundaries are exclusive; an overnight light interval is valid.
export function resolveTheme(preference: ThemePreference, now: string, systemTheme: SystemTheme): ThemeResolution {
  const minute = minuteOfDay(now);
  if (!isThemePreference(preference) || minute === null ||
      !(systemTheme === null || systemTheme === "light" || systemTheme === "dark")) {
    throw new Error("NOVA10_THEME_PREFERENCE_INVALID");
  }
  if (preference.selection !== "auto") return { theme: preference.selection, fallback: false };
  if (preference.method === "system" && systemTheme !== null) return { theme: systemTheme, fallback: false };
  const light = minuteOfDay(preference.lightStart)!;
  const dark = minuteOfDay(preference.darkStart)!;
  const isLight = light < dark ? minute >= light && minute < dark : minute >= light || minute < dark;
  return { theme: isLight ? "light" : "dark", fallback: preference.method === "system" };
}

function storedCookie(): string | undefined {
  try {
    const entries = document.cookie.split(";").map(part => part.trim())
      .filter(part => part.startsWith(COOKIE_NAME + "="));
    return entries.length === 1 ? entries[0].slice(COOKIE_NAME.length + 1) : undefined;
  } catch {
    return undefined;
  }
}

// @dev-id NOVA10-WEB-THEME-002
// @contract Legacy validated manual choices survive. Malformed data is not
// interpreted as code or as a privilege-setting, and only appearance is stored.
export function readThemePreference(): ThemePreference {
  const raw = storedCookie();
  if (isTheme(raw)) return { ...DEFAULT_THEME_PREFERENCE, selection: raw };
  if (!raw || raw.length > MAX_COOKIE_LENGTH) return DEFAULT_THEME_PREFERENCE;
  try {
    const value: unknown = JSON.parse(decodeURIComponent(raw));
    return isThemePreference(value) ? {
      selection: value.selection, method: value.method, lightStart: value.lightStart, darkStart: value.darkStart,
    } : DEFAULT_THEME_PREFERENCE;
  } catch {
    return DEFAULT_THEME_PREFERENCE;
  }
}

export function persistThemePreference(preference: ThemePreference): boolean {
  if (!isThemePreference(preference)) return false;
  const payload = encodeURIComponent(JSON.stringify({
    selection: preference.selection, method: preference.method,
    lightStart: preference.lightStart, darkStart: preference.darkStart,
  }));
  try {
    document.cookie = `${COOKIE_NAME}=${payload}; Path=/; SameSite=Strict; Max-Age=${MAX_AGE}`;
    return storedCookie() === payload;
  } catch {
    return false;
  }
}

export function readSystemTheme(): SystemTheme {
  try {
    if (typeof window.matchMedia !== "function") return null;
    const light = window.matchMedia(LIGHT_QUERY).matches;
    const dark = window.matchMedia(DARK_QUERY).matches;
    if (light === dark) return null;
    return light ? "light" : "dark";
  } catch {
    return null;
  }
}

export function localMinute(now = new Date()): string {
  return String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0");
}

export function resolveCurrentTheme(preference: ThemePreference): LiveAppearance {
  const systemTheme = readSystemTheme();
  return { ...resolveTheme(preference, localMinute(), systemTheme), systemAvailable: systemTheme !== null };
}

// Initial pre-React paint uses the same resolver, does not persist a manual theme.
export function readTheme(): NovaTheme {
  return resolveCurrentTheme(readThemePreference()).theme;
}

export function applyTheme(theme: NovaTheme): void {
  document.documentElement.dataset.theme = theme;
  document.documentElement.style.colorScheme = theme === "dark" ? "dark" : "light";
}

// @dev-id NOVA10-WEB-THEME-003
// @contract Re-read local wall time on minute boundary, clock/timezone changes,
// visible resume, and system preference events; never reload or change a stored choice.
export function watchThemeEnvironment(update: () => void): () => void {
  let timer: number | undefined;
  let closed = false;
  const tick = () => {
    if (closed) return;
    if (timer !== undefined) window.clearTimeout(timer);
    update();
    // Align to the next wall-clock minute but re-check at least every 15s;
    // a suspended/background tab also resynchronizes on becoming visible.
    const untilMinute = 60_000 - Date.now() % 60_000;
    timer = window.setTimeout(tick, Math.min(15_000, Math.max(50, untilMinute + 10)));
  };
  const cleanup: (() => void)[] = [];
  for (const query of [LIGHT_QUERY, DARK_QUERY]) {
    try {
      const media = window.matchMedia(query);
      if (typeof media.addEventListener === "function") {
        media.addEventListener("change", tick);
        cleanup.push(() => media.removeEventListener("change", tick));
      } else if (typeof media.addListener === "function") {
        media.addListener(tick);
        cleanup.push(() => media.removeListener(tick));
      }
    } catch { /* unsupported media query: bounded timer and time fallback remain */ }
  }
  window.addEventListener("focus", tick);
  window.addEventListener("pageshow", tick);
  document.addEventListener("visibilitychange", tick);
  tick();
  return () => {
    closed = true;
    if (timer !== undefined) window.clearTimeout(timer);
    window.removeEventListener("focus", tick);
    window.removeEventListener("pageshow", tick);
    document.removeEventListener("visibilitychange", tick);
    for (const remove of cleanup) remove();
  };
}
