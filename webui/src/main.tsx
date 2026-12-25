// Dosya Yolu: REPO_ROOT/webui/src/main.tsx
// Amac: Nova10 Workspace React giris noktasi
// Modul - View TypeScript React
// Version: 0.1.1-preview
// Aciklama: Yerel-only; backend ile baglanti ve otomatik eylem yok
// Bagimli Oldugu Katman: View

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./styles.css";
import "./shell-refresh.css";
import { applyTheme, readTheme } from "./theme";

// Apply saved/system theme before the first React render to avoid light/dark flash.
applyTheme(readTheme());

const root = document.getElementById("root");
if (!root) {
  throw new Error("NOVA10_UI_ROOT_MISSING");
}

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
