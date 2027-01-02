// Dosya Yolu: REPO_ROOT/webui/src/studioSources.ts
// Amac: Mevcut sohbetin yetkili tarihsel kaynak etiketlerini ozetlemek.
// Modul - TypeScript | BURAK DEV STANDARD
import type { FileRef } from "./ChatFilePicker";
import type { NoteRef } from "./ProjectNotes";
import type { KnowledgeCitation } from "./knowledgeCitation";

type MessageSources = {fileRefs?: FileRef[]; noteRefs?: NoteRef[]; knowledgeCitation?: KnowledgeCitation};
export type StudioSource = {key:string; title:string; detail:string; message:number};
export const STUDIO_SOURCE_LIMIT=12;

/** Metadata only, latest first. Never retrieves data or reconstructs a grant.
 * A revision with a different digest is a separate historical reference. */
export function studioSources(messages:readonly MessageSources[]):StudioSource[] {
  const result:StudioSource[]=[];
  const seen=new Set<string>();
  for(let index=messages.length-1;index>=0&&result.length<STUDIO_SOURCE_LIMIT;index--){
    const message=messages[index];
    const add=(key:string,title:string,detail:string)=>{
      if(seen.has(key)||result.length>=STUDIO_SOURCE_LIMIT)return;
      seen.add(key);
      result.push({key,title,detail,message:index+1});
    };
    for(const file of message.fileRefs??[])
      add("file:"+file.id+":"+file.sha256,file.name,"Dosya"+(file.truncated?" · Kısmi referans":""));
    for(const note of message.noteRefs??[])
      add("note:"+note.id+":"+note.sha256,note.title,"Not"+(note.truncated?" · Kısmi referans":""));
    const citation=message.knowledgeCitation;
    if(citation){
      const r=citation.ref;
      add("pdf:"+citation.collection+":"+r.sha256+":"+r.page+":"+r.offset+":"+r.revision+":"+r.text_sha,
        "PDF · "+citation.query,"Sayfa "+r.page+" · Revizyon "+r.revision);
    }
  }
  return result;
}
