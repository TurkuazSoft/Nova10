// Dosya Yolu: REPO_ROOT/webui/src/AppearanceSettings.tsx
// Amac: Nova10 Ayarlar sayfasinda erisilebilir acik/koyu/Turkuaz tema secimi
// Modul - View TypeScript React
// Version: 0.2.0
// Aciklama: DevStandards v3.6.1 palet adayi; sadece gorunum degisir, model/oturum islemi yapmaz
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
        <p>Açık, koyu ve ayrı Turkuaz renk paletlerinden birini seç.</p>
      </div>
      <div className="appearance-options" role="group" aria-label="Renk teması">
        <button type="button" className={"appearance-option" + (theme === "dark" ? " chosen" : "")}
          aria-pressed={theme === "dark"} onClick={() => onThemeChange("dark")}>
          <span className="appearance-preview preview-dark" aria-hidden="true">
            <span className="preview-side"><i/><i/><i/></span>
            <span className="preview-main"><i/><i/><span className="preview-message"/></span>
          </span>
          <span className="appearance-option-text"><strong>Koyu</strong><small>Windows 11 esintili</small></span>
          <span className="appearance-check" aria-hidden="true">{theme === "dark" ? "✓" : ""}</span>
        </button>
        <button type="button" className={"appearance-option" + (theme === "light" ? " chosen" : "")}
          aria-pressed={theme === "light"} onClick={() => onThemeChange("light")}>
          <span className="appearance-preview preview-light" aria-hidden="true">
            <span className="preview-side"><i/><i/><i/></span>
            <span className="preview-main"><i/><i/><span className="preview-message"/></span>
          </span>
          <span className="appearance-option-text"><strong>Açık</strong><small>macOS esintili</small></span>
          <span className="appearance-check" aria-hidden="true">{theme === "light" ? "✓" : ""}</span>
        </button>
        <button type="button" className={"appearance-option" + (theme === "turkuaz" ? " chosen" : "")}
          aria-pressed={theme === "turkuaz"} onClick={() => onThemeChange("turkuaz")}>
          <span className="appearance-preview preview-turkuaz" aria-hidden="true">
            <span className="preview-side"><i/><i/><i/></span>
            <span className="preview-main"><i/><i/><span className="preview-message"/></span>
          </span>
          <span className="appearance-option-text"><strong>Turkuaz</strong><small>Kurumsal yeşil-mavi tema</small></span>
          <span className="appearance-check" aria-hidden="true">{theme === "turkuaz" ? "✓" : ""}</span>
        </button>
      </div>
      <p className="appearance-note">Seçimin bu tarayıcıda hatırlanır. İlk ziyarette sisteminin açık/koyu tercihi esas alınır.</p>
    </section>
  );
}
