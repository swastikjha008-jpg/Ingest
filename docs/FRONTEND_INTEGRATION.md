# Frontend integration

The Next.js workspace uses the supplied `@ingest/api-client` and a Supabase session. The workspace switches to connected mode when the server receives the API upstream, Supabase URL and public Supabase key. Without these variables, the existing sample workspace runs locally. Partial configuration shows an actionable setup error.

- The browser sends authenticated requests to the same-origin `/api/v1` proxy. The API verifies the session, authorizes the resource and records a request ID.
- The converter checks the server's capabilities, validates uploads, queues one document at a time and displays the worker's reported stage and progress. A failed item does not discard successful exports.
- Document results use real tokenizer counts, preview responses and signed full downloads. The UI renders preview content as text. Collections preserve the existing GlassFolder interactions with server-backed counts and document IDs.
- Documents, jobs, collections, usage and scoped API keys use their backend endpoints. A new API key is displayed once and is kept only in transient UI state.
- Connected accounts and the sample workspace keep distinct data. The sample fixtures are never uploaded to a connected account.

Supabase itself authorizes sign-in, sign-up and password recovery. Configure the site's authentication redirect allowlist and email provider for production. For example, a deployment at `https://ingest.example.com` should allow `https://ingest.example.com/workspace`.
