// Dosya Yolu: REPO_ROOT/webui/src/chatMode.ts
// Amac: UI ve mevcut sunucu sohbet kontrati arasinda ortak girdi siniri
// Modul - TypeScript | Version: 0.1.0
// Bagimli Oldugu Katman: View | WorkspaceChat

export type ChatMode = "Auto" | "Ask" | "Reason" | "Work";
export const CHAT_MAX_BYTES = 4096;

// @dev-id NOVA10-WEBUI-SEND-001
// @contract Only modes actually implemented by the text provider are selectable.
export function canSendMode(mode: ChatMode, reasonSupported = false, workSupported = false): boolean {
  return mode === "Auto" || mode === "Ask" || (mode === "Reason" && reasonSupported) || (mode === "Work" && workSupported);
}
export function fitsChatMessage(text: string): boolean {
  const trimmed = text.trim();
  return trimmed.length > 0 && new TextEncoder().encode(trimmed).length <= CHAT_MAX_BYTES;
}

export function chatModeLabel(mode: ChatMode): string {
  return mode === "Auto" ? "Otomatik" : mode === "Ask" ? "Sohbet" : mode === "Work" ? "Çalışma" : "Reason";
}
