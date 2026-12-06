"use client";

import { useState } from "react";
import { FolderCard } from "@/components/collections/folder-card";
import { Modal } from "@/components/ui/dialog";
import { OutputActions, TextPreview } from "@/components/workspace/preview";
import { INITIAL_DATA } from "@/lib/seed";
import type { DocumentRecord } from "@/lib/conversion";

export function CollectionShowcase() {
  const [preview, setPreview] = useState<DocumentRecord | null>(null);
  return <>
    <div className="folder-grid showcase-folders">{INITIAL_DATA.folders.map((folder, index) => {
      const documents = INITIAL_DATA.documents.filter(({ folderId }) => folderId === folder.id);
      return <FolderCard key={folder.id} label={folder.name} art={folder.artwork} seed={folder.seed} appearDelay={index * 110} action="more"
        files={documents.map(({ id, name, format }) => ({ id, name, meta: format }))}
        onFileSelect={(file) => setPreview(documents.find(({ id }) => id === file.id) ?? null)} />;
    })}</div>
    {preview && <Modal drawer title={preview.name} description="Bundled example export" onClose={() => setPreview(null)}>
      <TextPreview title="Document output" value={preview.content} />
      <div className="drawer-actions"><OutputActions name={preview.name} content={preview.content} /></div>
    </Modal>}
  </>;
}
