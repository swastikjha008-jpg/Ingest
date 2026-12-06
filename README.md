
<div align="center">

<img src="apps/web/app/icon.svg" width="72" alt="Ingest logo" />

# ingest.

### Documents in. Context out.

**Turn everyday documents into structured, reusable context for AI agents, RAG, search, and developer workflows.**

<br />

![Input formats](https://img.shields.io/badge/INPUT-6%20Formats-FF7A2F?style=for-the-badge)
![Output formats](https://img.shields.io/badge/OUTPUT-4%20Formats-FF7A2F?style=for-the-badge)
![REST API](https://img.shields.io/badge/Developer-REST%20API-293242?style=for-the-badge)

[Explore formats](#-supported-formats) · [Use cases](#-what-can-you-build-with-ingest) · [Screenshots](#-a-look-inside) · [Get started](#-getting-started)

</div>

<br />

<p align="center">
  <img src="docs/screenshots/landing-desktop.png" width="100%" alt="Ingest desktop landing page" />
</p>

---

## ✦ Why Ingest?

Most knowledge is locked inside PDFs, presentations, spreadsheets, and documents. These formats work well for people, but they aren't always convenient for language models, search systems, or applications that need consistent, machine-readable text.

**Ingest is a document-to-context converter.** It extracts content from common file formats, preserves document structure where the parser supports it, and produces clean exports that can be reused in your own applications.

Instead of repeatedly copying text out of files, you can organize your documents, inspect the converted content, configure token-aware chunks, and download the format that fits your project.

> Ingest prepares your data for AI. It does not require an LLM to perform conversion, and it is not itself a chatbot, embedding service, or vector database.

## 📂 Supported formats

### Bring your own documents

| Input | File type | What you can extract | Example use |
| :--- | :--- | :--- | :--- |
| **PDF** | `.pdf` | Extractable document text | Research papers, reports, technical manuals and e-books |
| **Word** | `.docx` | Text, headings, lists and tables where supported | Project specifications, policies, proposals and meeting notes |
| **PowerPoint** | `.pptx` | Readable slide content | Lecture slides, pitch decks and training presentations |
| **Excel** | `.xlsx` | Spreadsheet content, including supported table data | Inventory sheets, survey results and business records |
| **HTML** | `.html` | Text and recoverable document structure | Saved web articles, technical docs and HTML handoff documents |
| **Plain text** | `.txt` | Raw text | Notes, transcripts, logs and existing text datasets |

> [!NOTE]
> The default Lite engine supports text-bearing PDFs. Scanned-only PDFs require the optional Full engine with OCR. Legacy Office formats such as `.doc`, `.xls`, and `.ppt` are not supported inputs.

### Export in the format your project needs

| Output | What you get | Best suited for |
| :--- | :--- | :--- |
| **Markdown** · `.md` | A human-readable document with available headings, lists, tables and code blocks | LLM prompts, coding assistants, documentation, knowledge bases |
| **JSON** · `.json` | A structured document with typed content blocks, metadata, source filename and parser information | REST APIs, custom applications, data extraction and document indexing |
| **JSONL** · `.jsonl` | One token-bounded chunk per line, including chunk ID, content, token count and source metadata | RAG ingestion, embedding pipelines, vector databases and batch processing |
| **Plain text** · `.txt` | Readable, formatting-light text extracted from the document | Full-text search, summarization, NLP preprocessing and simple text analysis |

#### Which export should I choose?

- **Markdown** when you want to give an AI coding assistant a readable project specification or paste structured research into an LLM prompt.
- **JSON** when your application needs to inspect individual blocks, distinguish content types, or store document metadata programmatically.
- **JSONL** when you want independently indexable chunks to embed or retrieve later. It is retrieval-oriented data, not automatically a chat-model fine-tuning dataset.
- **TXT** when you only need the textual content, without the additional structure of Markdown or JSON.

## 💡 What can you build with Ingest?

<table>
<tr>
<td width="50%" valign="top">

### 🔎 RAG & Semantic Search

Prepare research papers, product manuals, and internal documentation for retrieval-augmented generation. Export **JSONL**, generate embeddings with your chosen service, and index the chunks in your vector database.

</td>
<td width="50%" valign="top">

### 🤖 AI Agents & Assistants

Give agents reusable reference material instead of raw files. Convert policies, procedures, or technical specs to **Markdown** for readable context or **JSON** for programmatic access.

</td>
</tr>
<tr>
<td valign="top">

### 📚 Research & Education

Turn lecture slides, academic PDFs and notes into searchable study material. Choose **Markdown** for organized notes or **TXT** for simple text exploration and summarization.

</td>
<td valign="top">

### 🧠 Knowledge Bases

Group related exports in document collections. Use **Markdown** for human-readable knowledge libraries, or **JSONL** to prepare content for an external searchable knowledge base.

</td>
</tr>
<tr>
<td valign="top">

### 💻 Developer Workflows

Convert requirements, API documentation and engineering handoffs into context for coding assistants. Use **Markdown** for instructions or **JSON** for integrating document content into your own tools.

</td>
<td valign="top">

### 📊 Data & Automation

Extract supported spreadsheet and document content for downstream processing. Use **JSON** to work with available structured blocks or **JSONL** for line-by-line processing in scripts and data jobs.

</td>
</tr>
</table>

### Built for control over your context

- **Multi-format conversion** — select one or more export formats for the same source.
- **Token-aware chunking** — choose structural, fixed-token, or hybrid splitting; configure chunk size and overlap for your target workflow.
- **Source metadata** — JSONL records carry document and chunk identifiers, source filename, block references, and available section or page information.
- **Preview & download** — inspect output, see token and chunk counts, copy content, or download complete artifacts.
- **Document collections** — organize related files and exports in a reusable workspace.
- **Job history** — check conversion results, status and warnings.
- **Developer access** — use scoped API keys, a REST API and the typed TypeScript client.
- **Responsive UI** — light and dark themes with a mobile-friendly workspace.

> Default chunk settings: **512 tokens** per chunk, **64-token overlap**, hybrid strategy, and the `cl100k_base` tokenizer. Structural-only splitting does not apply overlap. Chunking is rule-based, not embedding-based.

---

## 🖼️ A look inside

### Conversion workspace

<p align="center">
  <img src="docs/screenshots/conversion-workspace.png" width="100%" alt="Ingest conversion workspace showing an export preview, token and chunk counts, and download options" />
</p>

<p align="center"><sub>Inspect converted content, switch export formats, and copy or download the result.</sub></p>

### Converted document

<p align="center">
  <img src="docs/screenshots/Ingest-converted-document.png" width="100%" alt="Ingest converted document screenshot" />
</p>

### Document collections

<p align="center">
  <img src="docs/screenshots/collections-dark.png" width="100%" alt="Document collections in dark mode with the AI Knowledge Base folder open" />
</p>

<p align="center"><sub>Keep related context together in a dedicated collection.</sub></p>

<details>
<summary><b>📱 Mobile experience</b></summary>

<br />

<p align="center">
  <img src="docs/screenshots/landing-mobile.png" width="320" alt="Ingest mobile landing page in dark mode" />
</p>

</details>

---

## 🛠️ Tech stack

<div align="center">

**Frontend**

![Next.js](https://img.shields.io/badge/Next.js%2016-000000?style=for-the-badge&logo=nextdotjs&logoColor=white)
![React](https://img.shields.io/badge/React%2019-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind%20CSS%204-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)
![Motion](https://img.shields.io/badge/Motion-FFF42B?style=for-the-badge&logo=framer&logoColor=black)

**Backend & data**

![Python](https://img.shields.io/badge/Python%203.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-E92063?style=for-the-badge&logo=pydantic&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-3FCF8E?style=for-the-badge&logo=supabase&logoColor=black)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-D71F00?style=for-the-badge&logo=sqlalchemy&logoColor=white)

**Document processing**

![MarkItDown](https://img.shields.io/badge/MarkItDown-Document%20Parsing-0078D4?style=for-the-badge)
![pypdf](https://img.shields.io/badge/pypdf-PDF%20Extraction-BD3039?style=for-the-badge)
![tiktoken](https://img.shields.io/badge/tiktoken-Tokenization-412991?style=for-the-badge)
![Docling](https://img.shields.io/badge/Docling-Optional%20Full%20Mode-654FF0?style=for-the-badge)
![RapidOCR](https://img.shields.io/badge/RapidOCR-Optional%20OCR-F59E0B?style=for-the-badge)

**Tooling & infrastructure**

![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Turborepo](https://img.shields.io/badge/Turborepo-EF4444?style=for-the-badge&logo=turborepo&logoColor=white)
![pnpm](https://img.shields.io/badge/pnpm-F69220?style=for-the-badge&logo=pnpm&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-2088FF?style=for-the-badge&logo=githubactions&logoColor=white)

</div>

---

## 🚀 Getting started

### Option 1 — Explore the frontend

Requires Node.js **22.13+** and pnpm **11**.

```bash
git clone https://github.com/swastikjha008-jpg/Ingest.git
cd Ingest
pnpm install --frozen-lockfile
pnpm dev
```

Open [http://localhost:3000](http://localhost:3000). Without backend configuration, Ingest provides a sample workspace with browser-local example data; uploading and converting your own files requires a connected backend.

### Option 2 — Run the full application with Docker

Requires Docker Compose and a Supabase project.

```bash
git clone https://github.com/swastikjha008-jpg/Ingest.git
cd Ingest
cp .env.example .env
```

1. Enable email/password authentication in Supabase. Configure the site URL and allow `<site-url>/workspace` as an auth redirect. Configure email delivery if using confirmation or password resets.
2. Create private storage buckets named `original-documents` and `converted-documents`.
3. Fill in the Supabase URL, publishable key, server storage key, and PostgreSQL direct or session-pooler connection string in `.env`. See [environment variables](.env.example). Keep server keys and database credentials private.
4. Start the application:

```bash
docker compose up --build -d --wait
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000), sign in, and upload a document. Alembic migrations run at API startup.

For a direct frontend development connection, supply `INGEST_API_UPSTREAM`, `INGEST_SUPABASE_URL`, and `INGEST_SUPABASE_PUBLISHABLE_KEY` in `apps/web/.env.local`.

<details>
<summary><b>Deployment and storage notes</b></summary>

- Check readiness at [http://127.0.0.1:3000/api/v1/ready](http://127.0.0.1:3000/api/v1/ready) and inspect logs with `docker compose logs api worker`.
- The web port binds to loopback by default. For a public deployment, put an HTTPS reverse proxy in front of it, allow the configured upload size plus multipart overhead, and use TLS for database connections.
- Filesystem storage is available for a single-host deployment: set `STORAGE_BACKEND=local`, configure `PUBLIC_API_URL` with the public web origin, and set a random `LOCAL_SIGNING_SECRET` of at least 32 characters. Back up the database and the named data volume together.
- Validate hosted Supabase authentication, email delivery, storage permissions and production RLS policies before exposing a deployment to users.

</details>

### Processing modes

| Capability | Lite (default) | Full (optional) |
| --- | --- | --- |
| Text-bearing PDFs and supported Office/text files | Supported | Supported inputs |
| Scanned-only PDFs | Not supported | Requires OCR |
| PDF layout analysis and table structure | Limited / not reconstructed | Docling-based analysis |
| Dependencies | MarkItDown + pypdf | Docling + RapidOCR + ONNX Runtime |
| Resource requirements | Lower | Higher memory and model storage |

To experiment with Full mode, set `INSTALL_FULL=1` and `PROCESSING_MODE=full` in `.env` and rebuild. Full-mode scanned-document processing requires separate deployment validation; Lite-mode verification does not certify it.

> [!IMPORTANT]
> Conversion fidelity varies with document type and parser. Lite mode does not reconstruct PDF reading order or tables, and XLSX uses cached formula values rather than executing formulas. The default upload limit is 10 MB and the PDF limit is 50 pages; both are configurable. See the [full limitations](docs/LIMITATIONS.md).

---

## 🔌 Developer API

Integrate document conversion into your own software with Ingest's REST API and the repository's `@ingest/api-client` TypeScript package.

Connected workspaces support scoped API keys. Authenticate with a Supabase access token or API key using the `Authorization: Bearer` header.

| Resource | Purpose |
| --- | --- |
| `GET /api/v1/capabilities` | Discover available engines, formats and processing limits |
| `POST /api/v1/documents/upload` | Upload a source file |
| `POST /api/v1/documents/{id}/convert` | Submit a conversion job with custom options |
| `GET /api/v1/jobs/{id}/result` | Retrieve conversion statistics and artifacts |
| `GET /api/v1/artifacts/{id}/download` | Request a short-lived download URL |

Find complete cURL, Python, and TypeScript examples in the [API guide](docs/API.md).

<details>
<summary><b>Development checks</b></summary>

```bash
pnpm lint
pnpm typecheck
pnpm build
pnpm --filter @ingest/api-client test
```

For the backend tests, use Python 3.12 on Linux and run these commands in `apps/api`:

```bash
uv venv
uv pip install -r pyproject.toml --extra dev
uv run --no-sync pytest
```

The backend test suite starts a temporary PostgreSQL instance.

</details>

## 📖 Documentation & credits

- [API reference and integration examples](docs/API.md)
- [Frontend integration](docs/FRONTEND_INTEGRATION.md)
- [Processing and deployment limitations](docs/LIMITATIONS.md)
- [Third-party component notices](THIRD_PARTY_NOTICES.md)

The interactive hero and GlassFolder components are based on supplied references. The karaUI Bento Grid and Caliper UI File Upload are credited in the third-party notices.

---

<div align="center">

**Built by [Swastik Jha](https://github.com/swastikjha008-jpg)**

If Ingest helps you build something useful, consider leaving a ⭐ on the repository.

*Make your documents useful beyond the page.*

</div>
