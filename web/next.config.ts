import type { NextConfig } from "next";

// With SIM_URL set (./dev.sh), /api goes to the native Python engine. Without it
// there is no /api and the UI runs the same engine in a Pyodide Web Worker.
const simUrl = process.env.SIM_URL?.replace(/\/$/, "");

const nextConfig: NextConfig = {
  cacheComponents: true,
  devIndicators: false,
  experimental: {
    // advisor questions run on a local CPU LLM and can take well over the 30 s default
    proxyTimeout: 180_000,
  },
  async rewrites() {
    return simUrl ? [{ source: "/api/:path*", destination: `${simUrl}/api/:path*` }] : [];
  },
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
