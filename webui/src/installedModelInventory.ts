// Dosya Yolu: REPO_ROOT/webui/src/installedModelInventory.ts
// Amac: Paired portable Ollama envanterinin tek arayuz kontrati.
// Modul - TypeScript | Version: 0.1.0
// Aciklama: Motor yok ile bos envanter ayridir; etkin model veya indirme yetkisi vermez.
// Bagimli Oldugu Katman: ModelCenter | ModelDownloads

export type InstalledInventory = {
  engineReady: boolean;
  names: string[];
};

export function readInstalledInventory(value: unknown): InstalledInventory {
  if (typeof value !== "object" || value === null || Array.isArray(value))
    throw new Error("INVALID_MODEL_INVENTORY");
  const body = value as Record<string, unknown>;
  if (body.ok !== true || typeof body.engine_ready !== "boolean" ||
      !Array.isArray(body.models) || body.models.length > 512 ||
      (!body.engine_ready && body.models.length !== 0))
    throw new Error("INVALID_MODEL_INVENTORY");
  const names: string[] = [];
  const seen = new Set<string>();
  for (const row of body.models) {
    if (typeof row !== "object" || row === null || Array.isArray(row) ||
        typeof row.name !== "string" || row.name.length < 1 ||
        row.name.length > 256 || row.name !== row.name.trim() ||
        seen.has(row.name.toLowerCase()))
      throw new Error("INVALID_MODEL_INVENTORY");
    seen.add(row.name.toLowerCase());
    names.push(row.name);
  }
  return {engineReady: body.engine_ready, names};
}


// For display only: match the provider's registry/namespace/tag aliases.
// Download and activation authorization/digest checks remain server-side.
const LOCAL_MODEL = /^(?:(hf\.co|registry\.ollama\.ai)\/)?(?:([A-Za-z0-9][A-Za-z0-9_-]{0,63})\/)?([A-Za-z0-9][A-Za-z0-9_.-]{0,127})(?::([A-Za-z0-9][A-Za-z0-9_.-]{0,63}))?$/i;
export function installedIdentity(name: string): string | null {
  if (name.length > 256 || name.toLowerCase().includes("cloud")) return null;
  const match = LOCAL_MODEL.exec(name);
  if (!match || (match[1] && !match[2])) return null;
  return [match[1] || "registry.ollama.ai", match[2] || "library",
          match[3], match[4] || "latest"].join("/").toLowerCase();
}
