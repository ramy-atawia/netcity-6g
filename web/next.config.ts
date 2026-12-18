import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  cacheComponents: true,
  devIndicators: false,
  // Local ./dev.sh still starts uvicorn on SIM_URL; production uses the App Router
  // proxy in src/app/api/[...path] which also boots the twin via instrumentation.
  async rewrites() {
    if (process.env.SIM_PROXY === "0") return [];
    // Prefer the Route Handler (auth + twin start). Rewrites are disabled so
    // every /api call goes through requireIdentity.
    return [];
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
