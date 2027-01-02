// Dosya Yolu: REPO_ROOT/webui/src/calendarNotice.ts
// Amac: Oturum durumundan yalniz dogrulanmis ve sinirli hatirlatma sayisi
// Modul - TypeScript | Version: 0.1.0
// Aciklama: Yerel saat veya yetki uretmez; eksik/hatali yanit sayaci kapatir.
// Bagimli Oldugu Katman: Existing auth/me session projection
export function calendarNoticeCount(raw:unknown, permissions:readonly string[]):number {
  if(!permissions.includes("calendar.local")||!raw||typeof raw!=="object")return 0;
  const row=raw as Record<string,unknown>;
  if(Object.keys(row).length!==2||row.clock_status!=="verified"||
    typeof row.due_count!=="number"||!Number.isSafeInteger(row.due_count)||row.due_count<0||row.due_count>100)return 0;
  return row.due_count;
}
