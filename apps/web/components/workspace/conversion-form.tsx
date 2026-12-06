"use client";

import { OUTPUT_FORMATS, type OutputFormat, type Preferences } from "@/lib/conversion";

export function ConversionForm({ preferences, onChange, disabled = false }: { preferences: Preferences; onChange: (settings: Preferences) => void; disabled?: boolean }) {
  return <fieldset className="conversion-options" disabled={disabled}>
    <label className="field">Output format<select value={preferences.format} onChange={(event) => onChange({ ...preferences, format: event.target.value as OutputFormat })}>{OUTPUT_FORMATS.map((format) => <option key={format}>{format}</option>)}</select></label>
    <div className="toggle-list">
      {([
        ["ocr", "OCR", "Preview preference. Bundled samples already contain text."],
        ["tables", "Preserve tables", "Include tabular values when a sample has them."],
        ["headings", "Preserve headings", "Keep the document’s section labels."],
      ] as const).map(([key, label, description]) => <label className="toggle-row" key={key}>
        <span><strong>{label}</strong><small>{description}</small></span>
        <input type="checkbox" role="switch" checked={preferences[key]} onChange={(event) => onChange({ ...preferences, [key]: event.target.checked })} />
      </label>)}
    </div>
    <div className="form-row">
      <label className="field">Chunk size<input type="number" min={16} max={4096} value={Number.isNaN(preferences.chunkSize) ? "" : preferences.chunkSize} onChange={(event) => onChange({ ...preferences, chunkSize: event.target.valueAsNumber })} /></label>
      <label className="field">Chunk overlap<input type="number" min={0} max={preferences.chunkSize - 1 || undefined} value={Number.isNaN(preferences.overlap) ? "" : preferences.overlap} onChange={(event) => onChange({ ...preferences, overlap: event.target.valueAsNumber })} /></label>
    </div>
    <p className="micro">Chunk settings apply to JSON and JSONL. Token counts are estimates.</p>
  </fieldset>;
}
