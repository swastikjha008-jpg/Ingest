import type { ReactNode } from "react";
import { connection } from "next/server";
import { WorkspaceShell } from "@/components/workspace/shell";
import { workspaceConfig } from "@/lib/workspace-config";
export default async function Layout({ children }: { children: ReactNode }) {
  await connection();
  return <WorkspaceShell config={workspaceConfig()}>{children}</WorkspaceShell>;
}
