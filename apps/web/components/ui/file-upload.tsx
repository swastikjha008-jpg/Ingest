"use client";

// Adapted from Caliper UI File Upload (21st.dev). See THIRD_PARTY_NOTICES.md.
import { UploadCloud } from "lucide-react";
import { useRef, useState } from "react";
import { cn } from "@/lib/utils";

export function FileUpload({ onFiles, accept, hint }: { onFiles: (files: File[]) => void; accept: string; hint: string }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  return <div className={cn("file-drop", over && "file-drop-active")}
    onDragOver={(event) => { event.preventDefault(); event.dataTransfer.dropEffect = "copy"; setOver(true); }}
    onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false); }}
    onDrop={(event) => { event.preventDefault(); setOver(false); onFiles(Array.from(event.dataTransfer.files)); }}>
    <span className="drop-icon"><UploadCloud size={22} aria-hidden="true" /></span>
    <p>{over ? "Release to check your files" : "Drag and drop documents here"}</p>
    <span className="micro">{hint}</span>
    <input ref={input} type="file" accept={accept} multiple hidden onChange={(event) => {
      onFiles(Array.from(event.currentTarget.files ?? []));
      event.currentTarget.value = "";
    }} />
    <button className="button button-secondary" type="button" onClick={() => input.current?.click()}>Choose files</button>
  </div>;
}
