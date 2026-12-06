"use client";

import { type Job, type ConversionOptions } from "@ingest/api-client";
import { ArrowRight, FileText, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Button } from "@/components/ui/button";
import { FileUpload } from "@/components/ui/file-upload";
import { PageHeading } from "@/components/workspace/shared";
import { formatSize } from "@/lib/download";
import { readableError, FORMATS, useRemote } from "./helpers";
import { ResultPanel } from "./results";
import { useConnectedSession } from "./session";

type QueueFile = { id: string; file: File; documentId?: string };
type Output = { name: string; jobId: string };
const initialOptions: Required<Pick<ConversionOptions, "engine" | "ocr" | "chunk_size" | "chunk_overlap" | "chunk_strategy">> =
  { engine: "auto", ocr: "auto", chunk_size: 512, chunk_overlap: 64, chunk_strategy: "hybrid" };

export function ConnectedConverter() {
  const { client } = useConnectedSession();
  const retryId = useSearchParams().get("retry");
  const options = useRemote(useCallback(() => client.capabilities(), [client]));
  const collections = useRemote(useCallback(() => client.listCollections(), [client]));
  const retry = useRemote(useCallback(() => retryId ? client.getJob(retryId) : Promise.resolve(null), [client, retryId]));
  const [queued, setQueued] = useState<QueueFile[]>([]);
  const [mode, setMode] = useState(initialOptions);
  const [preferred, setPreferred] = useState("markdown");
  const [destination, setDestination] = useState("");
  const [issues, setIssues] = useState<string[]>([]);
  const [outputs, setOutputs] = useState<Output[]>([]);
  const [selected, setSelected] = useState("");
  const [active, setActive] = useState<{ name: string; job?: Job }>();
  const [cancelPending, setCancelPending] = useState(false);
  const flow = useRef<AbortController | null>(null);
  const pendingKey = useRef(new Map<string, string>());
  const caps = options.data;
  const activeSettings: ConversionOptions = retry.data?.options ?? mode;
  const max = caps?.limits.max_upload_size_mb ?? 10;
  const minChunk = caps?.limits.chunk_size.min ?? 32;
  const maxChunk = caps?.limits.chunk_size.max ?? 8192;
  const chunk = activeSettings.chunk_size ?? 512;
  const overlap = activeSettings.chunk_overlap ?? 64;
  const valid = Number.isInteger(chunk) && chunk >= minChunk && chunk <= maxChunk && Number.isInteger(overlap) && overlap >= 0 && overlap < chunk;
  const currentOutput = outputs.find(({ jobId }) => jobId === selected) ?? outputs[0];

  useEffect(() => () => flow.current?.abort(), []);

  function addFiles(files: File[]) {
    const messages: string[] = [];
    const accepted: QueueFile[] = [];
    for (const file of files) {
      const extension = file.name.split(".").pop()?.toLowerCase();
      if (!file.name.includes(".") || !caps?.formats.some((format) => format.toLowerCase() === extension)) messages.push(`${file.name}: file format is unsupported.`);
      else if (!file.size || file.size > max * 1024 * 1024) messages.push(`${file.name}: choose a non-empty file up to ${max} MB.`);
      else if (accepted.length + queued.length < 20) accepted.push({ id: crypto.randomUUID(), file });
      else messages.push("Convert the current batch before adding more than 20 files.");
    }
    setQueued((current) => [...current, ...accepted]);
    setIssues([...new Set(messages)]);
  }

  async function run() {
    if (flow.current || !caps || !valid || (!queued.length && !retry.data)) return;
    const controller = new AbortController();
    flow.current = controller;
    setIssues([]);
    const optionsForJob = { ...activeSettings, formats: activeSettings.formats ?? caps.output_formats };
    const sources = retry.data
      ? [{ id: retry.data.id, name: "Saved document", documentId: retry.data.document_id, retryJob: retry.data }]
      : queued.map((item) => ({ ...item, name: item.file.name, retryJob: undefined }));
    try {
      for (const item of sources) {
        if (controller.signal.aborted) break;
        setActive({ name: item.name });
        try {
          let documentId = item.documentId;
          if (!documentId && "file" in item) {
            documentId = (await client.uploadDocument(item.file, { collectionId: destination || undefined, signal: controller.signal })).id;
            const persistedId = documentId;
            setQueued((rows) => rows.map((row) => row.id === item.id ? { ...row, documentId: persistedId } : row));
          }
          if (!documentId || controller.signal.aborted) break;
          let idempotencyKey = pendingKey.current.get(item.id);
          if (!idempotencyKey) {
            idempotencyKey = crypto.randomUUID();
            pendingKey.current.set(item.id, idempotencyKey);
          }
          const started = item.retryJob?.retryable
            ? await client.retryJob(item.retryJob.id)
            : await client.convert(documentId, "file" in item && !item.name.toLowerCase().endsWith(".pdf")
              ? { ...optionsForJob, ocr: "off" } : optionsForJob, { idempotencyKey });
          const job = await client.waitForJob(started.id, { signal: controller.signal, onUpdate: (update) => setActive({ name: item.name, job: update }) });
          pendingKey.current.delete(item.id);
          if (job.status === "completed") {
            setOutputs((results) => [...results, { name: item.name, jobId: job.id }]);
            setSelected(job.id);
            setQueued((rows) => rows.filter(({ id }) => id !== item.id));
          } else {
            setIssues((messages) => [...messages, `${item.name}: ${job.error_message ?? "Conversion was cancelled."}`]);
            if (job.status === "cancelled") break;
          }
        } catch (error) {
          if (!controller.signal.aborted) setIssues((messages) => [...messages, `${item.name}: ${readableError(error)}`]);
        }
      }
    } finally {
      if (!controller.signal.aborted) { setActive(undefined); setCancelPending(false); }
      flow.current = null;
    }
  }

  const busy = Boolean(active);
  return <>
    <PageHeading title="New conversion" description="Upload documents, track processing, and download structured exports." />
    {options.error && <p className="validation" role="alert">{options.error} <Button onClick={options.refresh}>Reconnect</Button></p>}
    {!caps && !options.error && <p className="panel" role="status">Checking available conversion options…</p>}
    {retry.error && <p className="validation" role="alert">{retry.error}</p>}
    {caps && <div className="converter-columns">
      <section className="panel">
        <h2>{retry.data ? "Run again" : "Upload documents"}</h2>
        {retry.data ? <p className="muted">This uses the original document and the settings from its conversion run.</p> : <>
          <p className="muted">Files and results are saved to your private workspace.</p>
          {!busy && <FileUpload accept={caps.formats.map((format) => "." + format.toLowerCase()).join(",")} hint={`${caps.formats.map((format) => format.toUpperCase()).join(", ")} · up to ${max} MB each`} onFiles={addFiles} />}
          <ul className="checked-files">{queued.map(({ id, file }) => <li key={id}><FileText size={17} /><span>{file.name}<small>{formatSize(file.size)}</small></span><button type="button" className="icon-button" aria-label={`Remove ${file.name}`} disabled={busy} onClick={() => {
            pendingKey.current.delete(id); setQueued((items) => items.filter((item) => item.id !== id));
          }}><X size={16} /></button></li>)}</ul>
          <label className="field mt-4">Save to collection<select disabled={busy} value={destination} onChange={(event) => setDestination(event.target.value)}>
            <option value="">My Documents · no collection</option>
            {(collections.data ?? []).map((folder) => <option value={folder.id} key={folder.id}>{folder.name}</option>)}
          </select></label>
          {collections.error && <p className="micro" role="alert">{collections.error}</p>}
        </>}
      </section>
      <section className="panel">
        <h2>Conversion options</h2>
        <fieldset className="conversion-options" disabled={busy || Boolean(retry.data)}>
          <label className="field">Processing engine<select value={activeSettings.engine ?? "auto"} onChange={(event) => setMode({ ...mode, engine: event.target.value as typeof mode.engine, ocr: "auto" })}>
            <option value="auto">Automatic</option><option value="lite">Lite · text extraction</option><option value="full" disabled={!caps.engines.full.available}>Full · layout and OCR</option>
          </select></label>
          <label className="field">OCR<select value={activeSettings.ocr ?? "auto"} disabled={!caps.features.ocr || activeSettings.engine === "lite"} onChange={(event) => setMode({ ...mode, ocr: event.target.value as typeof mode.ocr })}>
            <option value="auto">Automatic</option><option value="off">Off</option><option value="force">Always for PDFs</option>
          </select></label>
          {!caps.features.ocr && <p className="micro">This deployment runs Lite mode. Scanned PDFs require Full mode.</p>}
          <label className="field">Chunk strategy<select value={activeSettings.chunk_strategy ?? "hybrid"} onChange={(event) => setMode({ ...mode, chunk_strategy: event.target.value as typeof mode.chunk_strategy })}>
            {caps.chunk_strategies.map((strategy) => <option key={strategy} value={strategy}>{strategy.replaceAll("_", " ")}</option>)}
          </select></label>
          <div className="form-row"><label className="field">Chunk size<input type="number" value={Number.isNaN(chunk) ? "" : chunk} min={minChunk} max={maxChunk} onChange={(event) => setMode({ ...mode, chunk_size: event.target.valueAsNumber })} /></label>
            <label className="field">Chunk overlap<input type="number" value={Number.isNaN(overlap) ? "" : overlap} min={0} max={chunk - 1 || undefined} onChange={(event) => setMode({ ...mode, chunk_overlap: event.target.valueAsNumber })} /></label></div>
          <label className="field">Preview format<select value={preferred} onChange={(event) => setPreferred(event.target.value)}>{FORMATS.filter(({ value }) => caps.output_formats.includes(value)).map(({ value, label }) => <option key={value} value={value}>{label}</option>)}</select></label>
        </fieldset>
        {!valid && <p className="validation" role="alert">Use a chunk size of {minChunk}–{maxChunk} and an overlap smaller than the chunk size.</p>}
        <Button className="mt-4" variant="primary" disabled={busy || !valid || (!queued.length && !retry.data)} onClick={run}>
          {busy ? "Converting…" : retry.data ? "Run conversion again" : `Convert ${queued.length || ""} ${queued.length === 1 ? "document" : "documents"}`} <ArrowRight size={16} />
        </Button>
      </section>
    </div>}
    {active && <div className="panel mt-4">
      <div role="status"><strong>{active.name}</strong><div className="progress-row"><progress value={active.job?.progress} max={100} aria-label="Conversion progress" /><span>{active.job ? `${active.job.current_stage.replaceAll("_", " ")} · ${active.job.progress}%` : "Uploading or starting…"}</span></div></div>
      {active.job && !["completed", "failed", "cancelled"].includes(active.job.status) && <Button className="mt-3" disabled={cancelPending} onClick={async () => {
        if (!active.job) return;
        setCancelPending(true);
        try { await client.cancelJob(active.job.id); }
        catch (error) { setIssues((items) => [...items, readableError(error)]); setCancelPending(false); }
      }}>{cancelPending ? "Cancellation requested…" : "Cancel conversion"}</Button>}
    </div>}
    {!!issues.length && <ul className="validation" role="alert">{issues.map((message, index) => <li key={index}>{message}</li>)}</ul>}
    {currentOutput && <section className="panel mt-4"><h2>Conversion results</h2>
      <label className="field mt-3">Document<select value={currentOutput.jobId} onChange={(event) => setSelected(event.target.value)}>{outputs.map(({ name, jobId }, index) => <option value={jobId} key={`${jobId}-${index}`}>{name}</option>)}</select></label>
      <ResultPanel key={currentOutput.jobId} jobId={currentOutput.jobId} preferred={preferred} />
    </section>}
  </>;
}
