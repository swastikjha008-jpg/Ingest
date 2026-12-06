import { buildSampleOutput, DEFAULT_PREFERENCES, type DocumentRecord, type Folder, type HistoryRecord, type OutputFormat } from "./conversion";

export type WorkspaceData = {
  version: 1;
  documents: DocumentRecord[];
  folders: Folder[];
  history: HistoryRecord[];
  preferences: typeof DEFAULT_PREFERENCES;
  profile: { name: string; email: string };
};

const folders: Folder[] = [
  { id: "research", name: "Research Papers", artwork: "aurora", seed: 3 },
  { id: "knowledge", name: "AI Knowledge Base", artwork: "ember", seed: 11 },
  { id: "projects", name: "Project Documents", artwork: "dusk", seed: 16 },
];

const samples: [string, OutputFormat, string, string][] = [
  ["transformers.md", "Markdown", "research", "field-guide"],
  ["neural-networks.json", "JSON", "research", "field-guide"],
  ["research-chunks.jsonl", "JSONL", "research", "field-guide"],
  ["documentation.md", "Markdown", "knowledge", "handoff"],
  ["context.jsonl", "JSONL", "knowledge", "field-guide"],
  ["architecture.md", "Markdown", "projects", "handoff"],
  ["specification.json", "JSON", "projects", "handoff"],
];
const created = "2026-11-24T09:00:00.000Z";

export const INITIAL_DATA: WorkspaceData = {
  version: 1,
  folders,
  documents: samples.map(([name, format, folderId, sample], index) => {
    const output = buildSampleOutput(sample, { ...DEFAULT_PREFERENCES, format });
    return { ...output, name, id: `sample-${index}`, folderId, created };
  }),
  history: [
    { id: "demo-history-1", name: "retrieval-field-guide.txt", sampleId: "field-guide", preferences: DEFAULT_PREFERENCES, created, status: "complete", result: buildSampleOutput("field-guide", DEFAULT_PREFERENCES) },
    { id: "demo-history-2", name: "project-handoff.html", sampleId: "handoff", preferences: { ...DEFAULT_PREFERENCES, format: "JSON" }, created: "2026-11-23T09:00:00.000Z", status: "failed", error: "Sample interrupted before export. Retry to generate the output." },
  ],
  preferences: DEFAULT_PREFERENCES,
  profile: { name: "Developer", email: "" },
};
