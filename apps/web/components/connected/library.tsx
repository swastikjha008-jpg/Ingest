"use client";

import Link from "next/link";
import { ArrowUpRight, FileText, FolderOpen, Plus } from "lucide-react";
import { useCallback, useState } from "react";
import type { Collection, DocumentOut } from "@ingest/api-client";
import { FolderCard } from "@/components/collections/folder-card";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { Empty, PageHeading, SearchField } from "@/components/workspace/shared";
import { formatDate, formatSize } from "@/lib/download";
import { readableError, useRemote } from "./helpers";
import { ResultPanel } from "./results";
import { useConnectedSession } from "./session";

export function RemoteDocuments({ documents, onOpen, grid = false }: { documents: DocumentOut[]; onOpen: (id: string) => void; grid?: boolean }) {
  return <ul className={grid ? "document-grid" : "document-list"}>{documents.map((doc) => <li key={doc.id}>
    <button type="button" className="document-open" onClick={() => onOpen(doc.id)}>
      <span className="document-icon"><FileText size={18} /></span>
      <span className="document-text"><strong>{doc.original_filename}</strong><small>{formatDate(doc.created_at)} · {formatSize(doc.file_size)} · {doc.status}</small></span>
      <span className="type-tag">{doc.format.toUpperCase()}</span><ArrowUpRight className="document-arrow" size={16} aria-hidden="true" />
    </button>
  </li>)}</ul>;
}

export function RemoteDocumentDrawer({ id, close, refresh }: { id: string; close: () => void; refresh: () => void }) {
  const { client } = useConnectedSession();
  const source = useRemote(useCallback(() => client.getDocument(id), [client, id]));
  const folders = useRemote(useCallback(() => client.listCollections(), [client]));
  const [mode, setMode] = useState<"preview" | "rename" | "move" | "delete">("preview");
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const doc = source.data;

  async function commit() {
    if (!doc) return;
    setBusy(true);
    setError("");
    try {
      if (mode === "rename" && draft.trim()) await client.renameDocument(id, draft.trim());
      if (mode === "move") await client.moveDocument(id, draft || null);
      if (mode === "delete") { await client.deleteDocument(id); refresh(); close(); return; }
      source.refresh();
      refresh();
      setMode("preview");
    } catch (cause) { setError(readableError(cause)); }
    finally { setBusy(false); }
  }

  function edit(next: typeof mode, value = "") {
    setError(""); setDraft(value); setMode(next);
  }

  return <Modal drawer title={doc?.original_filename ?? "Document"} description={doc ? `${doc.format.toUpperCase()} · ${formatSize(doc.file_size)}` : "Private workspace document"} onClose={close}>
    {source.error && <p className="validation" role="alert">{source.error} <Button onClick={source.refresh}>Try again</Button></p>}
    {!doc && !source.error && <p role="status">Loading document…</p>}
    {doc && mode === "preview" && <>
      {doc.latest_result ? <ResultPanel jobId={doc.latest_result.job_id} /> : <>
        <p className="muted">{doc.latest_job ? `Latest conversion: ${doc.latest_job.status}.` : "There are no exports for this document yet."}</p>
        <Button variant="ghost" onClick={source.refresh}>Refresh status</Button>
      </>}
      <div className="actions mt-4"><Button onClick={() => edit("rename", doc.original_filename)}>Rename</Button>
        <Button onClick={() => edit("move", doc.collection_id ?? "")}>Move to collection</Button>
        <Button variant="danger" onClick={() => edit("delete")}>Delete</Button></div>
    </>}
    {doc && mode !== "preview" && <form onSubmit={(event) => { event.preventDefault(); void commit(); }}>
      {mode === "rename" && <label className="field">Document name<input required maxLength={255} value={draft} onChange={(event) => setDraft(event.target.value)} /></label>}
      {mode === "move" && <label className="field">Destination collection<select value={draft} onChange={(event) => setDraft(event.target.value)}>
        <option value="">No collection</option>{(folders.data ?? []).map((folder) => <option key={folder.id} value={folder.id}>{folder.name}</option>)}
      </select></label>}
      {mode === "move" && folders.error && <p className="validation" role="alert">{folders.error}</p>}
      {mode === "delete" && <p>Delete this document and its generated exports from your workspace?</p>}
      {error && <p className="validation" role="alert">{error}</p>}
      <div className="modal-actions"><Button disabled={busy} onClick={() => edit("preview")}>Cancel</Button>
        <Button type="submit" disabled={busy || (mode === "rename" && !draft.trim())} variant={mode === "delete" ? "danger" : "primary"}>{busy ? "Working…" : { rename: "Save name", move: "Move document", delete: "Delete document" }[mode]}</Button>
      </div>
    </form>}
  </Modal>;
}

export function ConnectedDocuments() {
  const { client } = useConnectedSession();
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [format, setFormat] = useState("");
  const [grid, setGrid] = useState(false);
  const [page, setPage] = useState(1);
  const [id, setId] = useState("");
  const rows = useRemote(useCallback(() => client.listDocuments({ q: search || undefined, format: format || undefined, page }), [client, search, format, page]));
  return <>
    <PageHeading title="My documents" description="Search originals, download exports and organize your documents." action={<Button asChild variant="primary"><Link href="/workspace/convert"><Plus size={16} /> New conversion</Link></Button>} />
    <form className="filter-bar" onSubmit={(event) => { event.preventDefault(); setSearch(query.trim()); setPage(1); }}>
      <SearchField label="Search documents" value={query} onChange={setQuery} /><Button type="submit">Search</Button>
      <label className="field inline-field">Format<select value={format} onChange={(event) => { setFormat(event.target.value); setPage(1); }}><option value="">All formats</option>{["pdf", "docx", "pptx", "xlsx", "txt", "html"].map((value) => <option key={value} value={value}>{value.toUpperCase()}</option>)}</select></label>
      <div className="segmented" role="group" aria-label="Document view"><button type="button" aria-pressed={!grid} onClick={() => setGrid(false)}>List</button><button type="button" aria-pressed={grid} onClick={() => setGrid(true)}>Grid</button></div>
    </form>
    {rows.error && <p className="validation" role="alert">{rows.error} <Button onClick={rows.refresh}>Try again</Button></p>}
    {!rows.data && !rows.error && <p role="status">Loading documents…</p>}
    {rows.data && (rows.data.items.length ? <RemoteDocuments documents={rows.data.items} onOpen={setId} grid={grid} /> : <Empty title="No documents found" description="Try a different search or upload a document to get started." />)}
    {rows.data && (page > 1 || rows.data.total > page * rows.data.page_size) && <div className="actions mt-4">
      <Button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button><span>Page {page}</span>
      <Button disabled={rows.data.total <= page * rows.data.page_size} onClick={() => setPage(page + 1)}>Next</Button>
    </div>}
    {id && <RemoteDocumentDrawer key={id} id={id} close={() => setId("")} refresh={rows.refresh} />}
  </>;
}

function CollectionCard({ folder, refreshToken, onDocument, browse, rename, remove }: { folder: Collection; refreshToken: number; onDocument: (id: string) => void; browse: () => void; rename: () => void; remove: () => void }) {
  const { client } = useConnectedSession();
  const [open, setOpen] = useState(false);
  const row = useRemote(useCallback(() => open ? client.listDocuments({ collection_id: folder.id, page_size: 4 }) : Promise.resolve(null), [client, folder.id, open]), refreshToken);
  const art = folder.art_preset === "ember" || folder.art_preset === "dusk" ? folder.art_preset : "aurora";
  return <div className="folder-item">
    <FolderCard label={folder.name} art={art} action="more" meta={`${folder.document_count} ${folder.document_count === 1 ? "item" : "items"}`} itemCount={folder.document_count}
      open={open} onOpenChange={setOpen} files={(row.data?.items ?? []).toReversed().map((doc) => ({ id: doc.id, name: doc.original_filename, meta: doc.format.toUpperCase() }))}
      onFileSelect={(file) => { if (file.id) onDocument(file.id); }}
      menu={[{ label: "View all documents", onSelect: browse }, { label: "Rename collection", onSelect: rename }, { label: "Delete collection", onSelect: remove, danger: true }]} />
    <button type="button" className="folder-browse" onClick={browse}><FolderOpen size={15} /> Browse {folder.name}</button>
    {row.error && <p className="micro" role="alert">{row.error}</p>}
  </div>;
}

function CollectionContents({ folder, onClose, onDocument }: { folder: Collection; onClose: () => void; onDocument: (id: string) => void }) {
  const { client } = useConnectedSession();
  const [page, setPage] = useState(1);
  const content = useRemote(useCallback(() => client.listDocuments({ collection_id: folder.id, page }), [client, folder.id, page]));
  return <Modal title={folder.name} description="Documents in this collection" drawer onClose={onClose}>
    {content.error && <p className="validation" role="alert">{content.error} <Button onClick={content.refresh}>Try again</Button></p>}
    {!content.data && !content.error && <p role="status">Loading collection…</p>}
    {content.data && (content.data.items.length ? <RemoteDocuments documents={content.data.items} onOpen={onDocument} /> : <Empty title="No documents here yet" description="Upload a document to this collection or move a saved document here." />)}
    {content.data && (page > 1 || content.data.total > page * content.data.page_size) && <div className="actions mt-3">
      <Button disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button><span>Page {page}</span><Button disabled={content.data.total <= page * content.data.page_size} onClick={() => setPage(page + 1)}>Next</Button>
    </div>}
  </Modal>;
}

export function ConnectedCollections() {
  const { client } = useConnectedSession();
  const folders = useRemote(useCallback(() => client.listCollections(), [client]));
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [selected, setSelected] = useState<{ mode: "browse" | "rename" | "delete"; folder: Collection } | { mode: "create" }>();
  const [document, setDocument] = useState("");
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [epoch, setEpoch] = useState(0);
  const list = (folders.data ?? []).filter((folder) => folder.name.toLowerCase().includes(query.trim().toLowerCase())
    && (filter === "all" || (folder.document_count > 0) === (filter === "filled")));

  function refresh() { folders.refresh(); setEpoch((value) => value + 1); }
  function edit(mode: "browse" | "rename" | "delete", folder: Collection) { setError(""); setDraft(folder.name); setSelected({ mode, folder }); }
  async function save() {
    if (!selected || selected.mode === "browse") return;
    setBusy(true); setError("");
    try {
      if (selected.mode === "create") await client.createCollection({ name: draft.trim(), art_preset: (["aurora", "ember", "dusk"] as const)[(folders.data?.length ?? 0) % 3] });
      if (selected.mode === "rename") await client.updateCollection(selected.folder.id, { name: draft.trim() });
      if (selected.mode === "delete") await client.deleteCollection(selected.folder.id);
      refresh();
      setSelected(undefined);
    } catch (cause) { setError(readableError(cause)); }
    finally { setBusy(false); }
  }

  return <>
    <PageHeading title="Collections" description="Give related documents a shared home." action={<Button variant="primary" onClick={() => { setError(""); setDraft(""); setSelected({ mode: "create" }); }}><Plus size={16} /> New folder</Button>} />
    <div className="filter-bar"><SearchField label="Search folders" value={query} onChange={setQuery} /><label className="field inline-field">Show<select value={filter} onChange={(event) => setFilter(event.target.value)}>
      <option value="all">All folders</option><option value="filled">With documents</option><option value="empty">Empty folders</option>
    </select></label></div>
    {folders.error && <p className="validation" role="alert">{folders.error} <Button onClick={refresh}>Try again</Button></p>}
    {!folders.data && !folders.error && <p role="status">Loading collections…</p>}
    {folders.data && (list.length ? <div className="folder-grid">{list.map((folder) => <CollectionCard key={folder.id} folder={folder} refreshToken={epoch} onDocument={setDocument} browse={() => edit("browse", folder)} rename={() => edit("rename", folder)} remove={() => edit("delete", folder)} />)}</div> : <Empty title="No matching collections" description="Change your filters or create a folder for related documents." />)}
    {document && <RemoteDocumentDrawer key={document} id={document} refresh={refresh} close={() => setDocument("")} />}
    {!document && selected?.mode === "browse" && <CollectionContents key={selected.folder.id} folder={selected.folder} onClose={() => setSelected(undefined)} onDocument={setDocument} />}
    {selected && selected.mode !== "browse" && <Modal title={selected.mode === "delete" ? `Delete ${selected.folder.name}?` : selected.mode === "rename" ? "Rename collection" : "New folder"}
      description={selected.mode === "delete" ? "The documents in this collection will move back to My Documents." : "Choose a name you can search for."} onClose={() => setSelected(undefined)}>
      <form onSubmit={(event) => { event.preventDefault(); void save(); }}>
        {selected.mode !== "delete" && <label className="field">Folder name<input maxLength={120} required value={draft} onChange={(event) => setDraft(event.target.value)} /></label>}
        {error && <p className="validation" role="alert">{error}</p>}
        <div className="modal-actions"><Button disabled={busy} onClick={() => setSelected(undefined)}>Cancel</Button>
          <Button type="submit" disabled={busy || (selected.mode !== "delete" && !draft.trim())} variant={selected.mode === "delete" ? "danger" : "primary"}>{busy ? "Working…" : selected.mode === "delete" ? "Delete folder" : selected.mode === "rename" ? "Save name" : "Create folder"}</Button>
        </div>
      </form>
    </Modal>}
  </>;
}
