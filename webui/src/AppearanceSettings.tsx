// Dosya Yolu: REPO_ROOT/webui/src/AppearanceSettings.tsx
// Amac: Erisilebilir tek gorunum tercihi paneli
// Modul - View TypeScript React
// Version: 0.3.0
// Aciklama: BURAK-THEME-001 otomatik/saat/sistem ve uc ayri palet; yerel tercih
// Bagimli Oldugu Katman: View | useAppearance.ts | theme.ts

import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { DEFAULT_THEME_PREFERENCE, isThemePreference } from "./theme";
import type { NovaTheme, ThemeSelection } from "./theme";
import type { AppearanceControls } from "./useAppearance";

const LABELS: Record<NovaTheme, string> = { light: "Açık", dark: "Koyu", turkuaz: "Turkuaz" };
const OPTIONS: { id: ThemeSelection; label: string; detail: string }[] = [
  { id: "auto", label: "Otomatik (Varsayılan)", detail: "Saat veya sistem tercihi" },
  { id: "light", label: "Açık", detail: "macOS esintili" },
  { id: "dark", label: "Koyu", detail: "Windows 11 esintili" },
  { id: "turkuaz", label: "Turkuaz", detail: "Kurumsal yeşil-mavi tema" },
];

export function AppearanceSettings({ appearance }: { appearance: AppearanceControls }) {
  const titleId = useId();
  const { preference, effective, persisted, changePreference } = appearance;
  const [start, setStart] = useState(preference.lightStart);
  const [end, setEnd] = useState(preference.darkStart);
  const [error, setError] = useState("");
  useEffect(() => {
    setStart(preference.lightStart);
    setEnd(preference.darkStart);
    setError("");
  }, [preference.lightStart, preference.darkStart]);

  const reset = () => {
    setStart(DEFAULT_THEME_PREFERENCE.lightStart);
    setEnd(DEFAULT_THEME_PREFERENCE.darkStart);
    setError("");
    changePreference(DEFAULT_THEME_PREFERENCE);
  };

  return (
    <section className="appearance-settings" aria-labelledby={titleId}>
      <div className="appearance-heading">
        <span className="model-overline">NOVA10 · GÖRÜNÜM</span>
        <h2 id={titleId}>Tema ve Görünüm</h2>
        <p>Tema seçimi bu tarayıcıya özeldir; sohbet, hafıza veya hesap izinlerini değiştirmez.</p>
        <p className="appearance-effective" role="status">Etkin tema: <strong>{LABELS[effective.theme]}</strong></p>
      </div>
      <div className="appearance-options" role="group" aria-label="Renk teması">
        {OPTIONS.map(option => {
          const chosen = preference.selection === option.id;
          const preview = option.id === "auto" ? (effective.theme === "turkuaz" ? "light" : effective.theme) : option.id;
          return <button key={option.id} type="button"
            className={"appearance-option" + (chosen ? " chosen" : "")}
            aria-pressed={chosen} onClick={() => changePreference({ ...preference, selection: option.id })}>
            <span className={"appearance-preview preview-" + preview} aria-hidden="true">
              <span className="preview-side"><i/><i/><i/></span>
              <span className="preview-main"><i/><i/><span className="preview-message"/></span>
            </span>
            <span className="appearance-option-text"><strong>{option.label}</strong><small>{option.detail}</small></span>
            <span className="appearance-check" aria-hidden="true">{chosen ? "✓" : ""}</span>
          </button>;
        })}
      </div>
      {preference.selection === "auto" && <fieldset className="appearance-auto">
        <legend>Otomatik geçiş ayarları</legend>
        <label>Otomatik yöntem
          <select value={preference.method} onChange={event => {
            const method = event.target.value;
            if (method === "time" || (method === "system" && effective.systemAvailable)) {
              changePreference({ ...preference, method });
            }
          }}>
            <option value="time">Yerel saat</option>
            {effective.systemAvailable && <option value="system">Sistem tercihi</option>}
            {!effective.systemAvailable && preference.method === "system" &&
              <option value="system" disabled>Sistem tercihi (kullanılamıyor)</option>}
          </select>
        </label>
        {effective.fallback && <p className="appearance-warning" role="status">Sistem teması okunamadı. Yerel saat ayarları kullanılıyor.</p>}
        <form className="appearance-schedule" onSubmit={event => {
          event.preventDefault();
          const next = { ...preference, lightStart: start, darkStart: end };
          if (!isThemePreference(next)) {
            setError("Geçerli ve birbirinden farklı iki geçiş saati gir. Önceki ayar korundu.");
            return;
          }
          setError("");
          changePreference(next);
        }}>
          <p>{preference.method === "system" ? "Sistem tercihi okunamadığında kullanılacak saatler." :
            "Açık temanın başlangıcı dahil, koyu temanın başlangıcı hariç. Gece yarısını aşan aralıklar desteklenir."}</p>
          <div className="appearance-times">
            <label>Açık tema başlangıcı <input type="time" required step={60} value={start}
              onChange={event => setStart(event.target.value)}/></label>
            <label>Koyu tema başlangıcı <input type="time" required step={60} value={end}
              onChange={event => setEnd(event.target.value)}/></label>
          </div>
          {error && <p className="appearance-warning" role="alert">{error}</p>}
          <button className="appearance-action primary" type="submit">Geçiş saatlerini kaydet</button>
        </form>
      </fieldset>}
      <button type="button" className="appearance-action" onClick={reset}>Görünümü varsayılana dön</button>
      <p className="appearance-note">Varsayılan: 07:00–19:00 açık, diğer saatlerde koyu. Turkuaz bağımsız bir temadır.</p>
      {!persisted && <p className="appearance-warning" role="alert">Tarayıcı görünüm tercihini saklayamadı; değişiklik bu oturumda geçerli.</p>}
    </section>
  );
}

// One shared panel, available as a local-only account-menu dialog even when
// the server has not granted personal settings or administrator permissions.
export function AppearanceDialog({ appearance, onDismiss }: {
  appearance: AppearanceControls; onDismiss: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    if (ref.current && !ref.current.open) ref.current.showModal();
  }, []);
  return <dialog ref={ref} className="appearance-dialog" aria-label="Tema ve Görünüm"
    onCancel={event => { event.preventDefault(); onDismiss(); }}>
    <div className="appearance-dialog-header">
      <button type="button" className="appearance-action" onClick={onDismiss}>Kapat</button>
    </div>
    <AppearanceSettings appearance={appearance}/>
  </dialog>;
}
