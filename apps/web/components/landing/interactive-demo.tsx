"use client";

import { useState } from "react";
import { ChevronRight, FileText } from "lucide-react";
import { buildSampleOutput, DEFAULT_PREFERENCES, OUTPUT_FORMATS, SAMPLES, sampleSource, type OutputFormat } from "@/lib/conversion";

const sample = SAMPLES[0];
const source = sampleSource(sample);
const previews = OUTPUT_FORMATS.map((format) => buildSampleOutput(sample.id, { ...DEFAULT_PREFERENCES, format, chunkSize: 128, overlap: 16 }));

export function InteractiveDemo() {
  const [format, setFormat] = useState<OutputFormat>("Markdown");
  const result = previews.find((item) => item.format === format) ?? previews[0];
  return <div className="landing-demo">
    <div className="demo-toolbar">
      <span><span className="demo-dot" /> Bundled sample</span>
      <div className="segmented" role="group" aria-label="Demo output format">
        {OUTPUT_FORMATS.map((item) => <button type="button" key={item} aria-pressed={item === format} onClick={() => setFormat(item)}>{item}</button>)}
      </div>
    </div>
    <div className="demo-panes">
      <section><header><FileText size={16} /><h3>{sample.filename}</h3><span>INPUT</span></header><pre aria-label="Sample input" tabIndex={0}>{source}</pre></section>
      <span className="demo-chevron" aria-hidden="true"><ChevronRight size={19} /></span>
      <section><header><FileText size={16} /><h3 title={result.name}>{result.name}</h3><span>OUTPUT</span></header><pre aria-label={`${format} output`} tabIndex={0}>{result.content}</pre></section>
    </div>
  </div>;
}
