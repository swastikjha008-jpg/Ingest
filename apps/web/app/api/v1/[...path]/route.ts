export const runtime = "nodejs";

type Context = { params: Promise<{ path: string[] }> };
const requestHeaders = ["accept", "authorization", "content-type", "content-length", "idempotency-key", "x-request-id"];
const responseHeaders = ["content-type", "content-disposition", "x-request-id", "retry-after", "idempotent-replayed", "location"];

function unavailable() {
  return Response.json({ error: { code: "UPSTREAM_UNAVAILABLE", message: "The conversion service is temporarily unavailable. Try again shortly.", retryable: true } }, { status: 503 });
}

async function forward(request: Request, context: Context) {
  const upstream = process.env.INGEST_API_UPSTREAM;
  if (!upstream) return unavailable();
  const { path } = await context.params;
  if (!path.every((entry) => /^[\w.=-]+$/.test(entry) && entry !== "." && entry !== "..")) return new Response(null, { status: 404 });
  const headers = new Headers();
  for (const name of requestHeaders) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }

  try {
    const url = new URL("/api/v1/" + path.map(encodeURIComponent).join("/"), upstream);
    url.search = new URL(request.url).search;
    const init: RequestInit & { duplex?: "half" } = { method: request.method, headers, cache: "no-store", redirect: "manual", signal: request.signal };
    if (request.body) { init.body = request.body; init.duplex = "half"; }
    const response = await fetch(url, init);
    if (response.status >= 300 && response.status < 400) return unavailable();
    const out = new Headers({ "cache-control": "no-store", "x-content-type-options": "nosniff" });
    for (const name of responseHeaders) {
      const value = response.headers.get(name);
      if (value !== null) out.set(name, value);
    }
    return new Response(response.body, { status: response.status, headers: out });
  } catch {
    return unavailable();
  }
}

export { forward as GET, forward as POST, forward as PUT, forward as PATCH, forward as DELETE };
