// Dosya Yolu: REPO_ROOT/webui/src/chatTime.ts
// Amac: Sohbet zaman etiketlerini yerel takvim gunune gore hesaplar
// Modul - View TypeScript Utility
// Version: 0.1.0-preview
// Aciklama: DST gecisleri ve gecersiz tarihler guvenle ele alinir
// Bagimli Oldugu Katman: View

export const CHAT_TIME_BUCKETS = ["Bugün", "Dün", "Son 7 gün", "Son 30 gün", "Daha eski", "Önceki konuşmalar"] as const;

export function timeBucket(timestamp: string, now: Date = new Date()): string {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return "Önceki konuşmalar";
  const localDayIndex = (value: Date) =>
    Math.floor(Date.UTC(value.getFullYear(), value.getMonth(), value.getDate()) / 86400000);
  const delta = localDayIndex(now) - localDayIndex(date);
  if (delta <= 0) return "Bugün";
  if (delta === 1) return "Dün";
  if (delta < 7) return "Son 7 gün";
  if (delta < 30) return "Son 30 gün";
  return "Daha eski";
}
