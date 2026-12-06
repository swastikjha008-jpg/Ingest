"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ArrowUpRight, CodeXml, Files, FolderClosed, History, LayoutDashboard, Menu, PanelLeftClose, PanelLeftOpen, Plus, Settings, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { WorkspaceRouter } from "@/components/connected/router";
import { BrandMark } from "@/components/ui/brand";
import { ThemeToggle } from "@/components/ui/theme-toggle";
import { WorkspaceProvider } from "@/store/workspace";
import type { WorkspaceConfig } from "@/lib/workspace-config";

const links = [
  { path: "", label: "Overview", icon: LayoutDashboard },
  { path: "/convert", label: "New Conversion", icon: Plus },
  { path: "/documents", label: "My Documents", icon: Files },
  { path: "/collections", label: "Collections", icon: FolderClosed },
  { path: "/history", label: "Conversion History", icon: History },
  { path: "/developers", label: "Developer API", icon: CodeXml },
  { path: "/settings", label: "Settings", icon: Settings },
];

export function WorkspaceShell({ config, children }: { config: WorkspaceConfig; children: ReactNode }) {
  const path = usePathname();
  const [compact, setCompact] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  return <WorkspaceProvider>
    <div className="workspace-shell" data-compact={compact} data-menu={mobileOpen}>
      <a className="skip-link" href="#workspace-content">Skip to content</a>
      <aside id="workspace-sidebar" className="workspace-sidebar">
        <Link className="wordmark" href="/" onClick={() => setMobileOpen(false)}><BrandMark className="size-9" /><span>ingest.</span></Link>
        <nav aria-label="Workspace">
          {links.map(({ path: segment, label, icon: Icon }) => {
            const href = "/workspace" + segment;
            return <Link key={href} href={href} aria-current={path === href ? "page" : undefined} title={label} onClick={() => setMobileOpen(false)}>
              <Icon size={18} /><span>{label}</span>
            </Link>;
          })}
        </nav>
        <Link className="sidebar-site" href="/" title="Product site"><ArrowUpRight size={18} /><span>Product site</span></Link>
      </aside>
      <div className="workspace-body">
        <header className="workspace-bar">
          <button type="button" className="icon-button desktop-sidebar-toggle" aria-label={compact ? "Expand sidebar" : "Collapse sidebar"} aria-controls="workspace-sidebar" aria-expanded={!compact} onClick={() => setCompact(!compact)}>
            {compact ? <PanelLeftOpen size={19} /> : <PanelLeftClose size={19} />}
          </button>
          <button type="button" className="icon-button mobile-sidebar-toggle" aria-label={mobileOpen ? "Close navigation" : "Open navigation"} aria-controls="workspace-sidebar" aria-expanded={mobileOpen} onClick={() => setMobileOpen(!mobileOpen)}>
            {mobileOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
          <span className="workspace-crumb">Workspace <span aria-hidden="true">/</span> <strong>{links.find((link) => "/workspace" + link.path === path)?.label ?? "Overview"}</strong></span>
          <span className="local-status"><span /> {config ? "Connected workspace" : "Sample workspace"}</span>
          <ThemeToggle />
        </header>
        <main id="workspace-content" className="workspace-content"><WorkspaceRouter path={path} config={config}>{children}</WorkspaceRouter></main>
      </div>
    </div>
  </WorkspaceProvider>;
}
