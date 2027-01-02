// Dosya Yolu: REPO_ROOT/webui/src/completionStatus.ts
// Amac: Motorun dogrulanmis yarim yanit bilgisi
// Modul - TypeScript | BURAK DEV STANDARD
export type CompletionStatus = "length";
export function parseCompletionStatus(value:unknown, role:unknown, mode:unknown):CompletionStatus {
  if(value!=="length"||role!=="assistant"||!["Ask","Auto"].includes(String(mode)))
    throw new Error("CHAT_COMPLETION_INVALID");
  return value;
}
