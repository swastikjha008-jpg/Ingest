# API guide

The Compose deployment exposes `/api/v1` on the web origin, such as `http://localhost:3000/api/v1`. FastAPI's interactive docs are available at `/api/docs` on the internal API service. Authenticate with a Supabase access token or an `ing_…` API key in the `Authorization: Bearer` header.
Errors always look like `{"error": {"code", "message", "request_id", "retryable"}}`.

## curl (the flow below was executed against a live server with a separate worker process)

```bash
TOKEN=...   # Supabase access token (or an ing_... API key)
API=http://localhost:3000/api/v1

curl -s $API/capabilities | jq .features

DOC=$(curl -s -X POST $API/documents/upload -H "Authorization: Bearer $TOKEN" -F file=@report.pdf | jq -r .id)

JOB=$(curl -s -X POST $API/documents/$DOC/convert -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -H "Idempotency-Key: my-unique-key-1" \
  -d '{"chunk_size":512,"chunk_overlap":64,"chunk_strategy":"hybrid"}' | jq -r .id)

while true; do
  RUN=$(curl -fsS "$API/jobs/$JOB" -H "Authorization: Bearer $TOKEN") || exit 1
  case "$(printf '%s' "$RUN" | jq -r .status)" in
    completed) break ;;
    failed|cancelled) printf '%s\n' "$RUN" >&2; exit 1 ;;
    *) sleep 1 ;;
  esac
done

curl -s $API/jobs/$JOB/result -H "Authorization: Bearer $TOKEN" | jq '{parser,parser_version,token_count,chunk_count,warnings,artifacts}'

ART=$(curl -s $API/jobs/$JOB/result -H "Authorization: Bearer $TOKEN" | jq -r '.artifacts[] | select(.format=="markdown") | .id')
curl -s $API/artifacts/$ART/preview  -H "Authorization: Bearer $TOKEN" | jq -r .content | head
URL=$(curl -s $API/artifacts/$ART/download -H "Authorization: Bearer $TOKEN" | jq -r .url)
curl -s -o report.md "$URL"        # short-lived signed URL, no auth header
```

## Python (httpx)

```python
import time, httpx
api, key = "http://localhost:3000/api/v1", "ing_..."          # create keys via POST /api-keys (signed-in session)
c = httpx.Client(base_url=api, headers={"Authorization": f"Bearer {key}"}, timeout=60)

doc = c.post("/documents/upload", files={"file": open("report.pdf", "rb")}).raise_for_status().json()
job = c.post(f"/documents/{doc['id']}/convert", json={"chunk_size": 512},
             headers={"Idempotency-Key": "report-v1"}).raise_for_status().json()
delay = 0.5
while job["status"] in ("queued", "processing"):
    time.sleep(delay); delay = min(delay * 1.5, 5)
    job = c.get(f"/jobs/{job['id']}").json()
if job["status"] != "completed":
    raise SystemExit(f"{job['error_code']}: {job['error_message']}")
result = c.get(f"/jobs/{job['id']}/result").json()
chunks = next(a for a in result["artifacts"] if a["format"] == "jsonl")
print(c.get(f"/artifacts/{chunks['id']}/preview").json()["content"])
```

## TypeScript (`@ingest/api-client`)

```ts
import { IngestClient } from "@ingest/api-client";
const ingest = new IngestClient({ baseUrl: "http://localhost:3000", apiKey: process.env.INGEST_KEY });
// in the browser: new IngestClient({ baseUrl, getAccessToken: async () => (await supabase.auth.getSession()).data.session?.access_token ?? null })

const doc = await ingest.uploadDocument(new Blob([bytes]), { filename: "report.pdf" });
const job = await ingest.convert(doc.id, { chunk_size: 512 }, { idempotencyKey: "report-v1" });
const done = await ingest.waitForJob(job.id, { onUpdate: (j) => console.log(j.current_stage, j.progress) });
if (done.status === "completed") {
  const result = await ingest.getResult(job.id);
  const md = result.artifacts.find((a) => a.format === "markdown")!;
  console.log((await ingest.previewArtifact(md.id)).content);
}
```

## API keys

`POST /api-keys {"name","scopes":["read","upload","convert"],"expires_in_days"}` (signed-in session only) returns the full key **once**;
only its SHA-256 hash and an 8-character prefix are stored. `DELETE /api-keys/{id}` revokes immediately. Keys cannot create keys.

## Conversion options

`engine` auto|lite|full, `ocr` auto|off|force, `formats` (markdown/json/jsonl/txt), `tokenizer` (default `cl100k_base`),
`chunk_strategy` structural|fixed_token|hybrid, `chunk_size` (32-8192, default 512), `chunk_overlap` (default 64, must be < size).
Unknown fields are rejected.
