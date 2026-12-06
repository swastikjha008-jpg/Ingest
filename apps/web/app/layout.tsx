import type { Metadata } from "next";
import type { ReactNode } from "react";
import { THEME_INIT } from "@/lib/theme";
import "@fontsource-variable/onest";
import "@fontsource-variable/geist-mono";
import "./globals.css";
import "./theme.css";

export const metadata: Metadata = {
  title: { default: "Ingest — Documents in. Context out.", template: "%s | Ingest" },
  description: "A developer-first workspace for turning documents into structured, AI-ready context.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" data-theme="light" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: THEME_INIT }} /></head>
      <body>{children}</body>
    </html>
  );
}
