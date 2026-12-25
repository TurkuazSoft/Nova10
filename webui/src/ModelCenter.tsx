// Dosya Yolu: REPO_ROOT/webui/src/ModelCenter.tsx
// Amac: Docker Ollama modellerini salt-okunur ve gercek verilerle goster
// Modul - View TypeScript React
// Version: 0.1.0-preview
// Aciklama: Tek same-origin GET /api/models; yapay gorev/model kullanimi yok
// Bagimli Oldugu Katman: View | model-gateway GET /v1/models

import { useEffect, useState } from "react";

type LocalModel = {
  name: string;
  size_bytes: number | null;
  modified_at: string | null;
  family: string | null;
  parameter_size: string | null;
  quantization_level: string | null;
};

type Snapshot =
  | { kind: "loading" }
  | { kind: "ready"; models: LocalModel[] }
  | { kind: "unavailable" };

function isModel(value: unknown): value is LocalModel {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Partial<LocalModel>;
  return typeof record.name === "string" && record.name.length > 0 &&
    (record.size_bytes === null || (typeof record.size_bytes === "number" && Number.isFinite(record.size_bytes))) &&
    (record.family === null || typeof record.family === "string") &&
    (record.parameter_size === null || typeof record.parameter_size === "string") &&
    (record.quantization_level === null || typeof record.quantization_level === "string") &&
    (record.modified_at === null || typeof record.modified_at === "string");
}

function formatSize(size: number | null): string {
  if (size === null) return "Boyut belirtilmedi";
  return `${(size / (1024 ** 3)).toFixed(2)} GiB`;
}

export function ModelCenter() {
  const [requestVersion, setRequestVersion] = useState(0);
  const [snapshot, setSnapshot] = useState<Snapshot>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort(), 6500);
    const load = async () => {
      try {
        const response = await fetch("/api/models", {
          method: "GET",
          credentials: "omit",
          cache: "no-store",
          headers: { Accept: "application/json" },
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("MODEL_INVENTORY_UNAVAILABLE");
        const body: unknown = await response.json();
        if (
          typeof body !== "object" || body === null ||
          !("ok" in body) || body.ok !== true ||
          !("models" in body) || !Array.isArray(body.models) ||
          body.models.length > 64 || !body.models.every(isModel)
        ) {
          throw new Error("MODEL_INVENTORY_INVALID");
        }
        if (active) {
          setSnapshot({ kind: "ready", models: body.models });
        }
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
  }, [requestVersion]);

  return (
    <section className="model-center" aria-label="Yerel Ollama model merkezi">
      <div className="model-center-head">
        <div>
          <p className="model-overline">DOCKER · YEREL ENVANTER</p>
          <h2>Model Merkezi</h2>
          <p>Ollama konteynerindeki kurulu modellerin salt okunur görünümü.</p>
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
          Model envanterine şu anda ulaşılamıyor. Docker'daki Ollama veya model gateway servisi erişilemez olabilir.
        </div>
      ) : (
        <>
          <p className="model-inventory-count" role="status">
            {snapshot.models.length} yerel model listelendi
          </p>
          {snapshot.models.length === 0 ? (
            <p className="model-feedback">Ollama envanterinde kurulu model bulunamadı.</p>
          ) : (
            <ul className="model-cards">
              {snapshot.models.map((model) => (
                <li key={model.name} className="model-card">
                  <div className="model-card-top">
                    <span className="model-mark" aria-hidden="true">◇</span>
                    <div className="model-card-title">
                      <h3>{model.name}</h3>
                      <span>{model.family ?? "Model ailesi bilinmiyor"}</span>
                    </div>
                    <span className="model-local-tag">YEREL</span>
                  </div>
                  <dl className="model-specs">
                    <div><dt>Boyut</dt><dd>{formatSize(model.size_bytes)}</dd></div>
                    <div><dt>Parametre</dt><dd>{model.parameter_size ?? "—"}</dd></div>
                    <div><dt>Quantization</dt><dd>{model.quantization_level ?? "—"}</dd></div>
                  </dl>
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
