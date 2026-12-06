import type { Metadata } from "next";
import { DocumentLibrary } from "@/components/workspace/document-library";
export const metadata: Metadata = { title: "My documents" };
export default function Page() { return <DocumentLibrary />; }
