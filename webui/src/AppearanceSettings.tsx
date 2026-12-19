// Dosya Yolu: REPO_ROOT/webui/src/AppearanceSettings.tsx
// Amac: Nova10 Ayarlar sayfasinda erisilebilir acik/koyu tema secimi
// Modul - View TypeScript React
// Version: 0.2.0
// Aciklama: Starfield Indigo kimligi; sadece gorunum degisir, model/oturum islemi yapmaz
// Bagimli Oldugu Katman: View | theme.ts

import type { NovaTheme } from "./theme";

export function AppearanceSettings({
  theme, onThemeChange,
}: { theme: NovaTheme; onThemeChange: (theme: NovaTheme) => void }) {
  return (
    <section className="appearance-settings" aria-labelledby="appearance-title">
      <div className="appearance-heading">
        <span className="model-overline">NOVA10 · GÖRÜNÜM</span>
        <h2 id="appearance-title">Tema ve Görünüm</h2>
        <p>Nova10'un yeni yıldız ışığı paleti: indigo, galaksi moru ve kozmik nötr tonlar.</p>
      </div>
      <div className="appearance-options" role="group" aria-label="Renk teması">
        <button type="button" className={"appearance-option" + (theme === "dark" ? " chosen" : "")}
          aria-pressed={theme === "dark"} onClick={() => onThemeChange("dark")}>
          <span className="appearance-preview preview-dark" aria-hidden="true">
            <span className="preview-side"><i/><i/><i/></span>
            <span className="preview-main"><i/><i/><span className="preview-message"/></span>
          </span>
          <span className="appearance-option-text"><strong>Kozmik Koyu</strong><small>Gece çalışma alanı</small></span>
          <span className="appearance-check" aria-hidden="true">{theme === "dark" ? "✓" : ""}</span>
        </button>
        <button type="button" className={"appearance-option" + (theme === "light" ? " chosen" : "")}
          aria-pressed={theme === "light"} onClick={() => onThemeChange("light")}>
          <span className="appearance-preview preview-light" aria-hidden="true">
            <span className="preview-side"><i/><i/><i/></span>
            <span className="preview-main"><i/><i/><span className="preview-message"/></span>
          </span>
          <span className="appearance-option-text"><strong>Yıldız Işığı</strong><small>Aydınlık çalışma alanı</small></span>
          <span className="appearance-check" aria-hidden="true">{theme === "light" ? "✓" : ""}</span>
        </button>
      </div>
      <p className="appearance-note">Seçimin bu tarayıcıda hatırlanır. İlk ziyarette sisteminin açık/koyu tercihi esas alınır.</p>
    </section>
  );
}
