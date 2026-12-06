import type { Metadata } from "next";
import { Overview } from "@/components/workspace/overview";
export const metadata: Metadata = { title: "Workspace" };
export default function Page() { return <Overview />; }
