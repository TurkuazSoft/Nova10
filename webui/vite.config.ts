// Dosya Yolu: REPO_ROOT/webui/vite.config.ts
// Amac: Sadece loopback uzerinde calisan Nova10 arayuz derleme ayarlari
// Modul - Config TypeScript
// Version: 0.1.0-preview
// Aciklama: Statik derleme; privileged Nova10 API proxy'si yok
// Bagimli Oldugu Katman: View | Tool
import { defineConfig } from "vite";

export default defineConfig({
  esbuild: { jsx: "automatic" },
  server: { host: "127.0.0.1", strictPort: true, port: 5174 },
  preview: { host: "127.0.0.1", strictPort: true, port: 4174 },
  build: { outDir: "dist", emptyOutDir: true },
});
