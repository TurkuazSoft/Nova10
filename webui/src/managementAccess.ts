// Dosya Yolu: REPO_ROOT/webui/src/managementAccess.ts
// Amac: Kisisel ayarlar ve yetki bazli yonetim navigasyonu ayrimi
// Modul - TypeScript | Version: 0.1.0
// Aciklama: UI gorunumu; sunucu/native izinleri degistirmez
export type ManagementTab = "overview" | "users" | "models" | "engine" | "catalog" | "providers" | "knowledge" | "smtp" | "dataset" | "maintenance";
export function managementTabs(canAdmin:boolean, permissions:readonly string[],ownerMaintenance=false):{id:ManagementTab;label:string;icon:string}[] {
  const result:{id:ManagementTab;label:string;icon:string}[]=[];
  if (canAdmin) result.push({id:"users",label:"Kullanıcılar",icon:"◉"},{id:"models",label:"Model Merkezi",icon:"◈"},
    {id:"smtp",label:"SMTP",icon:"✉"},{id:"dataset",label:"Veri Seti Merkezi",icon:"▤"});
  if (!canAdmin && permissions.includes("dataset.preview.local")) result.push({id:"dataset",label:"Veri Seti Merkezi",icon:"▤"});
  if (permissions.includes("models.portable")) result.push({id:"engine",label:"Motor",icon:"◈"});
  if (permissions.includes("models.acquire")&&!canAdmin) result.push({id:"catalog",label:"Model Kataloğu",icon:"↓"});
  if (permissions.includes("models.providers")) result.push({id:"providers",label:"Model Sağlayıcıları",icon:"◎"});
  if (permissions.includes("knowledge.manage")) result.push({id:"knowledge",label:"Bilgi Tabanı",icon:"▤"});
  if (ownerMaintenance===true) result.push({id:"maintenance",label:"Gözcü",icon:"◉"});
  return result.length?[{id:"overview",label:"Genel",icon:"ⓘ"},...result]:[];
}
export function managementAllowed(canAdmin:boolean,permissions:readonly string[],ownerMaintenance=false):boolean {
  return managementTabs(canAdmin,permissions,ownerMaintenance).length>0;
}
