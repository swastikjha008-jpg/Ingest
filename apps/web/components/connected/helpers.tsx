"use client";

import { ApiError, type IngestClient, type OutputFormat } from "@ingest/api-client";
import { useCallback, useEffect, useState } from "react";

export const FORMATS: { value: OutputFormat; label: string }[] = [
  { value: "markdown", label: "Markdown" }, { value: "json", label: "JSON" }, { value: "jsonl", label: "JSONL" }, { value: "txt", label: "TXT" },
];

export function readableError(error: unknown) {
  if (error instanceof ApiError) return [error.message, error.requestId ? `Request ID: ${error.requestId}` : ""].filter(Boolean).join(" ");
  return error instanceof Error ? error.message : "Something went wrong. Please try again.";
}

export function useRemote<T>(load: () => Promise<T>, refreshToken = 0) {
  const [state, setState] = useState<{ load: typeof load; data?: T; error?: string }>();
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision((value) => value + 1), []);
  useEffect(() => {
    let current = true;
    load().then((data) => {
      if (current) setState({ load, data });
    }, (error) => {
      if (current) setState({ load, error: readableError(error) });
    });
    return () => { current = false; };
  }, [load, revision, refreshToken]);
  return { data: state?.load === load ? state.data : undefined, error: state?.load === load ? state.error : undefined, refresh };
}

export async function downloadArtifact(client: IngestClient, id: string) {
  const link = await client.downloadLink(id);
  const url = new URL(link.url, window.location.origin);
  if (!["http:", "https:"].includes(url.protocol)) throw new Error("The download URL is invalid.");
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) throw new Error("The export could not be downloaded. Please try again.");
  const objectUrl = URL.createObjectURL(await response.blob());
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = link.filename;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}
