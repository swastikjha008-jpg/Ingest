"use client";

import { useState } from "react";
import { CopyButton } from "@/components/workspace/preview";
import { LANGUAGES, REQUESTS, RESPONSE, type Language } from "@/lib/api-preview";

const syntax = /("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b(?:const|await|import|with|as|open|curl|fetch)\b|\b\d+\b)/g;

function Highlight({ text }: { text: string }) {
  return <pre tabIndex={0}><code>{text.split(syntax).map((part, index) => index % 2
    ? <span key={index} className={part.startsWith('"') || part.startsWith("'") ? "syntax-string" : "syntax-keyword"}>{part}</span>
    : part)}</code></pre>;
}

export function ApiExample({ compact = false }: { compact?: boolean }) {
  const [language, setLanguage] = useState<Language>("cURL");
  return <div className={`api-grid ${compact ? "api-compact" : ""}`}>
    <section className="api-code">
      <header><span className="api-endpoint"><b>POST</b> /v1/convert</span><CopyButton key={language} text={REQUESTS[language]} label="Copy request" /></header>
      <div className="api-langs segmented" role="group" aria-label="Example language">
        {LANGUAGES.map((item) => <button type="button" aria-pressed={language === item} key={item} onClick={() => setLanguage(item)}>{item}</button>)}
      </div>
      <Highlight text={REQUESTS[language]} />
    </section>
    {!compact && <section className="api-code"><header><span>Example response</span><CopyButton text={RESPONSE} label="Copy response" /></header><Highlight text={RESPONSE} /></section>}
  </div>;
}
