"use client";

import Link from "next/link";
import { ArrowUpRight, Download, FileText, Grid2X2, List, Plus } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { OutputActions, TextPreview } from "@/components/workspace/preview";
import { Empty, PageHeading, SearchField } from "@/components/workspace/shared";
import { EXTENSION, OUTPUT_FORMATS, type DocumentRecord } from "@/lib/conversion";
import { downloadText, formatDate } from "@/lib/download";
import { useWorkspace } from "@/store/workspace";

export function DocumentList({ documents, onOpen, grid = false }: { documents: DocumentRecord[]; onOpen: (id: string) => void; grid?: boolean }) {
  return <ul className={grid ? "document-grid" : "document-list"}>
    {documents.map((doc) => <li key={doc.id}>
      <button type="button" className="document-open" onClick={() => onOpen(doc.id)}>
        <span className="document-icon"><FileText size={18} /></span>
        <span className="document-text"><strong>{doc.name}</strong><small>{formatDate(doc.created)} · ~{doc.tokens} tokens</small></span>
        <span className="type-tag">{doc.format}</span><ArrowUpRight className="document-arrow" size={16} />
      </button>
      <button className="icon-button document-download" aria-label={`Download ${doc.name}`} onClick={() => downloadText(doc.name, doc.content)}><Download size={16} /></button>
    </li>)}
  </ul>;
}

export function DocumentDrawer({ documentId, onClose }: { documentId: string; onClose: () => void }) {
  const { data, update } = useWorkspace();
  const doc = data.documents.find(({ id }) => id === documentId);
  const [mode, setMode] = useState<"preview" | "rename" | "move" | "delete">("preview");
  const [name, setName] = useState("");
  const [folder, setFolder] = useState("");
  if (!doc) return <Modal title="Document unavailable" description="This document is no longer in the workspace." onClose={onClose}><div className="modal-actions"><Button onClick={onClose}>Close</Button></div></Modal>;
  const folderName = data.folders.find(({ id }) => id === doc.folderId)?.name;
  const extension = "." + EXTENSION[doc.format];
  const cleanName = name.trim();
  const validName = Boolean(cleanName && !/[<>:"/\\|?*]/.test(cleanName) && cleanName !== "." && cleanName !== "..");
  function commit(patch: Partial<DocumentRecord>) {
    if (update((current) => ({ ...current, documents: current.documents.map((row) => row.id === documentId ? { ...row, ...patch } : row) }))) setMode("preview");
  }
  return <Modal drawer title={doc.name} description={`${doc.format} · ${folderName ?? "No collection"} · From ${doc.source}`} onClose={onClose}>
    {mode === "preview" && <>
      <TextPreview title="Document output" detail={`~${doc.tokens} tokens`} value={doc.content} />
      <div className="drawer-actions">
        <OutputActions name={doc.name} content={doc.content} />
        <div className="actions">
          <Button onClick={() => { setName(doc.name.replace(/\.[^.]+$/, "")); setMode("rename"); }}>Rename</Button>
          <Button onClick={() => { setFolder(doc.folderId ?? ""); setMode("move"); }}>Move to collection</Button>
          <Button variant="danger" onClick={() => setMode("delete")}>Delete</Button>
        </div>
      </div>
    </>}
    {mode === "rename" && <form onSubmit={(event) => {
      event.preventDefault();
      if (validName) commit({ name: cleanName.toLowerCase().endsWith(extension) ? cleanName : cleanName + extension });
    }}>
      <label className="field">Document name<input value={name} onChange={(event) => setName(event.target.value)} maxLength={120} required /></label>
      <p className="micro">The {extension} extension is kept for downloads.</p>
      <div className="modal-actions"><Button onClick={() => setMode("preview")}>Cancel</Button><Button type="submit" disabled={!validName} variant="primary">Save name</Button></div>
    </form>}
    {mode === "move" && <form onSubmit={(event) => {
      event.preventDefault();
      if (!folder || data.folders.some(({ id }) => id === folder)) commit({ folderId: folder || null });
    }}>
      <label className="field">Destination collection<select value={folder} onChange={(event) => setFolder(event.target.value)}><option value="">No collection</option>{data.folders.map(({ id, name: label }) => <option key={id} value={id}>{label}</option>)}</select></label>
      <div className="modal-actions"><Button onClick={() => setMode("preview")}>Cancel</Button><Button type="submit" variant="primary" disabled={Boolean(folder) && !data.folders.some(({ id }) => id === folder)}>Move document</Button></div>
    </form>}
    {mode === "delete" && <div><p>Delete this saved document from the workspace?</p><div className="modal-actions"><Button onClick={() => setMode("preview")}>Cancel</Button><Button variant="danger" onClick={() => {
      if (update((current) => ({ ...current, documents: current.documents.filter(({ id }) => id !== documentId) }))) onClose();
    }}>Delete document</Button></div></div>}
  </Modal>;
}

export function DocumentLibrary() {
  const { data } = useWorkspace();
  const [query, setQuery] = useState("");
  const [format, setFormat] = useState("");
  const [grid, setGrid] = useState(false);
  const [documentId, setDocumentId] = useState<string | null>(null);
  const filtered = data.documents.filter((doc) => (!format || doc.format === format) && doc.name.toLowerCase().includes(query.trim().toLowerCase()));
  return <>
    <PageHeading title="My documents" description="Search, preview, and organize your saved exports." action={<Button asChild variant="primary"><Link href="/workspace/convert"><Plus size={17} /> New conversion</Link></Button>} />
    <div className="filter-bar">
      <SearchField value={query} onChange={setQuery} label="Search documents" />
      <label className="sr-only" htmlFor="format-filter">Filter by format</label><select id="format-filter" value={format} onChange={(event) => setFormat(event.target.value)}><option value="">All formats</option>{OUTPUT_FORMATS.map((item) => <option key={item}>{item}</option>)}</select>
      <div className="segmented" aria-label="Document view" role="group">
        <button type="button" aria-label="List view" aria-pressed={!grid} onClick={() => setGrid(false)}><List size={17} /></button>
        <button type="button" aria-label="Grid view" aria-pressed={grid} onClick={() => setGrid(true)}><Grid2X2 size={16} /></button>
      </div>
    </div>
    {filtered.length ? <DocumentList documents={filtered} onOpen={setDocumentId} grid={grid} /> : <Empty title={data.documents.length ? "No matching documents" : "No saved documents"} description={data.documents.length ? "Try a different search or format." : "Run a demo conversion and save the result to start your library."} />}
    {documentId && <DocumentDrawer key={documentId} documentId={documentId} onClose={() => setDocumentId(null)} />}
  </>;
}
