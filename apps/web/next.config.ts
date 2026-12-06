import type { NextConfig } from "next";

const config: NextConfig = {
  output: process.env.INGEST_STANDALONE === "1" ? "standalone" : undefined,
  transpilePackages: ["@ingest/api-client"],
};
export default config;
