"use client";

import type { Job, JobStatus, Scope } from "@ingest/api-client";
import Link from "next/link";
import { ArrowRight, LogOut, Plus } from "lucide-react";
import { useCallback, useState } from "react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { CopyButton } from "@/components/workspace/preview";
import { Empty, PageHeading } from "@/components/workspace/shared";
import { formatDate, formatSize } from "@/lib/download";
import { readableError, useRemote } from "./helpers";
import { RemoteDocumentDrawer, RemoteDocuments } from "./library";
import { ResultPanel } from "./results";
import { useConnectedSession } from "./session";

const JOB_STATUSES: JobStatus[] = ["queued", "processing", "completed", "failed", "cancelled"];

export function ConnectedOverview() {
  const { client, session } = useConnectedSession();
  const overview = useRemote(useCallback(async () => {
    const [usage, docs] = await Promise.all([client.usage(), client.listDocuments({ page_size: 5 })]);
    return { usage, docs: docs.items };
  }, [client]));
  const [id, setId] = useState("");
  const name = typeof session.user.user_metadata?.display_name === "string" ? session.user.user_metadata.display_name : null;
  return <>
    <PageHeading title={name ? `Welcome, ${name}` : "Workspace overview"} description="Track your document pipeline, find recent exports, and manage collections." action={<Button asChild variant="primary"><Link href="/workspace/convert"><Plus size={16} /> New conversion</Link></Button>} />
    {overview.error && <p className="validation" role="alert">{overview.error} <Button onClick={overview.refresh}>Try again</Button></p>}
    {!overview.data && !overview.error && <p role="status">Loading workspace…</p>}
    {overview.data && <>
      <dl className="stat-grid">{([
        ["Documents", overview.data.usage.documents], ["Collections", overview.data.usage.collections],
        ["Completed runs", overview.data.usage.conversions_completed], ["Active runs", overview.data.usage.conversions_active],
      ] as const).map(([label, value]) => <div key={label} className="panel stat"><dt>{label}</dt><dd>{value.toLocaleString()}</dd></div>)}</dl>
      <section className="panel workspace-section"><div className="section-head"><h2>Recent documents</h2><Link className="text-link" href="/workspace/documents">My documents <ArrowRight size={15} /></Link></div>
        {overview.data.docs.length ? <RemoteDocuments documents={overview.data.docs} onOpen={setId} /> : <Empty title="No documents yet" description="Upload your first document to convert it and save its exports." />}
      </section>
      <div className="actions mt-5"><Button asChild><Link href="/workspace/collections">Open collections</Link></Button><Button asChild><Link href="/workspace/history">Conversion history</Link></Button></div>
    </>}
    {id && <RemoteDocumentDrawer key={id} id={id} close={() => setId("")} refresh={overview.refresh} />}
  </>;
}

export function ConnectedHistory() {
  const { client } = useConnectedSession();
  const [status, setStatus] = useState<JobStatus | "">("");
  const [page, setPage] = useState(1);
  const [active, setActive] = useState<Job>();
  const jobs = useRemote(useCallback(async () => {
    const [runs, docs] = await Promise.all([client.listJobs({ status: status || undefined, page }), client.listDocuments({ page_size: 100 })]);
    return { runs, names: new Map(docs.items.map((doc) => [doc.id, doc.original_filename])) };
  }, [client, page, status]));
  const nameFor = (job: Job) => jobs.data?.names.get(job.document_id) ?? `Document ${job.document_id.slice(0, 8)}`;
  const running = (job: Job) => job.status === "queued" || job.status === "processing";

  return <>
    <PageHeading title="Conversion history" description="Inspect completed exports, processing status and retry options." />
    <div className="filter-bar"><label className="field inline-field">Status<select value={status} onChange={(event) => { setStatus(event.target.value as JobStatus | ""); setPage(1); }}>
      <option value="">All statuses</option>{JOB_STATUSES.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
      <Button onClick={jobs.refresh}>Refresh</Button></div>
    {jobs.error && <p className="validation" role="alert">{jobs.error} <Button onClick={jobs.refresh}>Try again</Button></p>}
    {!jobs.error && !jobs.data && <p role="status">Loading conversion history…</p>}
    {jobs.data && (jobs.data.runs.items.length ? <div className="table-scroll"><table className="history-table">
      <thead><tr><th scope="col">Document</th><th scope="col">Date</th><th scope="col">Status</th><th scope="col">Action</th></tr></thead>
      <tbody>{jobs.data.runs.items.map((job) => <tr key={job.id}><td><button type="button" className="text-link" onClick={() => setActive(job)}>{nameFor(job)}</button></td>
        <td>{formatDate(job.created_at)}</td><td><span className={`history-status ${job.status === "failed" ? "failed" : ""}`}>{job.status}</span></td>
        <td>{running(job) ? <Button onClick={() => setActive(job)}>View status</Button> : <Button asChild><Link href={`/workspace/convert?retry=${job.id}`}>{job.retryable ? "Retry" : "Run again"}</Link></Button>}</td></tr>)}</tbody>
    </table></div> : <Empty title="No matching conversions" description="Upload a document or try a different status filter." />)}
    {jobs.data && (page > 1 || jobs.data.runs.total > page * jobs.data.runs.page_size) && <div className="actions mt-4">
      <Button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button><span>Page {page}</span><Button disabled={jobs.data.runs.total <= page * jobs.data.runs.page_size} onClick={() => setPage(page + 1)}>Next</Button>
    </div>}
    {active && <RunDetails key={active.id} active={active} title={nameFor(active)} onClose={() => { setActive(undefined); jobs.refresh(); }} />}
  </>;
}

function RunDetails({ active, title, onClose }: { active: Job; title: string; onClose: () => void }) {
  const { client } = useConnectedSession();
  const current = useRemote(useCallback(() => client.getJob(active.id), [client, active.id]));
  const job = current.data ?? active;
  return <Modal title={title} description={`${job.status} · ${formatDate(job.created_at)}`} drawer onClose={onClose}>
    {current.error && <p className="validation" role="alert">{current.error}</p>}
    {job.status === "completed" ? <ResultPanel jobId={job.id} /> : <p className="muted">{job.error_message ?? `${job.current_stage.replaceAll("_", " ")} · ${job.progress}%`}</p>}
    <Button className="mt-3" onClick={current.refresh}>Refresh status</Button>
  </Modal>;
}

export function ConnectedSettings() {
  const { client, session, signOut } = useConnectedSession();
  const remote = useRemote(useCallback(async () => {
    const [usage, capabilities] = await Promise.all([client.usage(), client.capabilities()]);
    return { usage, capabilities };
  }, [client]));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return <>
    <PageHeading title="Settings" description="Manage your account session and review processing limits and storage usage." />
    <div className="settings-grid">
      <section className="panel"><h2>Account</h2><p className="muted">{session.user.email}</p>
        <Button className="mt-3" disabled={busy} onClick={async () => {
          setBusy(true); setError("");
          try { await signOut(); } catch (cause) { setError(readableError(cause)); } finally { setBusy(false); }
        }}><LogOut size={16} /> Sign out</Button>{error && <p className="validation" role="alert">{error}</p>}
      </section>
      <section className="panel"><h2>Storage and processing</h2>
        {remote.error && <p className="validation" role="alert">{remote.error} <Button onClick={remote.refresh}>Try again</Button></p>}
        {!remote.data && !remote.error && <p role="status">Loading usage…</p>}
        {remote.data && <dl className="connected-stack mt-3">
          <div><dt>Storage</dt><dd className="muted">{formatSize(remote.data.usage.storage_used_bytes)} of {formatSize(remote.data.usage.storage_quota_bytes)}</dd></div>
          <div><dt>Processing engine</dt><dd className="muted">{remote.data.capabilities.processing_mode === "full" ? "Full" : "Lite"}</dd></div>
          <div><dt>Maximum upload</dt><dd className="muted">{remote.data.capabilities.limits.max_upload_size_mb} MB per file</dd></div>
        </dl>}
      </section>
    </div>
  </>;
}

const SCOPES: Scope[] = ["read", "upload", "convert"];
const examples = {
  cURL: `curl -X POST "YOUR_INGEST_URL/api/v1/documents/upload" \\
  -H "Authorization: Bearer YOUR_INGEST_KEY" \\
  -F "file=@document.pdf"`,
  TypeScript: `import { IngestClient } from "@ingest/api-client";

const client = new IngestClient({
  baseUrl: process.env.INGEST_URL!,
  apiKey: process.env.INGEST_KEY,
});
const document = await client.uploadDocument(file);
const job = await client.convert(document.id);
const run = await client.waitForJob(job.id);
if (run.status === "completed") console.log(await client.getResult(run.id));`,
};

export function ConnectedDevelopers() {
  const { client } = useConnectedSession();
  const keys = useRemote(useCallback(() => client.listApiKeys(), [client]));
  const [lang, setLang] = useState<keyof typeof examples>("cURL");
  const [label, setLabel] = useState("");
  const [scopes, setScopes] = useState<Scope[]>(SCOPES);
  const [issued, setIssued] = useState("");
  const [revoke, setRevoke] = useState<{ id: string; name: string }>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  return <>
    <PageHeading title="Developer API" description="Upload a document, start a conversion job and fetch its completed exports from your own code." />
    <section className="api-code"><header><span>Upload and convert</span><CopyButton key={lang} text={examples[lang]} label="Copy example" /></header>
      <div className="segmented api-langs" role="group" aria-label="Example language">{(Object.keys(examples) as (keyof typeof examples)[]).map((item) => <button type="button" aria-pressed={lang === item} key={item} onClick={() => setLang(item)}>{item}</button>)}</div>
      <pre tabIndex={0}><code>{examples[lang]}</code></pre>
    </section>
    <section className="panel mt-4"><h2>API keys</h2><p className="muted">Keys are scoped to your account. Copy a new key when it appears.</p>
      <form className="connected-stack mt-3" onSubmit={async (event) => {
        event.preventDefault(); if (!label.trim() || !scopes.length) return;
        setError(""); setBusy(true);
        try { const key = await client.createApiKey({ name: label.trim(), scopes }); setIssued(key.key); setLabel(""); keys.refresh(); }
        catch (cause) { setError(readableError(cause)); }
        finally { setBusy(false); }
      }}>
        <label className="field">Key name<input maxLength={120} required value={label} onChange={(event) => setLabel(event.target.value)} /></label>
        <fieldset className="actions"><legend className="micro">Scopes</legend>{SCOPES.map((scope) => <label key={scope} className="inline-flex items-center gap-1"><input type="checkbox" checked={scopes.includes(scope)} onChange={(event) => setScopes(event.target.checked ? [...scopes, scope] : scopes.filter((item) => item !== scope))} />{scope}</label>)}</fieldset>
        <div><Button type="submit" variant="primary" disabled={busy || !label.trim() || !scopes.length}>Create key</Button></div>
      </form>
      {error && <p className="validation" role="alert">{error}</p>}
      {keys.error && <p className="validation" role="alert">{keys.error} <Button onClick={keys.refresh}>Try again</Button></p>}
      {!keys.data && !keys.error && <p role="status">Loading API keys…</p>}
      {keys.data && <ul className="document-list mt-4">{keys.data.map((key) => <li key={key.id} className="justify-between gap-3 p-3"><div><strong>{key.name}</strong><p className="micro">ing_{key.key_prefix}… · {key.scopes.join(", ")}{key.revoked_at ? " · revoked" : ""}</p></div>
        {!key.revoked_at && <Button variant="danger" onClick={() => { setError(""); setRevoke(key); }}>Revoke</Button>}</li>)}</ul>}
    </section>
    {issued && <Modal title="Copy your new key" description="This is the only time the full key is shown." onClose={() => setIssued("")}>
      <code className="block break-all">{issued}</code><div className="modal-actions"><CopyButton text={issued} label="Copy API key" /><Button onClick={() => setIssued("")}>Done</Button></div>
    </Modal>}
    {revoke && <Modal title={`Revoke ${revoke.name}?`} description="Requests using this key will stop working immediately." onClose={() => setRevoke(undefined)}>
      {error && <p className="validation" role="alert">{error}</p>}
      <div className="modal-actions"><Button disabled={busy} onClick={() => setRevoke(undefined)}>Cancel</Button><Button disabled={busy} variant="danger" onClick={async () => {
        setBusy(true); setError("");
        try { await client.revokeApiKey(revoke.id); setRevoke(undefined); keys.refresh(); }
        catch (cause) { setError(readableError(cause)); }
        finally { setBusy(false); }
      }}>Revoke key</Button></div>
    </Modal>}
  </>;
}
