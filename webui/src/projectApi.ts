// Dosya Yolu: REPO_ROOT/webui/src/projectApi.ts
// Amac: Dogrulanmis workspace proje listesi ve olusturma istekleri
// Modul - Service TypeScript
// Version: 0.2.0-preview
export type Project = { id: string; name: string; pinned: boolean; description: string; summary: string; instructions: string; preferred_model: string; updated_at: string };
export const PROJECT_ID = /^[A-Za-z0-9_-]{32}$/;

export function parseProjects(raw: unknown): Project[] {
  if (typeof raw !== "object" || raw === null || !("ok" in raw) || raw.ok !== true ||
      !("projects" in raw) || !Array.isArray(raw.projects) || raw.projects.length > 100)
    throw new Error("INVALID_PROJECT_LIST");
  return raw.projects.map((record: unknown) => {
    if (typeof record !== "object" || record === null ||
        !("id" in record) || typeof record.id !== "string" || !PROJECT_ID.test(record.id) ||
        !("name" in record) || typeof record.name !== "string" || record.name.length > 120 ||
        !("pinned" in record) || typeof record.pinned !== "boolean" ||
        !("description" in record) || typeof record.description !== "string" || record.description.length > 500 ||
        !("summary" in record) || typeof record.summary !== "string" || record.summary.length > 1600 ||
        !("instructions" in record) || typeof record.instructions !== "string" || new TextEncoder().encode(record.instructions).length > 2048 ||
        !("preferred_model" in record) || typeof record.preferred_model !== "string" || record.preferred_model.length > 256 ||
        !("updated_at" in record) || typeof record.updated_at !== "string")
      throw new Error("INVALID_PROJECT_RECORD");
    return record as Project;
  });
}

export async function readProjects(csrf: string, signal?: AbortSignal): Promise<Project[]> {
  const response = await fetch("/api/projects", {
    credentials: "same-origin", cache: "no-store", signal,
    headers: { "X-Nova10-CSRF": csrf },
  });
  if (!response.ok) throw new Error("PROJECTS_UNAVAILABLE");
  return parseProjects(await response.json() as unknown);
}

export async function createProject(csrf: string, name: string): Promise<string> {
  const value = name.trim();
  if (!value || value.length > 120 || /[\x00-\x1f]/.test(value))
    throw new Error("INVALID_PROJECT_NAME");
  const response = await fetch("/api/projects", {
    method: "POST", credentials: "same-origin", cache: "no-store",
    headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
    body: JSON.stringify({ name: value }),
  });
  if (!response.ok) throw new Error("PROJECT_CREATE_FAILED");
  const raw: unknown = await response.json();
  if (typeof raw !== "object" || raw === null || !("ok" in raw) || raw.ok !== true ||
      !("project" in raw) || typeof raw.project !== "object" || raw.project === null ||
      !("id" in raw.project) || typeof raw.project.id !== "string" ||
      !PROJECT_ID.test(raw.project.id))
    throw new Error("INVALID_CREATED_PROJECT");
  return raw.project.id;
}

export type ProjectPatch = { name: string } | { pinned: boolean } | { description: string } | { summary: string } | { name: string; description: string; summary: string; instructions?: string; preferred_model?: string };

export async function patchProject(csrf: string, id: string, patch: ProjectPatch): Promise<Project> {
  if (!PROJECT_ID.test(id)) throw new Error("INVALID_PROJECT");
  const response = await fetch("/api/projects/" + id, {
    method: "PATCH", credentials: "same-origin", cache: "no-store",
    headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
    body: JSON.stringify(patch),
  });
  if (!response.ok) throw new Error("PROJECT_UPDATE_FAILED");
  const raw: unknown = await response.json();
  if (typeof raw !== "object" || raw === null || !("ok" in raw) || raw.ok !== true ||
      !("project" in raw) || typeof raw.project !== "object" || raw.project === null)
    throw new Error("INVALID_PROJECT_RESPONSE");
  const normalized = parseProjects({ ok: true, projects: [raw.project] });
  if (normalized[0].id !== id) throw new Error("INVALID_PROJECT_RESPONSE");
  return normalized[0];
}

export async function deleteProject(csrf: string, id: string): Promise<number> {
  if (!PROJECT_ID.test(id)) throw new Error("INVALID_PROJECT");
  const response = await fetch("/api/projects/delete", {
    method: "POST", credentials: "same-origin", cache: "no-store",
    headers: { "Content-Type": "application/json", "X-Nova10-CSRF": csrf },
    body: JSON.stringify({ id, confirm: true }),
  });
  if (!response.ok) {
    if(response.status===409){const error=(await response.json()).error;if(error==="PROJECT_HAS_FILES"||error==="PROJECT_HAS_NOTES")throw new Error(error);}
    throw new Error("PROJECT_DELETE_FAILED");
  }
  const raw: unknown = await response.json();
  if (typeof raw !== "object" || raw === null || !("ok" in raw) || raw.ok !== true ||
      !("unlinked_conversations" in raw) ||
      typeof raw.unlinked_conversations !== "number" ||
      !Number.isInteger(raw.unlinked_conversations) || raw.unlinked_conversations < 0)
    throw new Error("INVALID_PROJECT_DELETE_RESPONSE");
  return raw.unlinked_conversations;
}
