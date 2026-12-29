// Dosya Yolu: REPO_ROOT/webui/src/ModelHub.tsx
// Amac: Profesyonel Model Merkezi ana sayfasi: indir, kesfet, kurulu modeller
// Modul - View TypeScript React
// Version: 0.1.0-portable-preview
// Aciklama: Portable Model Katalogu; yerel ve Hugging Face veri kaynaklari ayridir
// Bagimli Oldugu Katman: View | ModelDownloads | ModelCenter | HuggingFaceExplorer

import { useState } from "react";
import { ModelCenter } from "./ModelCenter";
import { ModelDownloads } from "./ModelDownloads";
import { HuggingFaceExplorer } from "./HuggingFaceExplorer";

type Tab = "recommended" | "explore" | "installed";

const SECTIONS: { id: Tab; title: string; detail: string }[] = [
  { id: "recommended", title: "Önerilen modeller", detail: "Resmi Ollama kataloğu · onaylı indirme" },
  { id: "explore", title: "Hugging Face", detail: "Canlı arama · GPU uyum tahmini" },
  { id: "installed", title: "Kurulu modeller", detail: "Ollama'da bulunan yerel modeller" },
];

export function ModelHub({ onInstalled, csrf }: { onInstalled: () => void; csrf: string }) {
  const [tab, setTab] = useState<Tab>("recommended");
  return (
    <div className="model-hub">
      <header className="model-hub-heading">
        <p className="model-overline">NOVA10 · MODEL YÖNETİMİ</p>
        <h2>Model Merkezi</h2>
        <p>Yerel modellerini yönet, Hugging Face'i keşfet ve donanımına uygun adayları değerlendir.</p>
      </header>
      <div className="model-hub-tabs" role="tablist" aria-label="Model Merkezi bölümleri">
        {SECTIONS.map((item) => (
          <button key={item.id} role="tab" type="button" aria-selected={tab === item.id}
            onClick={() => setTab(item.id)} className={tab === item.id ? "hub-tab selected" : "hub-tab"}>
            <strong>{item.title}</strong><small>{item.detail}</small>
          </button>
        ))}
      </div>
      <div role="tabpanel" className="model-hub-content">
        {tab === "recommended" ? <ModelDownloads onInstalled={onInstalled} csrf={csrf} /> :
          tab === "explore" ? <HuggingFaceExplorer /> : <ModelCenter csrf={csrf} />}
      </div>
    </div>
  );
}
