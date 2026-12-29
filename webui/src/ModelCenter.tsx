// Dosya Yolu: REPO_ROOT/webui/src/ModelCenter.tsx
// Amac: Portable Ollama modellerini salt-okunur ve gercek verilerle goster
// Modul - View TypeScript React
// Version: 0.1.0-preview
// Aciklama: Tek same-origin GET /api/models/local/installed; yapay gorev/model kullanimi yok
// Bagimli Oldugu Katman: View | paired local acquisition

import { useEffect, useState } from "react";

import { readInstalledInventory } from "./installedModelInventory";

type Snapshot =
  | { kind: "loading" }
  | { kind: "ready"; names: string[] }
  | { kind: "engine-not-ready" }
  | { kind: "unavailable" };

export function ModelCenter({ csrf }: {csrf: string}) {
  const [requestVersion, setRequestVersion] = useState(0);
  const [snapshot, setSnapshot] = useState<Snapshot>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort(), 6500);
    const load = async () => {
      try {
        const response = await fetch("/api/models/local/installed", {
          method: "GET",
          credentials: "same-origin",
          cache: "no-store",
          headers: { Accept: "application/json", "X-Nova10-CSRF": csrf },
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("MODEL_INVENTORY_UNAVAILABLE");
        const body = readInstalledInventory(await response.json() as unknown);
        if (active) setSnapshot(body.engineReady ? { kind: "ready", names: body.names } : {kind: "engine-not-ready"});
      } catch {
        // Network timeout aborts the request but must still show an error.
        if (active) setSnapshot({ kind: "unavailable" });
      } finally {
        window.clearTimeout(timeout);
      }
    };

    void load();
    return () => {
      active = false;
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, [requestVersion, csrf]);

  return (
    <section className="model-center" aria-label="Yerel Ollama model merkezi">
      <div className="model-center-head">
        <div>
          <p className="model-overline">PORTABLE · YEREL ENVANTER</p>
          <h2>Model Merkezi</h2>
          <p>Yerel Ollama deposundaki tüm kurulu modellerin salt okunur görünümü.</p>
        </div>
        <button
          type="button"
          className="model-refresh"
          disabled={snapshot.kind === "loading"}
          onClick={() => {
            setSnapshot({ kind: "loading" });
            setRequestVersion((old) => old + 1);
          }}
        >
          Yenile
        </button>
      </div>

      {snapshot.kind === "loading" ? (
        <p className="model-feedback" role="status">Yerel modeller okunuyor…</p>
      ) : snapshot.kind === "unavailable" ? (
        <div className="model-feedback model-feedback-warning" role="status">
          Model envanterine ulaşılamıyor. Yerel oturumu kontrol edip yenile.
        </div>
      ) : snapshot.kind === "engine-not-ready" ? (
        <p className="model-feedback" role="status">Portable motor hazır değil. Ayarlar → Genel bölümünden motoru başlat.</p>
      ) : (
        <>
          <p className="model-inventory-count" role="status">
            {snapshot.names.length} yerel model listelendi
          </p>
          {snapshot.names.length === 0 ? (
            <p className="model-feedback">Ollama envanterinde kurulu model bulunamadı.</p>
          ) : (
            <ul className="model-cards">
              {snapshot.names.map((name) => (
                <li key={name} className="model-card">
                  <div className="model-card-top">
                    <span className="model-mark" aria-hidden="true">◇</span>
                    <div className="model-card-title">
                      <h3>{name}</h3>
                      <span>Yerel model</span>
                    </div>
                    <span className="model-local-tag">YEREL</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      <p className="model-restriction">
        Model Merkezi yalnızca envanteri gösterir; model indirme ve silme işlemleri kapalıdır.
        Kurulu modele soru sormak için Sohbet sekmesindeki Ask modunu kullanabilirsiniz.
        Yetkili Nova10 görevleri ayrıca onay gerektirir.
      </p>
    </section>
  );
}
