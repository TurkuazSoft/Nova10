// Dosya Yolu: REPO_ROOT/webui/src/KnowledgeLookup.tsx
// Amac: Sohbette salt okunur, acikca izinli yerel OEM kaynak aramasi.
// Modul - View React TypeScript | BURAK DEV STANDARD
import { useEffect, useState } from "react";
type Grant={collection:string;label:string;epoch:string};
export type KnowledgeSelection={collection:string;epoch:string;query:string;confirm:true;ref:{sha256:string;page:number;offset:number;original_page_sha:string;text_sha:string;revision:number}};
type Hit={offset:number;sha256:string;name:string;page:number;matched_text:string;excerpt:string;revision:number;original_page_sha:string;text_sha:string};
const id=/^[a-f0-9]{32}$/;
const sha=/^[a-f0-9]{64}$/;
function obj(x:unknown):x is Record<string,unknown>{return !!x&&typeof x==="object"&&!Array.isArray(x);}
function str(x:unknown,cap:number):x is string{return typeof x==="string"&&x.length<=cap;}
function int(x:unknown,min:number,max:number):x is number{return typeof x==="number"&&Number.isInteger(x)&&x>=min&&x<=max;}
export function readLookupGrant(v:unknown):Grant|null {
  if(v===null)return null;
  if(!obj(v)||!str(v.collection,32)||!id.test(v.collection)||!str(v.epoch,32)||!id.test(v.epoch)||!str(v.label,256))throw Error("İzin doğrulanamadı.");
  return {collection:v.collection,epoch:v.epoch,label:v.label};
}
function readHits(v:unknown):Hit[]{
  if(!Array.isArray(v)||v.length>20)throw Error("Kaynaklar doğrulanamadı.");
  return v.map(x=>{
    if(!obj(x)||!str(x.sha256,64)||!sha.test(x.sha256)||!str(x.original_page_sha,64)||!sha.test(x.original_page_sha)||
      !str(x.text_sha,64)||!sha.test(x.text_sha)||!str(x.name,256)||!int(x.page,1,100)||!int(x.offset,0,32768)||!str(x.matched_text,64)||
      !str(x.excerpt,224)||!int(x.revision,0,16))throw Error("Kaynak doğrulanamadı.");
    return x as Hit;
  });
}
async function call(csrf:string,path:string,body?:unknown,signal?:AbortSignal) {
  const r=await fetch("/api/knowledge/lookup"+path,{method:body===undefined?"GET":"POST",credentials:"same-origin",cache:"no-store",signal,
    headers:{"X-Nova10-CSRF":csrf,...(body===undefined?{}:{"Content-Type":"application/json"})},...(body===undefined?{}:{body:JSON.stringify(body)})});
  const v:unknown=await r.json();
  if(!r.ok||!obj(v)||v.ok!==true)throw Error("Erişim reddedildi ya da oturum sona erdi.");
  return v;
}
export function KnowledgeLookupGrant({csrf,collection,label,disabled}:{csrf:string;collection:string;label:string;disabled:boolean}){
  const [grant,setGrant]=useState<Grant|null>(null);
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState("");
  useEffect(()=>{
    const c=new AbortController();
    void call(csrf,"/status",undefined,c.signal).then(r=>{if(!c.signal.aborted)setGrant(readLookupGrant(r.grant));})
      .catch(()=>{if(!c.signal.aborted){setGrant(null);setNotice("Sohbet izni okunamadı.");}});
    return ()=>c.abort();
  },[csrf]);
  const change=async(target:string|null)=>{
    setBusy(true);setNotice("");
    try{const r=await call(csrf,"/grant",{collection:target,confirm:true});setGrant(readLookupGrant(r.grant));}
    catch{setGrant(null);setNotice("İzin güncellenemedi.");}
    finally{setBusy(false);}
  };
  return <section className="settings-card nova-settings-field" aria-label="Sohbet bilgi tabanı izni">
    <h3>Sohbet erişimi</h3>
    <p>Yalnız seçilen koleksiyon bu eşleşmiş oturumda salt okunur OEM aramasına açılır. Yeni oturumda izin sıfırlanır. Belgeler modele otomatik gönderilmez.</p>
    <p>{grant?"İzinli: "+grant.label:"İzinli koleksiyon yok."}</p>
    <button type="button" disabled={disabled||busy||!collection||grant?.collection===collection} onClick={()=>void change(collection)}
      className="model-refresh">{label?label+" koleksiyonunu sohbete aç":"Seçilen koleksiyonu sohbete aç"}</button>
    {grant&&<button type="button" disabled={busy} className="model-refresh" onClick={()=>void change(null)}>Sohbet iznini kaldır</button>}
    {notice&&<p role="status">{notice}</p>}
  </section>;
}
function LookupPanel({csrf,onSelect}:{csrf:string;onSelect?:(selection:KnowledgeSelection,label:string)=>void}){
  const [grant,setGrant]=useState<Grant|null>(null);
  const [query,setQuery]=useState("");
  const [hits,setHits]=useState<Hit[]>([]);
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState("");
  useEffect(()=>{
    const c=new AbortController();
    void call(csrf,"/status",undefined,c.signal).then(r=>{if(!c.signal.aborted)setGrant(readLookupGrant(r.grant));})
      .catch(()=>{if(!c.signal.aborted)setNotice("Koleksiyon izni okunamadı.");});
    return ()=>c.abort();
  },[csrf]);
  const search=async()=>{
    if(!grant||busy)return;
    if(!/^[A-Za-z0-9][A-Za-z0-9 .\/-]{1,62}[A-Za-z0-9]$/.test(query.trim())||!/[0-9]/.test(query.trim())){
      setHits([]);setNotice("Geçerli OEM kodu gir.");return;
    }
    setBusy(true);setHits([]);setNotice("");
    try {
      const r=await call(csrf,"",{collection:grant.collection,epoch:grant.epoch,query:query.trim()});
      const selected=readLookupGrant(r.grant);
      if(!selected||selected.epoch!==grant.epoch||selected.collection!==grant.collection)throw Error("Koleksiyon izni değişti.");
      const found=readHits(r.matches);setHits(found);if(!found.length)setNotice("Birebir eşleşme bulunamadı.");
    }catch{setGrant(null);setNotice("Arama reddedildi. İzin ve OEM kodunu kontrol edip paneli yeniden aç.");}
    finally{setBusy(false);}
  };
  return <div className="nova-settings-field" aria-label="Sohbet OEM araması">
    <p>Yerel ve salt okunur. En fazla 20 birebir eşleşme gösterilir. Arama mesaj olarak kaydedilmez veya modele iletilmez.</p>
    {!grant?<p>Yönetim Merkezinden bir koleksiyona sohbet izni ver.</p>:<>
      <strong>{grant.label}</strong>
      <form onSubmit={e=>{e.preventDefault();void search();}}>
        <label htmlFor="knowledge-lookup-query">OEM kodu (birebir)</label>
        <input id="knowledge-lookup-query" maxLength={64} value={query} onChange={e=>{setQuery(e.target.value);setHits([]);}} disabled={busy}/>
        <button type="submit" className="model-refresh" disabled={busy||query.trim().length<3}>Kaynaklarda ara</button>
      </form>
      {hits.map((h,i)=><section key={h.sha256+":"+h.page+":"+i} className="settings-card nova-settings-field">
        <strong>{h.matched_text} · {h.name} · Sayfa {h.page}</strong>
        <p style={{overflowWrap:"anywhere",whiteSpace:"pre-wrap"}}>{h.excerpt}</p>
        <small>{h.revision===0?"Orijinal sayfa metni":"Kullanıcı düzeltmesi, revizyon "+h.revision+" (üretici doğrulaması değil)"}</small>
        {onSelect&&<button type="button" className="model-refresh" onClick={()=>{
          if(!grant)return;
          onSelect({collection:grant.collection,epoch:grant.epoch,query:query.trim(),confirm:true,
            ref:{sha256:h.sha256,page:h.page,offset:h.offset,original_page_sha:h.original_page_sha,text_sha:h.text_sha,revision:h.revision}},
            h.name+" · Sayfa "+h.page+" · "+h.matched_text);
        }}>Bu kaynağı sonraki yerel mesaja seç</button>}
        <details><summary>Kaynak kimliği</summary><small style={{overflowWrap:"anywhere"}}>PDF SHA-256: {h.sha256}<br/>Orijinal sayfa SHA-256: {h.original_page_sha}<br/>Güncel metin SHA-256: {h.text_sha}</small></details>
      </section>)}
    </>}
    {notice&&<p role="status">{notice}</p>}
  </div>;
}
export function KnowledgeLookup({csrf,onSelect}:{csrf:string;onSelect?:(selection:KnowledgeSelection,label:string)=>void}){
  const [open,setOpen]=useState(false);
  return <div className="nova-generation-options"><button type="button" className="model-refresh" aria-expanded={open} onClick={()=>setOpen(x=>!x)}>Bilgi tabanında OEM ara</button>{open&&<LookupPanel csrf={csrf} onSelect={onSelect}/>}</div>;
}
