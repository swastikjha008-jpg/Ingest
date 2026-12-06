import Link from "next/link";
import { ArrowDown, ArrowRight, ArrowUpRight, Bot, Braces, CodeXml, Database, FileCode, FileScan, FileSpreadsheet, FileText, FolderClosed, Layers3, Plus, Presentation, Search } from "lucide-react";
import CoreHero from "@/components/ui/syntra-hero";
import { BentoCard, BentoGrid } from "@/components/ui/bento-grid";
import { BrandMark } from "@/components/ui/brand";
import { Button } from "@/components/ui/button";
import { InteractiveDemo } from "@/components/landing/interactive-demo";
import { CollectionShowcase } from "@/components/landing/collection-showcase";
import { ApiExample } from "@/components/workspace/api-example";

const formats = [
  ["PDF", FileText], ["DOCX", FileText], ["PPTX", Presentation], ["XLSX", FileSpreadsheet], ["TXT", FileText], ["HTML", FileCode],
] as const;
const stages = [
  { title: "Bring in a document", description: "Start from a document, slide deck, or spreadsheet. The demo starts with a bundled text or HTML sample.", icon: FileText },
  { title: "Read the structure", description: "The planned pipeline identifies headings, text, and tables. The demo lets you keep or omit sample headings and tables.", icon: FileScan },
  { title: "Shape the context", description: "Choose a chunk size and overlap for JSON and JSONL. Inspect the text and estimated tokens in the resulting chunks.", icon: Layers3 },
  { title: "Export and reuse", description: "Copy or download the output, or save it to a collection for your next workflow.", icon: Braces },
];
const useCases = [
  ["RAG Pipelines", "Prepare structured passages for retrieval-augmented generation.", Database],
  ["AI Agents", "Give agents consistent context with references back to the source.", Bot],
  ["Research", "Turn research material into searchable, reusable notes.", Search],
  ["Knowledge Bases", "Group related exports into collections you can return to.", FolderClosed],
  ["Developer Workflows", "Prepare documentation and technical specifications for coding assistants.", CodeXml],
] as const;
const faq = [
  ["Can I convert my own documents?", "Sign in to a connected Ingest workspace to upload and convert your files. The sample workspace is available when a deployment is running without a backend connection."],
  ["Which formats are supported?", "Connected workspaces accept PDF, DOCX, PPTX, XLSX, TXT, and HTML and export Markdown, JSON, JSONL, or plain text. Scanned PDFs require Full processing with OCR."],
  ["How does chunking work?", "JSON and JSONL expose chunks with source references and approximate token counts. Chunk size and overlap refer to estimated tokens. Markdown and plain text export the full sample in one piece."],
  ["Where are my collections stored?", "Connected workspaces keep collections and exports in your private account. The sample workspace keeps its examples in this browser."],
  ["Can I call the API?", "Yes. Sign in to a connected workspace and open Developer API to create a scoped key and copy a request example."],
];

export default function Home() {
  return <>
    <a className="skip-link" href="#n3-title">Skip to content</a>
    <main>
      <CoreHero />
      <div className="format-strip"><div className="landing-wrap format-inner">
        <span className="eyebrow">Document formats</span>
        <ul aria-label="Supported input formats in the workspace preview">{formats.map(([name, Icon]) => <li key={name}><Icon size={18} />{name}</li>)}</ul>
      </div></div>

      <section id="product" className="landing-wrap landing-section">
        <div className="landing-heading"><span className="eyebrow">Conversion preview</span><h2>See the structure<br />inside a document.</h2><p>Switch formats to see how the same bundled sample reads as Markdown, JSON, JSONL, or plain text.</p></div>
        <InteractiveDemo />
      </section>

      <section id="how-it-works" className="landing-band">
        <div className="landing-wrap landing-section">
          <div className="landing-heading"><span className="eyebrow">How Ingest works</span><h2>From source<br />to structured context.</h2></div>
          <ol className="workflow-grid">{stages.map(({ title, description, icon: Icon }, index) => <li key={title}>
            <div><Icon size={22} strokeWidth={1.6} /><span className="eyebrow">0{index + 1}</span></div>
            <h3>{title}</h3><p>{description}</p>
          </li>)}</ol>
        </div>
      </section>

      <section className="landing-wrap landing-section">
        <div className="landing-heading"><span className="eyebrow">Built for AI workflows</span><h2>Control what goes in.</h2></div>
        <BentoGrid animateOnView={false} className="ingest-bento">
          <BentoCard colSpan={2} title="Context in useful pieces" description="Set the size and overlap of JSON and JSONL chunks. Every chunk carries its source and estimated token count." icon={<Layers3 size={17} />} visual={<div className="feature-diagram" aria-hidden="true"><span>Source text</span><ArrowRight size={16} /><span>Chunk 01</span><span>Chunk 02</span><span>Chunk 03</span></div>} />
          <BentoCard title="Keep the structure" description="Preserve headings and tables where the sample includes them." icon={<FileScan size={17} />} />
          <BentoCard title="Choose your export" description="Use Markdown or TXT for reading, and JSON or JSONL for downstream tools." icon={<Braces size={17} />} />
          <BentoCard colSpan={2} title="Inspect each result" description="Compare the source and output side by side before copying, downloading, or saving the export." icon={<FileCode size={17} />} href="/workspace/convert" cta="Open the converter" />
        </BentoGrid>
      </section>

      <section className="landing-band collection-band">
        <div className="landing-wrap landing-section">
          <div className="landing-heading with-action"><div><span className="eyebrow">Document collections</span><h2>Keep related<br />context together.</h2><p>Open a folder and select a file to preview an example export.</p></div>
          <Button asChild><Link href="/workspace/collections">Open collections <ArrowUpRight size={17} /></Link></Button></div>
          <CollectionShowcase />
        </div>
      </section>

      <section id="use-cases" className="landing-wrap landing-section use-cases">
        <div className="landing-heading"><span className="eyebrow">Use cases</span><h2>Put document context<br />to work.</h2></div>
        <ul>{useCases.map(([title, description, Icon]) => <li key={title}><Icon size={22} strokeWidth={1.6} /><h3>{title}</h3><p>{description}</p></li>)}</ul>
      </section>

      <section id="developers" className="developer-band">
        <div className="landing-wrap landing-section developer-grid">
          <div className="landing-heading"><span className="eyebrow">Developer API preview</span><h2>Bring Ingest into<br />your stack.</h2><p>Explore the proposed conversion request in cURL, JavaScript, or Python.</p><Button asChild><Link href="/workspace/developers">Explore the API preview <ArrowUpRight size={17} /></Link></Button></div>
          <ApiExample compact />
        </div>
      </section>

      <section id="faq" className="landing-wrap landing-section faq">
        <div className="landing-heading"><span className="eyebrow">FAQ</span><h2>Common<br />questions.</h2></div>
        <div>{faq.map(([question, answer]) => <details key={question}><summary>{question}<Plus size={19} /></summary><p>{answer}</p></details>)}</div>
      </section>

      <section className="landing-wrap final-wrap">
        <div className="final-cta"><div><p className="eyebrow"><ArrowDown size={15} /> Try the workspace</p><h2>Documents in.<br />Context out.</h2></div>
          <Button asChild variant="primary"><Link href="/workspace/convert">Start Converting <ArrowRight size={18} /></Link></Button>
        </div>
      </section>
    </main>
    <footer className="landing-wrap site-footer">
      <Link href="/" className="wordmark"><BrandMark className="size-8" /><span>ingest.</span></Link>
      <nav aria-label="Footer"><a href="#product">Product</a><a href="#faq">FAQ</a><Link href="/workspace/developers">Developer API</Link><Link href="/workspace">Workspace</Link></nav>
    </footer>
  </>;
}
