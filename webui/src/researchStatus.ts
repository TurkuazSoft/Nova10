// Dosya Yolu: REPO_ROOT/webui/src/researchStatus.ts
// Amac: Sunucunun arama saglayicisi izinlerini ve oturum durumunu dogrula.
// Modul - TypeScript | Version: 0.1.0
// Bagimli Oldugu Katman: Workspace session
export type SearchProvider = "ollama-web-search" | "searxng-local";
export type ResearchStatus = {available:SearchProvider[]; provider:SearchProvider|null; configured:boolean;revision?:number};

export const closedResearchStatus = ():ResearchStatus => ({available:[],provider:null,configured:false});
export function readResearchStatus(body:unknown):ResearchStatus {
  if(!body || typeof body!=="object") return closedResearchStatus();
  const row=body as Record<string,unknown>;
  // Older paired SQLite responses omit the list; only that exact legacy
  // contract implies Ollama. An explicit empty/malformed list grants nothing.
  const available:SearchProvider[]= row.available_providers===undefined
    ? (row.provider==="ollama-web-search"?["ollama-web-search"]:[])
    : Array.isArray(row.available_providers)
      ? (["ollama-web-search","searxng-local"] as const).filter(p=>row.available_providers instanceof Array && row.available_providers.includes(p))
      : [];
  // A same-provider reconfiguration in another tab must invalidate old
  // results as well. The revision is display metadata, never authorization.
  const revision=row.selection_revision;
  if(revision!==undefined&&(typeof revision!=="number"||!Number.isSafeInteger(revision)||revision<0||
    (row.configured===true&&revision===0))) return closedResearchStatus();
  const provider=available.find(p=>p===row.provider)??available[0]??null;
  return {available,provider,configured:provider!==null&&row.provider===provider&&row.configured===true,
    ...(typeof revision==="number"?{revision}:{})};
}

export function sameResearchSelection(previous:ResearchStatus,next:ResearchStatus):boolean {
  return previous.configured===next.configured&&previous.provider===next.provider&&previous.revision===next.revision
    &&previous.available.length===next.available.length&&previous.available.every((p,i)=>p===next.available[i]);
}
