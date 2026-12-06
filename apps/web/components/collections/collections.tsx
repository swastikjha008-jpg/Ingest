"use client";

import { FolderOpen, Plus } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { FolderCard } from "@/components/collections/folder-card";
import { DocumentDrawer, DocumentList } from "@/components/workspace/document-library";
import { Empty, PageHeading, SearchField } from "@/components/workspace/shared";
import type { Folder } from "@/lib/conversion";
import { useWorkspace } from "@/store/workspace";

export function WorkspaceFolders({ folders, onOpenDocument, onBrowse, onEdit, onDelete }: {
  folders: Folder[];
  onOpenDocument: (id: string) => void;
  onBrowse: (folder: Folder) => void;
  onEdit?: (folder: Folder) => void;
  onDelete?: (folder: Folder) => void;
}) {
  const { data } = useWorkspace();
  return <div className="folder-grid">{folders.map((folder, index) => {
    const docs = data.documents.filter(({ folderId }) => folderId === folder.id);
    return <div className="folder-item" key={folder.id}>
      <FolderCard label={folder.name} art={folder.artwork} seed={folder.seed} action="more" appearDelay={Math.min(index, 4) * 75}
        files={docs.toReversed().map(({ id, name, format }) => ({ id, name, meta: format }))}
        onFileSelect={(file) => { if (file.id) onOpenDocument(file.id); }}
        menu={[
          { label: "View all documents", onSelect: () => onBrowse(folder) },
          ...(onEdit ? [{ label: "Rename collection", onSelect: () => onEdit(folder) }] : []),
          ...(onDelete ? [{ label: "Delete collection", onSelect: () => onDelete(folder), danger: true }] : []),
        ]} />
      <button type="button" className="folder-browse" onClick={() => onBrowse(folder)}><FolderOpen size={15} /> Browse {folder.name}</button>
    </div>;
  })}</div>;
}

type FolderAction = { kind: "create" } | { kind: "rename" | "delete" | "browse"; id: string };

export function Collections() {
  const { data, update } = useWorkspace();
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [dialog, setDialog] = useState<FolderAction | null>(null);
  const [name, setName] = useState("");
  const [documentId, setDocumentId] = useState<string | null>(null);
  const activeFolder = dialog && "id" in dialog ? data.folders.find(({ id }) => id === dialog.id) : undefined;
  const hasDocuments = (id: string) => data.documents.some(({ folderId }) => folderId === id);
  const matches = data.folders.filter((folder) => folder.name.toLowerCase().includes(query.trim().toLowerCase())
    && (filter === "all" || hasDocuments(folder.id) === (filter === "filled")));
  const duplicate = data.folders.some((folder) => folder.id !== activeFolder?.id && folder.name.toLowerCase() === name.trim().toLowerCase());
  const close = () => setDialog(null);

  function saveName() {
    const value = name.trim();
    if (!value || duplicate) return;
    const id = activeFolder?.id ?? crypto.randomUUID();
    if (update((current) => ({
      ...current,
      folders: activeFolder
        ? current.folders.map((folder) => folder.id === id ? { ...folder, name: value } : folder)
        : [...current.folders, { id, name: value, artwork: (["aurora", "ember", "dusk"] as const)[current.folders.length % 3], seed: current.folders.length + 23 }],
    }))) close();
  }

  function deleteFolder(id: string) {
    if (update((current) => ({
      ...current,
      folders: current.folders.filter((folder) => folder.id !== id),
      documents: current.documents.map((doc) => doc.folderId === id ? { ...doc, folderId: null } : doc),
    }))) close();
  }

  return <>
    <PageHeading title="Collections" description="Give related documents a shared home. Open a folder to pick up a file." action={<Button variant="primary" onClick={() => { setName(""); setDialog({ kind: "create" }); }}><Plus size={17} /> New folder</Button>} />
    <div className="filter-bar"><SearchField value={query} onChange={setQuery} label="Search folders" /><label className="sr-only" htmlFor="folder-filter">Filter folders</label><select id="folder-filter" value={filter} onChange={(event) => setFilter(event.target.value)}><option value="all">All folders</option><option value="filled">With documents</option><option value="empty">Empty folders</option></select></div>
    {matches.length ? <WorkspaceFolders folders={matches} onOpenDocument={setDocumentId} onBrowse={(folder) => setDialog({ kind: "browse", id: folder.id })}
      onEdit={(folder) => { setName(folder.name); setDialog({ kind: "rename", id: folder.id }); }}
      onDelete={(folder) => setDialog({ kind: "delete", id: folder.id })} />
      : <Empty title={data.folders.length ? "No matching folders" : "No collections yet"} description={data.folders.length ? "Try a different search or filter." : "Create a folder for your first group of documents."} />}
    {(dialog?.kind === "create" || (dialog?.kind === "rename" && activeFolder)) && <Modal title={dialog.kind === "create" ? "New folder" : "Rename collection"} description="Give this collection a name you can search for." onClose={close}>
      <form onSubmit={(event) => { event.preventDefault(); saveName(); }}>
        <label className="field">Folder name<input value={name} onChange={(event) => setName(event.target.value)} maxLength={64} required /></label>
        {duplicate && <p className="validation" role="alert">A folder with this name already exists.</p>}
        <div className="modal-actions"><Button onClick={close}>Cancel</Button><Button type="submit" disabled={!name.trim() || duplicate} variant="primary">{dialog.kind === "create" ? "Create folder" : "Save name"}</Button></div>
      </form>
    </Modal>}
    {dialog?.kind === "delete" && activeFolder && <Modal title={`Delete ${activeFolder.name}?`} description="Its documents will stay in My Documents and will no longer belong to this collection." onClose={close}>
      <div className="modal-actions"><Button onClick={close}>Cancel</Button><Button variant="danger" onClick={() => deleteFolder(activeFolder.id)}>Delete folder</Button></div>
    </Modal>}
    {dialog?.kind === "browse" && activeFolder && !documentId && <Modal drawer title={activeFolder.name} description="Documents in this collection" onClose={close}>
      {hasDocuments(activeFolder.id) ? <DocumentList documents={data.documents.filter(({ folderId }) => folderId === activeFolder.id)} onOpen={setDocumentId} /> : <Empty title="This folder is empty" description="Move a saved document here or choose this collection after converting a sample." />}
    </Modal>}
    {documentId && <DocumentDrawer key={documentId} documentId={documentId} onClose={() => setDocumentId(null)} />}
  </>;
}
