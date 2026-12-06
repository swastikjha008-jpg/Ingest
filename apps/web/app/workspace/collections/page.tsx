import type { Metadata } from "next";
import { Collections } from "@/components/collections/collections";
export const metadata: Metadata = { title: "Collections" };
export default function Page() { return <Collections />; }
