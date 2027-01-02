// Dosya Yolu: REPO_ROOT/webui/src/calendarSeries.ts
// Amac: Seri sahibi projection ve uye tutarliligi kontrolu
// Modul - TypeScript | Version: 0.1.0
// Aciklama: API uyelik ve durum tutarsizsa takvim arayuzunu kapatir; yetki uretmez.
export type Reminder={id:string;title:string;local_at:string;zone:string;due_utc:number;zone_rules:string;state:"scheduled"|"acknowledged"|"cancelled";revision:number;due?:boolean;series_id?:string|null};
export type Series={id:string;title:string;local_at:string;zone:string;frequency:"daily"|"weekly";count:number;state:"active"|"paused"|"cancelled";revision:number;member_ids:string[]};
export type SeriesAction={id:string;revision:number;action:"pause"|"resume"|"cancel"};
export const isId=(value:unknown):value is string=>typeof value==="string"&&/^[a-f0-9]{32}$/.test(value);
export function validSeries(value:unknown,withMembers:boolean):value is Series{
  if(!value||typeof value!=="object")return false;
  const g=value as Series;
  const keys=["count","frequency","id","local_at","revision","state","title","zone",...(withMembers?["member_ids"]:[])].sort();
  if(Object.keys(g).sort().join("|")!==keys.join("|"))return false;
  return isId(g.id)&&typeof g.title==="string"&&g.title.length>0&&g.title.length<=240&&typeof g.local_at==="string"&&/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}$/.test(g.local_at)&&typeof g.zone==="string"&&g.zone.length>0&&g.zone.length<=96&&
    (g.frequency==="daily"||g.frequency==="weekly")&&Number.isSafeInteger(g.count)&&g.count>=2&&g.count<=30&&Number.isSafeInteger(g.revision)&&g.revision>=1&&g.revision<=2147483647&&
    ((g.state==="active"&&g.revision%2===1)||(g.state==="paused"&&g.revision%2===0)||(g.state==="cancelled"&&g.revision>1))&&
    (!withMembers||(Array.isArray(g.member_ids)&&g.member_ids.length===g.count&&g.member_ids.every(isId)&&new Set(g.member_ids).size===g.count));
}
export function checkSeries(rows:Reminder[],groups:unknown,enabled:unknown):Series[]{
  if(enabled===undefined){if(groups!==undefined||rows.some(row=>row.series_id!==undefined))throw Error();return [];}
  if(enabled!==true||!Array.isArray(groups)||groups.length>50||!groups.every(g=>validSeries(g,true)))throw Error();
  const typed=groups as Series[],membership=new Map<string,Series>(),byId=new Map(rows.map(row=>[row.id,row]));
  if(byId.size!==rows.length||new Set(typed.map(g=>g.id)).size!==typed.length)throw Error();
  for(const g of typed)for(const id of g.member_ids){const row=byId.get(id);if(!row||membership.has(id)||row.series_id!==g.id||row.title!==g.title||row.zone!==g.zone||
      (g.state!=="active"&&row.due)||(g.state==="cancelled"&&row.state==="scheduled"))throw Error();membership.set(id,g);}
  if(rows.some(row=>(membership.get(row.id)?.id??null)!==row.series_id))throw Error();
  return typed;
}
