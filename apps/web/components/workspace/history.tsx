"use client";

import Link from "next/link";
import { Download, RotateCcw } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { Empty, PageHeading } from "@/components/workspace/shared";
import { OutputActions, TextPreview } from "@/components/workspace/preview";
import { OUTPUT_FORMATS } from "@/lib/conversion";
import { downloadText, formatDate } from "@/lib/download";
import { useWorkspace } from "@/store/workspace";

export function ConversionHistory() {
  const { data } = useWorkspace();
  const [format, setFormat] = useState("");
  const [date, setDate] = useState("");
  const [activeId, setActiveId] = useState("");
  const items = data.history.filter((entry) => (!format || entry.preferences.format === format) && (!date || entry.created.slice(0, 10) === date));
  const selected = data.history.find(({ id }) => id === activeId);

  return <>
    <PageHeading title="Conversion history" description="Review sample runs, retry with the original options, or download completed output." />
    <div className="filter-bar">
      <label className="field inline-field">Date (UTC)<input type="date" value={date} onChange={(event) => setDate(event.target.value)} /></label>
      <label className="field inline-field">Format<select value={format} onChange={(event) => setFormat(event.target.value)}><option value="">All formats</option>{OUTPUT_FORMATS.map((item) => <option key={item}>{item}</option>)}</select></label>
      {(date || format) && <Button variant="ghost" onClick={() => { setDate(""); setFormat(""); }}>Clear filters</Button>}
    </div>
    {items.length ? <div className="table-scroll"><table className="history-table">
      <thead><tr><th scope="col">Source</th><th scope="col">Format</th><th scope="col">Date</th><th scope="col">Status</th><th scope="col">Actions</th></tr></thead>
      <tbody>{items.map((entry) => <tr key={entry.id}>
        <td><button className="text-link" onClick={() => setActiveId(entry.id)}>{entry.name}</button></td>
        <td>{entry.preferences.format}</td><td>{formatDate(entry.created)}</td>
        <td><span className={`history-status ${entry.status}`}>{entry.status === "complete" ? "Completed" : "Interrupted"}</span></td>
        <td><div className="actions">
          <Button asChild><Link href={`/workspace/convert?retry=${encodeURIComponent(entry.id)}`} aria-label={`Retry ${entry.name}`}><RotateCcw size={14} /> Retry</Link></Button>
          {entry.result && <button className="icon-button" aria-label={`Download ${entry.result.name}`} onClick={() => { if (entry.result) downloadText(entry.result.name, entry.result.content); }}><Download size={16} /></button>}
        </div></td>
      </tr>)}</tbody>
    </table></div> : <Empty title="No matching conversions" description="Clear the filters or run a demo conversion." action={<Button asChild><Link href="/workspace/convert">Open converter</Link></Button>} />}
    {selected && <Modal drawer title={selected.name} description={`Demo run · ${formatDate(selected.created)} · ${selected.preferences.format}`} onClose={() => setActiveId("")}>
      {selected.result ? <><TextPreview title="Conversion result" value={selected.result.content} /><div className="drawer-actions"><OutputActions name={selected.result.name} content={selected.result.content} /></div></> : <p className="validation">{selected.error}</p>}
      <div className="modal-actions"><Button asChild><Link href={`/workspace/convert?retry=${encodeURIComponent(selected.id)}`}>Retry demo conversion</Link></Button></div>
    </Modal>}
  </>;
}
