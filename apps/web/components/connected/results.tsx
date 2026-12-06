"use client";

import { useCallback, useState } from "react";
import { Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { CopyButton, TextPreview } from "@/components/workspace/preview";
import { useConnectedSession } from "./session";
import { downloadArtifact, FORMATS, readableError, useRemote } from "./helpers";

export function ResultPanel({ jobId, preferred }: { jobId: string; preferred?: string }) {
  const { client } = useConnectedSession();
  const { data: result, error, refresh } = useRemote(useCallback(() => client.getResult(jobId), [client, jobId]));
  const [selected, setSelected] = useState("");
  const artifact = result?.artifacts.find(({ format }) => format === (selected || preferred)) ?? result?.artifacts[0];
  const artifactId = artifact?.id;
  const preview = useRemote(useCallback(() => artifactId ? client.previewArtifact(artifactId) : Promise.resolve(null), [client, artifactId]));
  const [downloadError, setDownloadError] = useState("");
  const [downloading, setDownloading] = useState(false);

  if (error) return <div className="validation" role="alert">{error} <Button onClick={refresh}>Try again</Button></div>;
  if (!result) return <p role="status">Loading conversion result…</p>;

  return <div className="connected-stack">
    <p className="muted">{result.token_count.toLocaleString()} tokens ({result.tokenizer}) · {result.chunk_count.toLocaleString()} chunks · {result.parser}</p>
    {result.warnings.length > 0 && <ul className="notice flex-col items-start" aria-label="Conversion notes">{result.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>}
    <div className="segmented" role="group" aria-label="Export format">
      {result.artifacts.map(({ id, format }) => <button key={id} type="button" aria-pressed={artifact?.id === id} onClick={() => { setDownloadError(""); setSelected(format); }}>
        {FORMATS.find(({ value }) => value === format)?.label ?? format}
      </button>)}
    </div>
    {preview.error && <div className="validation" role="alert">{preview.error} <Button onClick={preview.refresh}>Try again</Button></div>}
    {artifact && !preview.error && !preview.data && <p role="status">Loading preview…</p>}
    {preview.data && <TextPreview title="Structured output" detail={preview.data.truncated ? "Partial preview" : undefined} value={preview.data.content} />}
    {preview.data?.truncated && <p className="micro">Download the complete export to see the remaining content.</p>}
    {artifact && <div className="actions">
      {preview.data && <CopyButton key={artifact.id} text={preview.data.content} label={preview.data.truncated ? "Copy preview" : "Copy output"} />}
      <Button disabled={downloading} onClick={async () => {
        setDownloadError(""); setDownloading(true);
        try { await downloadArtifact(client, artifact.id); }
        catch (cause) { setDownloadError(readableError(cause)); }
        finally { setDownloading(false); }
      }}><Download size={16} /> {downloading ? "Preparing…" : "Download export"}</Button>
    </div>}
    {downloadError && <p role="alert" className="validation">{downloadError}</p>}
  </div>;
}
