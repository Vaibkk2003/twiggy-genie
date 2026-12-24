import path from "node:path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // The repo root has its own package-lock.json (Neon tooling); this app's root is this folder.
  turbopack: { root: path.resolve(__dirname) },
};

export default nextConfig;
