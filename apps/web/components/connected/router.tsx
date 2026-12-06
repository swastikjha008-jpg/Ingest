"use client";

import type { ReactNode } from "react";
import type { WorkspaceConfig } from "@/lib/workspace-config";
import { ConnectedConverter } from "./converter";
import { ConnectedCollections, ConnectedDocuments } from "./library";
import { ConnectedOverview, ConnectedHistory, ConnectedDevelopers, ConnectedSettings } from "./account";
import { ConnectedGate } from "./session";

const destinations = {
  "/workspace": ConnectedOverview,
  "/workspace/convert": ConnectedConverter,
  "/workspace/documents": ConnectedDocuments,
  "/workspace/collections": ConnectedCollections,
  "/workspace/history": ConnectedHistory,
  "/workspace/developers": ConnectedDevelopers,
  "/workspace/settings": ConnectedSettings,
} as const;

export function WorkspaceRouter({ path, config, children }: { path: string; config: WorkspaceConfig; children: ReactNode }) {
  const Page = destinations[path as keyof typeof destinations];
  if (!config || !Page) return children;
  return <ConnectedGate config={config}><Page /></ConnectedGate>;
}
