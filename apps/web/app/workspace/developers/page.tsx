import type { Metadata } from "next";
import { Developers } from "@/components/workspace/developers";
export const metadata: Metadata = { title: "Developer API" };
export default function Page() { return <Developers />; }
