import type { Metadata } from "next";
import { Converter } from "@/components/converter/converter";
export const metadata: Metadata = { title: "New conversion" };
export default async function Page({ searchParams }: { searchParams: Promise<{ retry?: string | string[] }> }) {
  const { retry } = await searchParams;
  return <Converter key={typeof retry === "string" ? retry : "new"} retryId={typeof retry === "string" ? retry : undefined} />;
}
