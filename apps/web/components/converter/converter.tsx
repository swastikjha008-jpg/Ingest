"use client";

import { ArrowRight, FileText, FolderPlus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { FileUpload } from "@/components/ui/file-upload";
import { ConversionForm } from "@/components/workspace/conversion-form";
import { OutputActions, TextPreview } from "@/components/workspace/preview";
import { PageHeading } from "@/components/workspace/shared";
import { demoConversion, estimateTokens, INPUT_FORMATS, SAMPLES, sampleSource, validChunks, type ConversionResult, type HistoryRecord, type Preferences } from "@/lib/conversion";
import { downloadText, formatSize } from "@/lib/download";
import { useWorkspace } from "@/store/workspace";

const MAX_SIZE = 25 * 1024 * 1024;
type FileInfo = { id: string; name: string; size: number };

export function Converter({ retryId }: { retryId?: string }) {
  const { data, update } = useWorkspace();
  const retry = data.history.find(({ id }) => id === retryId);
  const [sampleId, setSampleId] = useState("");
  const sample = SAMPLES.find(({ id }) => id === (sampleId || retry?.sampleId)) ?? SAMPLES[0];
  const [custom, setCustom] = useState<Preferences | null>(null);
  const preferences = custom ?? retry?.preferences ?? data.preferences;
  const [files, setFiles] = useState<FileInfo[]>([]);
  const [validation, setValidation] = useState<string[]>([]);
  const [progress, setProgress] = useState<number | null>(null);
  const [result, setResult] = useState<ConversionResult | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const [saving, setSaving] = useState(false);
  const [folderId, setFolderId] = useState("");
  const run = useRef<AbortController | null>(null);
  useEffect(() => () => run.current?.abort(), []);
  const source = sampleSource(sample);

  function inspect(incoming: File[]) {
    const accepted: FileInfo[] = [];
    const rejected: string[] = [];
    for (const file of incoming) {
      const extension = file.name.split(".").pop()?.toUpperCase();
      if (!file.name.includes(".") || !INPUT_FORMATS.some((format) => format === extension)) rejected.push(`${file.name}: unsupported file type.`);
      else if (!file.size || file.size > MAX_SIZE) rejected.push(`${file.name}: choose a file between 1 byte and 25 MB.`);
      else accepted.push({ id: crypto.randomUUID(), name: file.name, size: file.size });
    }
    setFiles((current) => [...current, ...accepted]);
    setValidation(rejected);
  }

  async function convert() {
    if (run.current || !validChunks(preferences)) return;
    const controller = new AbortController();
    run.current = controller;
    const record = { id: crypto.randomUUID(), name: sample.filename, sampleId: sample.id, preferences, created: new Date().toISOString() };
    const append = (entry: HistoryRecord) => update((current) => ({ ...current, history: [entry, ...current.history] }));
    setProgress(0);
    setResult(null);
    setError("");
    setSaved("");
    try {
      const output = await demoConversion.convert(sample.id, preferences, setProgress, controller.signal);
      setResult(output);
      append({ ...record, status: "complete", result: output });
    } catch (cause) {
      if (controller.signal.aborted) return;
      const message = cause instanceof Error ? cause.message : "The demo conversion could not finish.";
      setError(message);
      append({ ...record, status: "failed", error: message });
    } finally {
      if (!controller.signal.aborted) setProgress(null);
      run.current = null;
    }
  }

  function save() {
    if (!result) return;
    const folder = data.folders.find(({ id }) => id === folderId);
    if (folderId && !folder) return;
    const doc = { ...result, id: crypto.randomUUID(), created: new Date().toISOString(), folderId: folder?.id ?? null };
    if (update((current) => ({ ...current, documents: [doc, ...current.documents] }))) {
      setSaving(false);
      setSaved(folder ? `Saved to ${folder.name}.` : "Saved to My Documents.");
    }
  }

  return <>
    <PageHeading title="New conversion" description="Check your files locally or generate an export from a bundled sample." />
    <div className="converter-columns">
      <section className="panel"><h2>Check your files</h2><p className="muted">The frontend checks filenames and sizes. Actual file conversion is unavailable in this preview.</p>
        <FileUpload accept={INPUT_FORMATS.map((format) => "." + format.toLowerCase()).join(",")} hint="PDF, DOCX, PPTX, XLSX, TXT, HTML · up to 25 MB each" onFiles={inspect} />
        {!!validation.length && <ul className="validation" role="alert">{validation.map((message, index) => <li key={index}>{message}</li>)}</ul>}
        {!!files.length && <ul className="checked-files">{files.map((file) => <li key={file.id}><FileText size={17} /><span>{file.name}<small>{formatSize(file.size)} · Valid type and size</small></span><button className="icon-button" aria-label={`Remove ${file.name}`} onClick={() => setFiles(files.filter(({ id }) => id !== file.id))}><X size={16} /></button></li>)}</ul>}
      </section>
      <section className="panel"><h2>Conversion options</h2><ConversionForm preferences={preferences} onChange={setCustom} disabled={progress !== null} /></section>
    </div>
    <section className="panel demo-converter">
      <div className="section-head"><div><span className="eyebrow">Bundled samples</span><h2>Run a demo conversion</h2><p className="muted">Generate a real export from the sample shown below. Processing progress is simulated.</p></div></div>
      <div className="demo-controls">
        <label className="field">Sample document<select value={sample.id} disabled={progress !== null} onChange={(event) => { setSampleId(event.target.value); setResult(null); setSaved(""); setError(""); }}>
          {SAMPLES.map((item) => <option key={item.id} value={item.id}>{item.filename}</option>)}
        </select></label>
        <Button onClick={() => downloadText(sample.filename, source)}>Download sample</Button>
        <Button variant="primary" disabled={progress !== null || !validChunks(preferences)} onClick={convert}>{progress === null ? "Convert sample" : "Converting…"} <ArrowRight size={17} /></Button>
      </div>
      {!validChunks(preferences) && <p className="validation" role="alert">Use a chunk size of 16–4096 and a whole-number overlap smaller than the chunk size.</p>}
      {progress !== null && <div className="progress-row" role="status"><progress aria-label="Demo conversion progress" max={100} value={progress} />{progress}%</div>}
      {error && <p role="alert" className="validation">{error}</p>}
      <div className="preview-grid">
        <TextPreview title="Source document" detail={`~${estimateTokens(source)} tokens`} value={source} />
        <TextPreview title="Structured output" detail={result?.format} value={result?.content ?? "Run the demo to see your sample output here."} />
      </div>
      {result && <div className="result-footer">
        <p role="status">{saved || `Demo conversion complete · ~${result.tokens} source tokens`}</p>
        <div className="actions"><OutputActions name={result.name} content={result.content} /><Button variant="primary" disabled={Boolean(saved)} onClick={() => { setFolderId(""); setSaving(true); }}><FolderPlus size={17} /> Save to collection</Button></div>
      </div>}
    </section>
    {saving && <Modal title="Save to collection" description="Choose where to keep this demo export." onClose={() => setSaving(false)}>
      <form onSubmit={(event) => { event.preventDefault(); save(); }}>
        <label className="field">Collection<select value={folderId} onChange={(event) => setFolderId(event.target.value)}><option value="">My Documents · no collection</option>{data.folders.map((folder) => <option key={folder.id} value={folder.id}>{folder.name}</option>)}</select></label>
        <div className="modal-actions"><Button onClick={() => setSaving(false)}>Cancel</Button><Button type="submit" variant="primary" disabled={Boolean(folderId) && !data.folders.some(({ id }) => id === folderId)}>Save document</Button></div>
      </form>
    </Modal>}
  </>;
}
