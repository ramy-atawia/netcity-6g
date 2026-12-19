import type { NextConfig } from "next";

// With SIM_URL set (./dev.sh), /api goes to the native Python engine. Without it
// there is no /api and the UI runs the same engine in a Pyodide Web Worker.
const simUrl = process.env.SIM_URL?.replace(/\/$/, "");

const nextConfig: NextConfig = {
  cacheComponents: true,
  serverExternalPackages: ["@electric-sql/pglite", "pg"],
  env: { NEXT_PUBLIC_TWIN_SERVER: simUrl ? "1" : "0" },
  devIndicators: false,
  experimental: {
    // advisor questions run on a local CPU LLM and can take well over the 30 s default
    proxyTimeout: 180_000,
  },
  async headers() {
    return [
      {
        // Keep the document shell fresh for iOS Safari (hashed /_next assets stay cacheable).
        source: "/",
        headers: [
          { key: "Cache-Control", value: "private, no-cache, no-store, must-revalidate" },
          { key: "Pragma", value: "no-cache" },
        ],
      },
      {
        // versioned path, so it can be cached for good
        source: "/pyodide/:path*",
        headers: [{ key: "Cache-Control", value: "public, max-age=31536000, immutable" }],
      },
    ];
  },
  async rewrites() {
    // Keep Next.js flight-logs + SemIf coach on this app; proxy other /api to the twin.
    return simUrl
      ? [{ source: "/api/((?!flight-logs(?:/|$)|coach(?:/|$)).*)", destination: `${simUrl}/api/$1` }]
      : [];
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
