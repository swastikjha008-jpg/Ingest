import test from "node:test";
import assert from "node:assert/strict";
import { ApiError, IngestClient, type Job } from "../index.js";

const job = (status: Job["status"]): Job => ({
  id: "j1", document_id: "d1", status, current_stage: status, progress: 0, options: {}, attempt_count: 1, max_attempts: 3,
  cancel_requested: false, error_code: null, error_message: null, created_at: "", started_at: null, completed_at: null, retryable: false,
});
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

test("sends bearer token and parses typed JSON", async () => {
  let seen: Request | undefined;
  const c = new IngestClient({ baseUrl: "http://x/", getAccessToken: () => "tok", fetch: async (u, i) => { seen = new Request(u as string, i); return json({ status: "ok" }); } });
  assert.deepEqual(await c.health(), { status: "ok" });
  assert.equal(seen!.headers.get("authorization"), "Bearer tok");
  assert.equal(seen!.url, "http://x/api/v1/health");
});

test("API errors expose code, request id and retryable; 401 triggers onUnauthorized", async () => {
  let out = 0;
  const c = new IngestClient({ baseUrl: "http://x", onUnauthorized: () => out++, fetch: async () => json({ error: { code: "UNAUTHENTICATED", message: "no", request_id: "r1", retryable: false } }, 401) });
  await assert.rejects(c.listDocuments(), (e: ApiError) => e.code === "UNAUTHENTICATED" && e.requestId === "r1" && e.isUnauthenticated && !e.retryable);
  assert.equal(out, 1);
});

test("network failures become a friendly retryable ApiError", async () => {
  const c = new IngestClient({ baseUrl: "http://x", fetch: async () => { throw new TypeError("fetch failed"); } });
  await assert.rejects(c.health(), (e: ApiError) => e.code === "NETWORK_ERROR" && e.retryable && /backend is running/.test(e.message));
});

test("waitForJob backs off and stops at the first terminal state", async () => {
  const seq: Job["status"][] = ["queued", "processing", "processing", "completed"];
  let n = 0;
  const c = new IngestClient({ baseUrl: "http://x", fetch: async () => json(job(seq[n++])) });
  const seen: string[] = [];
  const done = await c.waitForJob("j1", { initialDelayMs: 1, maxDelayMs: 2, onUpdate: (j) => seen.push(j.status) });
  assert.equal(done.status, "completed");
  assert.equal(n, 4, "must not poll after a terminal state");
  assert.deepEqual(seen, seq);
});

test("waitForJob can be aborted", async () => {
  const ac = new AbortController();
  const c = new IngestClient({ baseUrl: "http://x", fetch: async () => json(job("processing")) });
  setTimeout(() => ac.abort(), 20);
  await assert.rejects(c.waitForJob("j1", { signal: ac.signal, initialDelayMs: 50 }), (e: Error) => e.name === "AbortError");
});

test("convert sends Idempotency-Key; upload sends multipart", async () => {
  const reqs: Request[] = [];
  const c = new IngestClient({ baseUrl: "http://x", apiKey: "ing_a_b", fetch: async (u, i) => { reqs.push(new Request(u as string, i)); return json(job("queued"), 202); } });
  await c.convert("d1", { chunk_size: 256 }, { idempotencyKey: "k1" });
  assert.equal(reqs[0].headers.get("idempotency-key"), "k1");
  assert.deepEqual(await reqs[0].json(), { chunk_size: 256 });
  await c.uploadDocument(new Blob(["hi"]), { filename: "a.txt", collectionId: "c1" });
  assert.match(reqs[1].headers.get("content-type")!, /^multipart\/form-data/);
});
