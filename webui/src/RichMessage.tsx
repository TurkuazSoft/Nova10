// Dosya Yolu: REPO_ROOT/webui/src/RichMessage.tsx
// Amac: Nova10 sohbet ciktisini guvenle kod blogu, baslik ve liste olarak gostermek
// Modul - View TypeScript React
// Version: 0.3.0-preview
// Aciklama: HTML parse etmez; markdown-destegi sinirli, harici script yok
// Bagimli Oldugu Katman: React | Browser clipboard

import { useState } from "react";
import { CodingArtifact } from "./CodingArtifact";
import { CodingBundle } from "./CodingBundle";
import type { ReactNode } from "react";

type Block = { kind: "code" | "heading" | "quote" | "bullet" | "paragraph"; text: string; label?: string };

function tokenize(text: string): ReactNode[] {
  const result: ReactNode[] = [];
  const rx = /(`[^`\n]+`|\*\*[^*\n]+\*\*|\[[^\]]{1,100}\]\(https?:\/\/[^\s)]+\))/g;
  let start = 0;
  for (const match of text.matchAll(rx)) {
    const index = match.index;
    if (index > start) result.push(text.slice(start, index));
    const part = match[0];
    if (part.startsWith("`")) {
      result.push(<code key={index}>{part.slice(1, -1)}</code>);
    } else if (part.startsWith("**")) {
      result.push(<strong key={index}>{part.slice(2, -2)}</strong>);
    } else {
      const captured = /^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/.exec(part);
      if (captured) result.push(
        <a key={index} href={captured[2]} target="_blank" rel="noopener noreferrer">
          {captured[1]}
        </a>,
      );
      else result.push(part);
    }
    start = index + part.length;
  }
  if (start < text.length) result.push(text.slice(start));
  return result;
}

function readBlocks(content: string): Block[] {
  const lines = content.replace(/\r\n?/g, "\n").split("\n");
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    if (paragraph.length) {
      blocks.push({ kind: "paragraph", text: paragraph.join("\n") });
      paragraph = [];
    }
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.trim().startsWith("```")) {
      flush();
      const label = line.trim().slice(3).trim().slice(0, 24);
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        code.push(lines[i]); i++;
      }
      blocks.push({ kind: "code", text: code.join("\n"), label: label || "Kod" });
    } else if (/^#{1,4}\s+/.test(line)) {
      flush();
      blocks.push({ kind: "heading", text: line.replace(/^#{1,4}\s+/, "") });
    } else if (/^\s*[-*]\s+/.test(line)) {
      flush(); blocks.push({ kind: "bullet", text: line.replace(/^\s*[-*]\s+/, "") });
    } else if (/^>\s?/.test(line)) {
      flush(); blocks.push({ kind: "quote", text: line.replace(/^>\s?/, "") });
    } else if (!line.trim()) {
      flush();
    } else {
      paragraph.push(line);
    }
  }
  flush();
  return blocks;
}

export function RichMessage({ content, coding }: { content: string; coding?: {csrf:string;conversation:string;runQa?:boolean} }) {
  const [copied, setCopied] = useState<number | null>(null);
  return <div className="ow-rich-message">
    {readBlocks(content).map((block, index) => {
      if (block.kind === "code") return (
        <div className="ow-code-wrap" key={index}>
          <div className="ow-code-toolbar">
            <span>{block.label}</span>
            <button type="button" onClick={() => {
              void navigator.clipboard.writeText(block.text).then(() => setCopied(index)).catch(() => setCopied(null));
            }}>{copied === index ? "Kopyalandı" : "Kodu kopyala"}</button>
          </div>
          <pre><code>{block.text}</code></pre>
          {coding&&(block.label==="nova10-files"?<CodingBundle key={coding.conversation+index} csrf={coding.csrf} conversation={coding.conversation} source={block.text} runQa={coding.runQa}/>:<CodingArtifact key={coding.conversation+index} csrf={coding.csrf} conversation={coding.conversation} source={block.text} label={block.label||""}/>)}
        </div>
      );
      if (block.kind === "heading") return <h3 key={index}>{tokenize(block.text)}</h3>;
      if (block.kind === "bullet") return <div className="ow-markdown-list" key={index}>
        <span aria-hidden="true">•</span><span>{tokenize(block.text)}</span>
      </div>;
      if (block.kind === "quote") return <blockquote key={index}>{tokenize(block.text)}</blockquote>;
      return <p key={index}>{tokenize(block.text)}</p>;
    })}
  </div>;
}
