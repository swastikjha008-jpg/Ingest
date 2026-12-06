/**
 * Typed client for the Ingest API (/api/v1). Works in browsers and Node 18+ (global fetch).
 *
 * Authentication: pass `getAccessToken` (a Supabase session access token) from the browser, or `apiKey`
 * (an `ing_...` key) from servers/scripts. Never put the Supabase service key anywhere near this client.
 */

export type JobStatus = "queued" | "processing" | "completed" | "failed" | "cancelled";
export type DocumentStatus = "uploaded" | "processing" | "converted" | "failed";
export type OutputFormat = "markdown" | "json" | "jsonl" | "txt";
export type ChunkStrategy = "structural" | "fixed_token" | "hybrid";
export type Scope = "read" | "upload" | "convert";
export const TERMINAL_STATUSES: readonly JobStatus[] = ["completed", "failed", "cancelled"];

export interface ConversionOptions {
  engine?: "auto" | "lite" | "full";
  ocr?: "auto" | "off" | "force";
  ocr_languages?: string[];
  allow_fallback?: boolean;
  formats?: OutputFormat[];
  tokenizer?: string;
  chunk_strategy?: ChunkStrategy;
  chunk_size?: number;
  chunk_overlap?: number;
}

export interface JobBrief { id: string; status: JobStatus; current_stage: string; progress: number; error_code: string | null; created_at: string }
export interface ResultBrief { id: string; job_id: string; parser: string; parser_version: string; tokenizer: string; token_count: number; chunk_count: number }
export interface DocumentOut {
  id: string; original_filename: string; mime_type: string; format: string; file_size: number; sha256: string;
  page_count: number | null; status: DocumentStatus; collection_id: string | null; created_at: string; updated_at: string;
  latest_job: JobBrief | null; latest_result: ResultBrief | null;
}
export interface Page<T> { items: T[]; total: number; page: number; page_size: number }
export interface Job {
  id: string; document_id: string; status: JobStatus; current_stage: string; progress: number; options: ConversionOptions;
  attempt_count: number; max_attempts: number; cancel_requested: boolean; error_code: string | null; error_message: string | null;
  created_at: string; started_at: string | null; completed_at: string | null; retryable: boolean;
}
export interface Artifact { id: string; format: OutputFormat; file_size: number; sha256: string; created_at: string }
export interface ConversionResult {
  id: string; job_id: string; document_id: string; parser: string; parser_version: string; schema_version: string; tokenizer: string;
  token_count: number; chunk_count: number; processing_duration_ms: number; warnings: string[]; created_at: string; artifacts: Artifact[];
}
export interface ArtifactPreview { artifact_id: string; format: OutputFormat; size: number; truncated: boolean; content: string }
export interface DownloadLink { url: string; expires_in: number; filename: string }
export interface Collection { id: string; name: string; description: string | null; art_preset: string | null; document_count: number; created_at: string; updated_at: string }
export interface CollectionDetail extends Collection { documents: DocumentOut[] }
export interface ApiKey { id: string; name: string; key_prefix: string; scopes: Scope[]; last_used_at: string | null; expires_at: string | null; revoked_at: string | null; created_at: string }
export interface ApiKeyCreated extends ApiKey { key: string }
export interface Usage {
  documents: number; collections: number; storage_used_bytes: number; storage_quota_bytes: number; conversions_completed: number;
  conversions_failed: number; conversions_active: number; tokens_processed: number; chunks_generated: number; limits: Record<string, number>;
}
export interface Capabilities {
  processing_mode: "lite" | "full";
  engines: { lite: { available: boolean; parser: string; limitations: string[] }; full: { available: boolean; parser: string; reason_unavailable: string | null } };
  features: { ocr: boolean; layout_analysis: boolean; table_structure: boolean; page_provenance: boolean; pdf_text_extraction: boolean; office_formats: boolean };
  formats: string[]; output_formats: OutputFormat[]; chunk_strategies: ChunkStrategy[]; tokenizers: string[];
  limits: { max_upload_size_mb: number; max_pdf_pages: number; max_concurrent_jobs_per_user: number; max_processing_seconds: number;
            chunk_size: { min: number; max: number; default: number }; user_storage_quota_mb: number };
  defaults: { chunk_size: number; chunk_overlap: number; tokenizer: string; chunk_strategy: ChunkStrategy };
}
export interface ListDocumentsParams { q?: string; format?: string; status?: DocumentStatus; collection_id?: string; unfiled?: boolean; page?: number; page_size?: number; sort?: "created_desc" | "created_asc" | "name" }

/** Every non-2xx response becomes an ApiError carrying the server's machine-readable error. */
export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public requestId: string | null, public retryable: boolean) {
    super(message);
    this.name = "ApiError";
  }
  get isUnauthenticated(): boolean { return this.status === 401; }
}

export interface ClientOptions {
  baseUrl: string;
  /** Called before every request; return the current Supabase access token (refreshing if needed). */
  getAccessToken?: () => Promise<string | null> | string | null;
  apiKey?: string;
  /** Called on 401 so the app can sign the user out / redirect to sign-in. */
  onUnauthorized?: () => void;
  fetch?: typeof fetch;
}

export interface WaitOptions {
  signal?: AbortSignal;
  onUpdate?: (job: Job) => void;
  initialDelayMs?: number;
  maxDelayMs?: number;
  backoff?: number;
}

export class IngestClient {
  private readonly base: string;
  private readonly f: typeof fetch;
  constructor(private readonly opts: ClientOptions) {
    this.base = opts.baseUrl.replace(/\/+$/, "") + "/api/v1";
    this.f = opts.fetch ?? ((...a) => fetch(...a));
  }

  private async request<T>(method: string, path: string, init: { query?: Record<string, unknown>; json?: unknown; form?: FormData; headers?: Record<string, string>; signal?: AbortSignal } = {}): Promise<T> {
    const url = new URL(this.base + path, typeof location !== "undefined" ? location.href : undefined);
    for (const [k, v] of Object.entries(init.query ?? {})) if (v !== undefined && v !== null) url.searchParams.set(k, String(v));
    const headers: Record<string, string> = { Accept: "application/json", ...init.headers };
    const token = this.opts.apiKey ?? (await this.opts.getAccessToken?.());
    if (token) headers.Authorization = `Bearer ${token}`;
    let body: BodyInit | undefined;
    if (init.json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(init.json); }
    else if (init.form) body = init.form;
    let res: Response;
    try {
      res = await this.f(url.toString(), { method, headers, body, signal: init.signal });
    } catch (e) {
      if ((e as Error).name === "AbortError") throw e;
      throw new ApiError(0, "NETWORK_ERROR", "Could not reach the Ingest API. Check your connection and that the backend is running.", null, true);
    }
    if (res.status === 204) return undefined as T;
    const text = await res.text();
    let data: any = null;
    try { data = text ? JSON.parse(text) : null; } catch { /* non-JSON error page from a proxy */ }
    if (!res.ok) {
      const e = data?.error;
      if (res.status === 401) this.opts.onUnauthorized?.();
      throw new ApiError(res.status, e?.code ?? "HTTP_ERROR", e?.message ?? `Request failed (${res.status}).`, e?.request_id ?? res.headers.get("x-request-id"), Boolean(e?.retryable) || res.status >= 502);
    }
    return data as T;
  }

  // system
  health() { return this.request<{ status: string }>("GET", "/health"); }
  ready() { return this.request<{ status: string; checks: Record<string, boolean> }>("GET", "/ready"); }
  capabilities() { return this.request<Capabilities>("GET", "/capabilities"); }

  // documents
  uploadDocument(file: Blob, opts: { filename?: string; collectionId?: string | null; signal?: AbortSignal } = {}) {
    const form = new FormData();
    form.append("file", file, opts.filename ?? (file as File).name ?? "document");
    if (opts.collectionId) form.append("collection_id", opts.collectionId);
    return this.request<DocumentOut>("POST", "/documents/upload", { form, signal: opts.signal });
  }
  listDocuments(params: ListDocumentsParams = {}) { return this.request<Page<DocumentOut>>("GET", "/documents", { query: { ...params } }); }
  getDocument(id: string) { return this.request<DocumentOut>("GET", `/documents/${id}`); }
  renameDocument(id: string, original_filename: string) { return this.request<DocumentOut>("PATCH", `/documents/${id}`, { json: { original_filename } }); }
  deleteDocument(id: string) { return this.request<void>("DELETE", `/documents/${id}`); }
  moveDocument(id: string, collectionId: string | null) { return this.request<DocumentOut>("PUT", `/documents/${id}/collection`, { json: { collection_id: collectionId } }); }

  // conversions
  convert(documentId: string, options: ConversionOptions = {}, opts: { idempotencyKey?: string } = {}) {
    return this.request<Job>("POST", `/documents/${documentId}/convert`, { json: options, headers: opts.idempotencyKey ? { "Idempotency-Key": opts.idempotencyKey } : undefined });
  }
  listJobs(params: { status?: JobStatus; document_id?: string; page?: number; page_size?: number } = {}) { return this.request<Page<Job>>("GET", "/jobs", { query: { ...params } }); }
  getJob(id: string, signal?: AbortSignal) { return this.request<Job>("GET", `/jobs/${id}`, { signal }); }
  cancelJob(id: string) { return this.request<Job>("POST", `/jobs/${id}/cancel`); }
  retryJob(id: string) { return this.request<Job>("POST", `/jobs/${id}/retry`); }
  getResult(jobId: string) { return this.request<ConversionResult>("GET", `/jobs/${jobId}/result`); }

  /** Polls with exponential backoff and stops as soon as the job reaches a terminal state. */
  async waitForJob(jobId: string, o: WaitOptions = {}): Promise<Job> {
    let delay = o.initialDelayMs ?? 500;
    const max = o.maxDelayMs ?? 5000, factor = o.backoff ?? 1.5;
    for (;;) {
      const job = await this.getJob(jobId, o.signal);
      o.onUpdate?.(job);
      if (TERMINAL_STATUSES.includes(job.status)) return job;
      await sleep(delay, o.signal);
      delay = Math.min(max, Math.round(delay * factor));
    }
  }

  // artifacts
  previewArtifact(id: string) { return this.request<ArtifactPreview>("GET", `/artifacts/${id}/preview`); }
  downloadLink(id: string) { return this.request<DownloadLink>("GET", `/artifacts/${id}/download`); }

  // collections
  createCollection(body: { name: string; description?: string | null; art_preset?: string | null }) { return this.request<Collection>("POST", "/collections", { json: body }); }
  listCollections() { return this.request<Collection[]>("GET", "/collections"); }
  getCollection(id: string) { return this.request<CollectionDetail>("GET", `/collections/${id}`); }
  updateCollection(id: string, body: { name?: string; description?: string | null; art_preset?: string | null }) { return this.request<Collection>("PATCH", `/collections/${id}`, { json: body }); }
  /** Documents are kept and move back to "My Documents". */
  deleteCollection(id: string) { return this.request<void>("DELETE", `/collections/${id}`); }

  // developer
  createApiKey(body: { name: string; scopes: Scope[]; expires_in_days?: number }) { return this.request<ApiKeyCreated>("POST", "/api-keys", { json: body }); }
  listApiKeys() { return this.request<ApiKey[]>("GET", "/api-keys"); }
  revokeApiKey(id: string) { return this.request<void>("DELETE", `/api-keys/${id}`); }
  usage() { return this.request<Usage>("GET", "/usage"); }
}

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new DOMException("Aborted", "AbortError"));
    const t = setTimeout(() => { signal?.removeEventListener("abort", onAbort); resolve(); }, ms);
    const onAbort = () => { clearTimeout(t); reject(new DOMException("Aborted", "AbortError")); };
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}
