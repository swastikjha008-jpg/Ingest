"use client";

import Link from "next/link";
import { ArrowRight, CircleCheck, FileCode, FileText, FolderClosed, Plus } from "lucide-react";
import { useState } from "react";
import { WorkspaceFolders } from "@/components/collections/collections";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { DocumentDrawer, DocumentList } from "@/components/workspace/document-library";
import { Empty, PageHeading } from "@/components/workspace/shared";
import { OUTPUT_FORMATS } from "@/lib/conversion";
import { formatDate } from "@/lib/download";
import { useWorkspace } from "@/store/workspace";

export function Overview() {
  const { data } = useWorkspace();
  const [documentId, setDocumentId] = useState<string | null>(null);
  const [collectionId, setCollectionId] = useState("");
  const collection = data.folders.find(({ id }) => id === collectionId);
  const collectionDocuments = data.documents.filter(({ folderId }) => folderId === collectionId);
  return <>
    <PageHeading title={`Welcome, ${data.profile.name}`} description="Convert sample documents, inspect their context, and keep your exports organized." action={<Button asChild variant="primary"><Link href="/workspace/convert"><Plus size={17} /> New conversion</Link></Button>} />
    <div className="workspace-summary"><div>
      <span className="eyebrow">Conversion workspace</span>
      <h2>Documents in.<br />Context out.</h2>
      <p>Take a bundled document from source to structured output.</p>
      <Button asChild variant="primary"><Link href="/workspace/convert">Try a demo <ArrowRight size={16} /></Link></Button>
    </div><div className="summary-art" aria-hidden="true"><FileText /><span /><FileCode /></div></div>
    <section className="workspace-section"><div className="section-head"><div><h2>Saved formats</h2><p className="muted">Exports in your library</p></div><span className="type-tag">{data.documents.length} documents</span></div>
      <dl className="stat-grid">{OUTPUT_FORMATS.map((format) => <div className="panel stat" key={format}><dt>{format}</dt><dd>{data.documents.filter((doc) => doc.format === format).length}</dd></div>)}</dl>
    </section>
    <section className="workspace-section"><div className="section-head"><div><h2>Collections</h2><p className="muted">Browse related documents together.</p></div><Link className="text-link" href="/workspace/collections">All collections <ArrowRight size={15} /></Link></div>
      {data.folders.length ? <WorkspaceFolders folders={data.folders.slice(0, 3)} onOpenDocument={setDocumentId} onBrowse={(folder) => setCollectionId(folder.id)} />
        : <Empty title="No collections" description="Create a folder to organize related exports." action={<Button asChild><Link href="/workspace/collections"><FolderClosed size={16} /> Collections</Link></Button>} />}
    </section>
    <div className="overview-bottom workspace-section">
      <section className="panel"><div className="section-head"><h2>Recent documents</h2><Link className="text-link" href="/workspace/documents">View all <ArrowRight size={15} /></Link></div>
        {data.documents.length ? <DocumentList documents={data.documents.slice(0, 4)} onOpen={setDocumentId} /> : <Empty title="No documents" description="Saved exports will appear here." />}
      </section>
      <section className="panel"><div className="section-head"><h2>Recent activity</h2><Link className="text-link" href="/workspace/history">History <ArrowRight size={15} /></Link></div>
        {data.history.length ? <ul className="activity-list">{data.history.slice(0, 4).map((entry) => <li key={entry.id}><CircleCheck size={17} className={entry.status === "failed" ? "muted" : "accent-ink"} /><div><strong>{entry.name}</strong><small>{entry.status === "complete" ? "Demo converted" : "Demo interrupted"} · {formatDate(entry.created)}</small></div></li>)}</ul> : <Empty title="No conversions" description="Run a demo to create your first activity entry." />}
      </section>
    </div>
    {collection && !documentId && <Modal drawer title={collection.name} description="Documents in this collection" onClose={() => setCollectionId("")}>
      {collectionDocuments.length ? <DocumentList documents={collectionDocuments} onOpen={setDocumentId} /> : <Empty title="This folder is empty" description="Move a saved export here from My Documents." />}
    </Modal>}
    {documentId && <DocumentDrawer key={documentId} documentId={documentId} onClose={() => setDocumentId(null)} />}
  </>;
}
