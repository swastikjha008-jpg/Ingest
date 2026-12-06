import type { Metadata } from "next";
import { ConversionHistory } from "@/components/workspace/history";
export const metadata: Metadata = { title: "Conversion history" };
export default function Page() { return <ConversionHistory />; }
