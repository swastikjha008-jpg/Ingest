export type WorkspaceConfig = { authUrl: string; authKey: string } | { error: string } | null;

export function workspaceConfig(): WorkspaceConfig {
  const authUrl = process.env.INGEST_SUPABASE_URL || process.env.NEXT_PUBLIC_SUPABASE_URL || "";
  const authKey = process.env.INGEST_SUPABASE_PUBLISHABLE_KEY || process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY || "";
  const backend = process.env.INGEST_API_UPSTREAM;
  if (!authUrl && !authKey && !backend) return null;
  if (!authUrl || !authKey || !backend || !/^https?:\/\//.test(authUrl)) {
    return { error: "Set the API upstream, Supabase URL and public Supabase key to connect this workspace." };
  }
  if (authKey.startsWith("sb_secret_")) return { error: "Use the public Supabase key for browser authentication." };
  try {
    const claims = JSON.parse(Buffer.from(authKey.split(".")[1] ?? "", "base64url").toString());
    if (claims.role && claims.role !== "anon") return { error: "Use the anonymous or publishable Supabase key in the web configuration." };
  } catch { /* Publishable keys are opaque. */ }
  return { authUrl, authKey };
}
