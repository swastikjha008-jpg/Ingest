"use client";

import { createContext, useCallback, useContext, useState, useSyncExternalStore, type ReactNode } from "react";
import { INITIAL_DATA, type WorkspaceData } from "@/lib/seed";

const KEY = "ingest.workspace.v1";
let cachedRaw: string | null = null;
let cachedData = INITIAL_DATA;
const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  function onStorage(event: StorageEvent) { if (event.key === KEY || event.key === null) listener(); }
  window.addEventListener("storage", onStorage);
  return () => { listeners.delete(listener); window.removeEventListener("storage", onStorage); };
}

function readData() {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw !== cachedRaw) {
      cachedRaw = raw;
      const parsed: Partial<WorkspaceData> | null = raw ? JSON.parse(raw) : null;
      cachedData = parsed?.version === 1 && Array.isArray(parsed.documents) && Array.isArray(parsed.folders)
        && Array.isArray(parsed.history) && parsed.preferences && parsed.profile ? parsed as WorkspaceData : INITIAL_DATA;
    }
    return cachedData;
  } catch {
    cachedData = INITIAL_DATA;
    return cachedData;
  }
}
const serverData = () => INITIAL_DATA;
type Update = (change: (current: WorkspaceData) => WorkspaceData) => boolean;
const WorkspaceContext = createContext<{ data: WorkspaceData; update: Update } | null>(null);

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const data = useSyncExternalStore(subscribe, readData, serverData);
  const [error, setError] = useState("");
  const update = useCallback<Update>((change) => {
    try {
      const next = change(readData());
      const raw = JSON.stringify(next);
      localStorage.setItem(KEY, raw);
      cachedRaw = raw;
      cachedData = next;
      listeners.forEach((listener) => listener());
      setError("");
      return true;
    } catch {
      setError("Browser storage is unavailable or full. Your changes could not be saved.");
      return false;
    }
  }, []);
  return <WorkspaceContext.Provider value={{ data, update }}>
    {error && <p className="storage-error" role="alert">{error}</p>}
    {children}
  </WorkspaceContext.Provider>;
}

export function useWorkspace() {
  const context = useContext(WorkspaceContext);
  if (!context) throw new Error("WorkspaceProvider is required");
  return context;
}
