// Dosya Yolu: REPO_ROOT/webui/src/NavIcon.tsx
// Amac: Yerel, tutarli cizgi ikonlari
// Modul - View React SVG
// Version: 0.1.0-preview
import type { ReactNode } from "react";

type Name = "Sohbet" | "Projeler" | "Hafıza" | "Model Merkezi" | "Görevler" | "Dosyalar" | "Skills" | "Bilge Görevleri" | "Ayarlar" | "Admin Paneli";
const paths: Record<Name, ReactNode> = {
  Sohbet: <><path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H6l-3 2v-6.5A7.5 7.5 0 0 1 10.5 4h2A7.5 7.5 0 0 1 20 11.5Z"/></>,
  Hafıza: <><rect x="4" y="3" width="16" height="18" rx="3"/><path d="M8 8h8M8 12h8M8 16h5"/></>,
  Projeler: <><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10H3Z"/><path d="M3 9h18"/></>,
  "Model Merkezi": <><rect x="5" y="5" width="14" height="14" rx="3"/><path d="M9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"/></>,
  Görevler: <><rect x="4" y="4" width="16" height="16" rx="3"/><path d="m8 11 2 2 5-5M8 17h8"/></>,
  Dosyalar: <><path d="M7 3h7l4 4v14H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z"/><path d="M14 3v5h5M9 13h6m-6 4h6"/></>,
  "Bilge Görevleri": <><path d="M3 5h11M8 3v2m-3 3 7 7m-6 0c4-2 6-5 7-10M13 20l4-10 4 10m-6-4h4"/></>,
  Skills: <><path d="m12 2 2.4 7.6L22 12l-7.6 2.4L12 22l-2.4-7.6L2 12l7.6-2.4Z"/></>,
  "Admin Paneli": <><path d="M12 2 20 6v6c0 5-3 8-8 10-5-2-8-5-8-10V6Z"/><path d="M9 12l2 2 4-4"/></>,
  Ayarlar: <><circle cx="12" cy="12" r="3"/><path d="M10 3h4l.6 2.2 1.8.8 2-1.1 2.8 2.8-1.1 2 .8 1.8L23 12v2l-2.1.6-.8 1.8 1.1 2-2.8 2.8-2-1.1-1.8.8L14 23h-4l-.6-2.1-1.8-.8-2 1.1-2.8-2.8 1.1-2-.8-1.8L1 14v-2l2.1-.6.8-1.8-1.1-2 2.8-2.8 2 1.1 1.8-.8Z" transform="translate(0 -1) scale(1 .93)"/></>,
};
export function NavIcon({ name }: { name: Name }) {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"
    strokeLinejoin="round" aria-hidden="true" focusable="false">{paths[name]}</svg>;
}
