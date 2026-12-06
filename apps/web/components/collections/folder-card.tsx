"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import type { GlassFolderProps } from "@/components/ui/glass-folder-cards";

const GlassFolder = dynamic(() => import("@/components/ui/glass-folder-cards"), {
  loading: () => <div className="folder-placeholder" aria-hidden="true" />,
});

export function FolderCard(props: GlassFolderProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(236);
  useEffect(() => {
    const area = ref.current;
    if (!area) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.min(326, Math.floor(entry.contentRect.width / 1.26))));
    observer.observe(area);
    return () => observer.disconnect();
  }, []);
  return <div className="folder-card-slot" ref={ref}><GlassFolder tone="auto" {...props} width={width} /></div>;
}
