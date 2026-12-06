"use client";

import { KeyRound } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ApiExample } from "@/components/workspace/api-example";
import { CopyButton } from "@/components/workspace/preview";
import { PageHeading } from "@/components/workspace/shared";

const placeholder = "YOUR_API_KEY";

export function Developers() {
  const [visible, setVisible] = useState(false);
  return <>
    <PageHeading title="Developer API" description="Explore a proposed request and response for a document conversion endpoint." />
    <div className="notice"><span className="type-tag">Preview</span><p>This is an illustrative API contract. The endpoint is a placeholder and this workspace does not issue API credentials.</p></div>
    <ApiExample />
    <section className="panel api-key-panel"><div className="section-head"><div><h2><KeyRound size={19} /> API key management</h2><p className="muted">Preview how a key would be displayed in the workspace.</p></div><span className="type-tag">Example only</span></div>
      <div className="key-row"><code aria-label="Example API key">{visible ? placeholder : "••••••••••••"}</code><Button aria-pressed={visible} onClick={() => setVisible(!visible)}>{visible ? "Hide placeholder" : "Reveal placeholder"}</Button>{visible && <CopyButton text={placeholder} label="Copy placeholder" />}</div>
    </section>
  </>;
}
