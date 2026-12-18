import type { NextConfig } from "next";

// With SIM_URL set (./dev.sh), /api goes to the native Python engine. Without it
// there is no /api and the UI runs the same engine in a Pyodide Web Worker.
const simUrl = process.env.SIM_URL?.replace(/\/$/, "");

const nextConfig: NextConfig = {
  cacheComponents: true,
  env: { NEXT_PUBLIC_TWIN_SERVER: simUrl ? "1" : "0" },
  devIndicators: false,
  experimental: {
    // advisor questions run on a local CPU LLM and can take well over the 30 s default
    proxyTimeout: 180_000,
  },
  async headers() {
    return [
      {
        // versioned path, so it can be cached for good
        source: "/pyodide/:path*",
        headers: [{ key: "Cache-Control", value: "public, max-age=31536000, immutable" }],
      },
    ];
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
