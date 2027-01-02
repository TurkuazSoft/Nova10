// Dosya Yolu: REPO_ROOT/webui/src/ManagementDialog.tsx
// Amac: Mevcut yonetim merkezini sohbeti unmount etmeden modal acmak.
// Modul - React View | BURAK DEV STANDARD
import { useLayoutEffect, useRef, type ReactNode } from "react";

/** Native dialog top layer makes the rest of the workspace inert, including
 * its keyboard focus. It is a presentation boundary, never an auth grant. */
export function ManagementDialog({children,onDismiss}:{children:ReactNode;onDismiss:()=>void}) {
  const ref=useRef<HTMLDialogElement>(null);
  useLayoutEffect(()=>{
    const dialog=ref.current;
    if(!dialog)return;
    const returnFocus=document.activeElement;
    dialog.showModal();
    dialog.querySelector<HTMLElement>(".settings-back")?.focus();
    return ()=>{
      if(dialog.open)dialog.close();
      // Native close usually restores the opener. When it has left the
      // document (e.g. collapsed mobile nav), keep focus on the workspace.
      requestAnimationFrame(()=>{
        if(document.querySelector("dialog:modal"))return;
        if(document.activeElement!==document.body)return;
        if(returnFocus instanceof HTMLElement&&returnFocus.isConnected&&returnFocus.getClientRects().length){
          returnFocus.focus();
        }else{
          document.getElementById("nova10-draft")?.focus();
        }
      });
    };
  },[]);
  return <dialog ref={ref} className="nova-management-dialog" aria-label="Yönetim Merkezi"
    onCancel={event=>{event.preventDefault();onDismiss();}}>
    {children}
  </dialog>;
}
