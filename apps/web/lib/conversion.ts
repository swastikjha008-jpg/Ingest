export const INPUT_FORMATS = ["PDF", "DOCX", "PPTX", "XLSX", "TXT", "HTML"] as const;
export const OUTPUT_FORMATS = ["Markdown", "JSON", "JSONL", "TXT"] as const;
export type OutputFormat = typeof OUTPUT_FORMATS[number];

export const EXTENSION: Record<OutputFormat, string> = { Markdown: "md", JSON: "json", JSONL: "jsonl", TXT: "txt" };
export type Preferences = {
  format: OutputFormat;
  ocr: boolean;
  tables: boolean;
  headings: boolean;
  chunkSize: number;
  overlap: number;
};

export const DEFAULT_PREFERENCES: Preferences = { format: "Markdown", ocr: false, tables: true, headings: true, chunkSize: 512, overlap: 64 };

type SampleDocument = {
  id: string;
  filename: string;
  title: string;
  sections: { heading: string; text: string }[];
  table?: string[][];
};

export const SAMPLES = [
  {
    id: "field-guide",
    filename: "retrieval-field-guide.txt",
    title: "A field guide to retrieval",
    sections: [
      { heading: "Start with the question", text: "Retrieval starts with a question your users actually ask. Gather a small set of representative questions before indexing your full document library. Write down which source should support each answer." },
      { heading: "Chunk by meaning", text: "Keep a heading with the paragraphs it describes. Give each chunk a source reference and a stable identifier so an agent can retrieve it and cite the original document." },
      { heading: "Evaluate the results", text: "Compare the retrieved passages with the expected sources. Inspect missed results and adjust chunk length, overlap, or metadata before changing the model." },
    ],
    table: [["Field", "Purpose"], ["source", "Find the original document"], ["chunk", "Identify a passage within the source"]],
  },
  {
    id: "handoff",
    filename: "project-handoff.html",
    title: "Project handoff notes",
    sections: [
      { heading: "Release readiness", text: "Check that the workspace opens on mobile and desktop. Verify that export filenames match the chosen format and that saved documents can be opened offline." },
      { heading: "Ownership", text: "The frontend team owns the conversion workspace. The platform team will define the processing API and response schema in a future release." },
    ],
  },
] satisfies SampleDocument[];

export type SampleId = string;
export type DocumentRecord = { id: string; name: string; content: string; format: OutputFormat; folderId: string | null; created: string; source: string; tokens: number };
export type ConversionResult = Omit<DocumentRecord, "id" | "folderId" | "created">;
export type Folder = { id: string; name: string; artwork: "aurora" | "ember" | "dusk"; seed: number };
export type HistoryRecord = { id: string; name: string; sampleId: SampleId; preferences: Preferences; created: string; status: "complete" | "failed"; result?: ConversionResult; error?: string };

export function sampleSource(sample: SampleDocument) {
  if (sample.filename.endsWith(".html")) {
    return ["<article>", `  <h1>${sample.title}</h1>`, ...sample.sections.flatMap(({ heading, text }) => [`  <h2>${heading}</h2>`, `  <p>${text}</p>`]), "</article>"].join("\n");
  }
  return [sample.title.toUpperCase(), ...sample.sections.map(({ heading, text }) => `${heading.toUpperCase()}\n${text}`), ...sample.table?.map((row) => row.join(" | ")) ?? []].join("\n\n");
}

export function estimateTokens(content: string) {
  return content ? Math.ceil(content.trim().length / 4) : 0;
}

export function validChunks(preferences: Preferences) {
  return Number.isInteger(preferences.chunkSize) && preferences.chunkSize >= 16 && preferences.chunkSize <= 4096
    && Number.isInteger(preferences.overlap) && preferences.overlap >= 0 && preferences.overlap < preferences.chunkSize;
}

export function buildSampleOutput(sampleId: SampleId, preferences: Preferences): ConversionResult {
  const sample = SAMPLES.find(({ id }) => id === sampleId);
  if (!sample || !validChunks(preferences)) throw new Error("Choose a bundled sample and set overlap below the chunk size.");
  const markdown = preferences.format === "Markdown";
  const sections = sample.sections.map(({ heading, text }) =>
    preferences.headings ? `${markdown ? "## " : ""}${heading}\n\n${text}` : text,
  );
  const table = preferences.tables ? sample.table : undefined;
  if (table) {
    const rows = table.map((row) => markdown ? `| ${row.join(" | ")} |` : row.join("\t"));
    if (markdown) rows.splice(1, 0, `| ${table[0].map(() => "---").join(" | ")} |`);
    sections.push(rows.join("\n"));
  }
  const body = [`${markdown && preferences.headings ? "# " : ""}${sample.title}`, ...sections].join("\n\n");
  const tokens = estimateTokens(body);
  let content = body;
  if (preferences.format === "JSON" || preferences.format === "JSONL") {
    const words = Array.from(body.matchAll(/\S+\s*/g), (match) => match[0]);
    const chunks: { id: number; source: string; text: string; estimatedTokens: number }[] = [];
    let start = 0;
    while (start < words.length) {
      let end = start;
      let length = 0;
      while (end < words.length && (end === start || length + words[end].length <= preferences.chunkSize * 4)) {
        length += words[end].length;
        end++;
      }
      const text = words.slice(start, end).join("").trim();
      chunks.push({ id: chunks.length + 1, source: sample.filename, text, estimatedTokens: estimateTokens(text) });
      if (end >= words.length) break;
      let next = end;
      let repeated = 0;
      while (next > start + 1 && repeated + words[next - 1].length <= preferences.overlap * 4) {
        repeated += words[--next].length;
      }
      start = next;
    }
    content = preferences.format === "JSON"
      ? JSON.stringify({ title: sample.title, source: sample.filename, ...(table ? { table } : {}), chunks }, null, 2)
      : chunks.map((chunk) => JSON.stringify(chunk)).join("\n");
  }
  return { name: sample.filename.replace(/\.[^.]+$/, `.${EXTENSION[preferences.format]}`), source: sample.filename, format: preferences.format, content, tokens };
}

export interface DemoConversionService {
  convert(sampleId: SampleId, preferences: Preferences, onProgress: (progress: number) => void, signal: AbortSignal): Promise<ConversionResult>;
}

export const demoConversion: DemoConversionService = {
  async convert(sampleId, preferences, onProgress, signal) {
    const result = buildSampleOutput(sampleId, preferences);
    for (const progress of [20, 52, 78, 100]) {
      await new Promise<void>((resolve, reject) => {
        if (signal.aborted) { reject(signal.reason); return; }
        const abort = () => { clearTimeout(timer); reject(signal.reason); };
        const timer = setTimeout(() => { signal.removeEventListener("abort", abort); resolve(); }, 210);
        signal.addEventListener("abort", abort, { once: true });
      });
      onProgress(progress);
    }
    return result;
  },
};
