import type { ReactNode } from "react";
import { FileText, Search } from "lucide-react";

export function PageHeading({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="page-heading"><div><h1>{title}</h1><p>{description}</p></div>{action}</div>;
}

export function SearchField({ value, onChange, label }: { value: string; onChange: (value: string) => void; label: string }) {
  return <label className="search-field"><Search size={17} aria-hidden="true" /><span className="sr-only">{label}</span><input type="search" placeholder={label} value={value} onChange={(event) => onChange(event.target.value)} /></label>;
}

export function Empty({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="empty-state"><FileText size={25} aria-hidden="true" /><h3>{title}</h3><p>{description}</p>{action}</div>;
}
