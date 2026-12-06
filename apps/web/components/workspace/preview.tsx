"use client";

import { Check, Copy, Download } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { downloadText } from "@/lib/download";

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [status, setStatus] = useState<"idle" | "copied" | "error">("idle");
  return <span className="copy-action"><Button onClick={async () => {
    try { await navigator.clipboard.writeText(text); setStatus("copied"); }
    catch { setStatus("error"); }
  }}>{status === "copied" ? <Check size={15} /> : <Copy size={15} />}{status === "copied" ? "Copied" : label}</Button>
  <span className="sr-only" role="status">{status === "copied" ? "Copied to clipboard." : ""}</span>
  {status === "error" && <small role="alert">Clipboard unavailable. Select the text to copy.</small>}</span>;
}

export function OutputActions({ name, content }: { name: string; content: string }) {
  return <div className="actions"><CopyButton key={content} text={content} /><Button onClick={() => downloadText(name, content)}><Download size={15} /> Download</Button></div>;
}

export function TextPreview({ title, value, detail }: { title: string; value: string; detail?: string }) {
  return <section className="text-preview">
    <header><h3>{title}</h3>{detail && <span className="type-tag">{detail}</span>}</header>
    <pre tabIndex={0} aria-label={title}><code>{value}</code></pre>
  </section>;
}
