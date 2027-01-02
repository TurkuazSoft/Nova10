// Dosya Yolu: REPO_ROOT/webui/src/ProjectMenuIcon.tsx
// Amac: Proje klasoru islemleri icin tutarli yerel SVG ikon seti
// Modul - View React
// Version: 0.1.0-preview
import type { ReactNode } from "react";

type Name = "share" | "rename" | "settings" | "home" | "pin" | "trash" | "compose";
const icons: Record<Name, ReactNode> = {
  compose: <><rect x="3" y="3" width="18" height="18" rx="3"/><path d="m10 14 6.8-6.8 2 2L12 16l-3 1z"/><path d="M15.6 8.4 17.6 10.4"/></>,
  share: <><path d="M12 16V3m-4 4 4-4 4 4"/><path d="M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6"/></>,
  rename: <><path d="M12 20h9"/><path d="M16.6 3.7a2.1 2.1 0 0 1 3 3L9 17.3l-4 1 1-4Z"/></>,
  settings: <><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l-1.8 1.8a1.7 1.7 0 0 0-1.9-.3l-1 .4a1.7 1.7 0 0 0-1 1.5H10a1.7 1.7 0 0 0-1-1.5l-1-.4a1.7 1.7 0 0 0-1.9.3l-1.8-1.8a1.7 1.7 0 0 0 .3-1.9l-.4-1A1.7 1.7 0 0 0 2.7 13v-2A1.7 1.7 0 0 0 4.2 10l.4-1a1.7 1.7 0 0 0-.3-1.9l1.8-1.8A1.7 1.7 0 0 0 8 5.6l1-.4A1.7 1.7 0 0 0 10 3.7h4a1.7 1.7 0 0 0 1 1.5l1 .4a1.7 1.7 0 0 0 1.9-.3l1.8 1.8a1.7 1.7 0 0 0-.3 1.9l.4 1a1.7 1.7 0 0 0 1.5 1v2a1.7 1.7 0 0 0-1.5 1Z"/></>,
  home: <><path d="M3 10 12 3l9 7v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1Z"/><path d="M9 21v-7h6v7"/></>,
  pin: <><path d="m16 3 5 5-3.5 1.5-3 3L16 16l-2 2-8-8 2-2 3.5 1.5 3-3Z"/><path d="m8 16-5 5"/></>,
  trash: <><path d="M3 6h18M8 6V4h8v2M5 6l1 15h12l1-15M10 10v7m4-7v7"/></>,
};
export function ProjectMenuIcon({ name }: { name: Name }) {
  return <svg viewBox="0 0 24 24" width="17" height="17" fill="none"
    stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"
    aria-hidden="true" focusable="false">{icons[name]}</svg>;
}
