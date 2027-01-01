// Dosya Yolu: REPO_ROOT/webui/src/StudioPanel.tsx
// Amac: Sohbetin kendisini degistirmeden model ve tarihsel kaynaklari gosterir.
// Modul - React View | BURAK DEV STANDARD
import {useLayoutEffect,useRef,useState,type ReactNode} from "react";
import type {StudioSource} from "./studioSources";

export function useStudioLayout(){
  const [wide,setWide]=useState(()=>window.matchMedia("(min-width: 1201px)").matches);
  const [desktopOpen,setDesktopOpen]=useState(true);
  const [mobileOpen,setMobileOpen]=useState(false);
  useLayoutEffect(()=>{
    const media=window.matchMedia("(min-width: 1201px)");
    const changed=(event:MediaQueryListEvent)=>{
      setWide(event.matches);
      // A resize must not unexpectedly open a modal.
      setMobileOpen(false);
    };
    media.addEventListener("change",changed);
    return ()=>media.removeEventListener("change",changed);
  },[]);
  const open=wide?desktopOpen:mobileOpen;
  return {wide,open,toggle:()=>wide?setDesktopOpen(v=>!v):setMobileOpen(v=>!v),
    close:()=>wide?setDesktopOpen(false):setMobileOpen(false)};
}

type Props={
  wide:boolean;model:string;modelReady:boolean;project:string|null;
  sources:readonly StudioSource[];onDismiss:()=>void;children?:ReactNode;
};
export function StudioPanel({wide,model,modelReady,project,sources,onDismiss,children}:Props){
  const dialog=useRef<HTMLDialogElement>(null);
  const closeButton=useRef<HTMLButtonElement>(null);
  useLayoutEffect(()=>{
    const node=dialog.current;
    if(wide||!node)return;
    node.showModal();
    closeButton.current?.focus();
    return ()=>{
      if(node.open)node.close();
      requestAnimationFrame(()=>{
        if(!document.querySelector("dialog:modal")&&document.activeElement===document.body)
          document.getElementById("nova10-studio-toggle")?.focus();
      });
    };
  },[wide]);
  const contents=<>
    <div className="nova-studio-heading">
      <div><h2>Studio</h2><small>Sohbet bağlamı</small></div>
      <button ref={closeButton} type="button" aria-label="Studio panelini kapat" onClick={onDismiss}>×</button>
    </div>
    <section className="nova-studio-card" aria-label="Etkin model bilgisi">
      <h3>Model</h3>
      <strong>{modelReady&&model?model:"Model hazır değil"}</strong>
      <p>{modelReady&&model?"Bu sohbet için seçili model.":"Model bağlantısını sohbetten kontrol et."}</p>
    </section>
    <section className="nova-studio-card" aria-label="Sohbetin projesi">
      <h3>Proje</h3><strong>{project??"Projesiz sohbet"}</strong>
    </section>
    <section className="nova-studio-card" aria-label="Sohbet kaynakları">
      <h3>Son kullanılan kaynaklar</h3>
      {sources.length?<ul>{sources.map(source=><li key={source.key}>
        <strong>{source.title}</strong><small>{source.detail} · Mesaj {source.message}</small>
      </li>)}</ul>:<p>Bu sohbetin kayıtlı kaynak etiketi yok.</p>}
      <p>Yalnız bu sohbetin geçmiş etiketleri. Güncel erişim izni değildir; yeni kaynak göndermek için sohbet alanından seç.</p>
    </section>
    {children}
  </>;
  return wide?<aside id="nova10-studio-panel" className="nova-studio-rail" aria-label="Studio paneli">{contents}</aside>:
    <dialog ref={dialog} id="nova10-studio-panel" className="nova-studio-rail nova-studio-dialog" aria-label="Studio paneli"
      onCancel={event=>{event.preventDefault();onDismiss();}}>{contents}</dialog>;
}
