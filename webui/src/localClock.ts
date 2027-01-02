// Finite local time/place queries; Python parity verified by test_local_clock_chat.py.
import type { ChatMode } from "./chatMode";
export const LOCAL_CONTEXT_MODEL = "NOVA10_LOCAL_CONTEXT";
export const LOCAL_CLOCK_QUERIES = [
  "ben neredeyim",
  "benim bulunduğum yerde saat kaç",
  "benim saat kaç",
  "benim saatim kaç",
  "bilgisayarda saat kaç",
  "bugün ayin kaçi",
  "bugün tarih ne",
  "bugünün tarihi ne",
  "bugünün tarihi nedir",
  "hangi konumda çalişiyorsun",
  "konumum nerede",
  "makine nerede",
  "makine saati kaç",
  "makinede bugün tarih ne",
  "makinede saat kaç",
  "nerede çalişiyorsun",
  "neredeyim",
  "saat kaç",
  "saat kaç şimdi",
  "sunucu nerede",
  "sunucu saati kaç",
  "sunucuda bugün tarih ne",
  "sunucuda saat kaç",
  "sunucunun tarihi ne",
  "what is my local time",
  "what is my location",
  "what is the date on the machine",
  "what is the date on the server",
  "what is the date today",
  "what is the server time",
  "what is the time",
  "what is today's date",
  "what time is it",
  "what time is it for me",
  "what time is it now",
  "what time is it on the machine",
  "what time is it on the server",
  "where am i",
  "where are you running",
  "where is the machine",
  "where is the server",
  "şimdi saat kaç",
  "şu an saat kaç",
  "şu anda saat kaç"
] as const;
const queries = new Set<string>(LOCAL_CLOCK_QUERIES);
export function isLocalClock(question: string, mode: ChatMode): boolean {
  return (mode === "Ask" || mode === "Auto") &&
    queries.has(question.trim().toLowerCase().replace(/[?! .]+$/u,"").trim().replace(/\s+/gu," ").replace(/i\u0307/gu,"i").replace(/ı/gu,"i"));
}
