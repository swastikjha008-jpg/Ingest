"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { ConversionForm } from "@/components/workspace/conversion-form";
import { PageHeading } from "@/components/workspace/shared";
import { DEFAULT_PREFERENCES, validChunks, type Preferences } from "@/lib/conversion";
import { INITIAL_DATA } from "@/lib/seed";
import { useWorkspace } from "@/store/workspace";

export function Settings() {
  const { data, update } = useWorkspace();
  const [profile, setProfile] = useState<typeof data.profile | null>(null);
  const [draft, setDraft] = useState<Preferences | null>(null);
  const [message, setMessage] = useState("");
  const [confirm, setConfirm] = useState(false);
  const activeProfile = profile ?? data.profile;
  const preferences = draft ?? data.preferences;
  return <>
    <PageHeading title="Settings" description="Set your profile and default conversion options for this browser." />
    <div className="settings-grid">
      <section className="panel"><h2>Profile preview</h2><p className="muted">Your display name appears on the workspace overview.</p>
        <form className="settings-form" onSubmit={(event) => {
          event.preventDefault();
          if (!activeProfile.name.trim()) return;
          if (update((current) => ({ ...current, profile: { ...activeProfile, name: activeProfile.name.trim() } }))) {
            setProfile(null); setMessage("Profile saved.");
          }
        }}>
          <label className="field">Display name<input required value={activeProfile.name} maxLength={60} onChange={(event) => setProfile({ ...activeProfile, name: event.target.value })} /></label>
          <label className="field">Email<input type="email" value={activeProfile.email} maxLength={120} onChange={(event) => setProfile({ ...activeProfile, email: event.target.value })} /></label>
          <Button type="submit" variant="primary" disabled={!activeProfile.name.trim()}>Save profile</Button>
        </form>
      </section>
      <section className="panel"><h2>Conversion defaults</h2><p className="muted">New demos start with these options.</p>
        <form className="settings-form" onSubmit={(event) => {
          event.preventDefault();
          if (validChunks(preferences) && update((current) => ({ ...current, preferences }))) {
            setDraft(null); setMessage("Conversion defaults saved.");
          }
        }}>
          <ConversionForm preferences={preferences} onChange={setDraft} />
          {!validChunks(preferences) && <p className="validation" role="alert">Use a chunk size of 16–4096 and an overlap smaller than the chunk size.</p>}
          <Button type="submit" variant="primary" disabled={!validChunks(preferences)}>Save defaults</Button>
        </form>
      </section>
    </div>
    <section className="panel storage-panel"><div><h2>Local storage</h2><p className="muted">{data.documents.length} documents, {data.folders.length} collections, and {data.history.length} conversion runs are stored in this browser.</p></div>
      <Button variant="danger" onClick={() => setConfirm(true)}>Clear local data</Button>
    </section>
    <p className="accent-ink mt-4" role="status">{message}</p>
    {confirm && <Modal title="Clear local data?" description="This removes your documents, collections, and history from this browser and restores the default profile and preferences." onClose={() => setConfirm(false)}>
      <div className="modal-actions"><Button onClick={() => setConfirm(false)}>Cancel</Button><Button variant="danger" onClick={() => {
        if (update(() => ({ ...INITIAL_DATA, documents: [], folders: [], history: [], preferences: DEFAULT_PREFERENCES }))) {
          setProfile(null); setDraft(null); setConfirm(false); setMessage("Local workspace data cleared.");
        }
      }}>Clear workspace</Button></div>
    </Modal>}
  </>;
}
