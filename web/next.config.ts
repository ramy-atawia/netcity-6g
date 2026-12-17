import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  cacheComponents: true,
  devIndicators: false,
  experimental: {
    // advisor questions run on a local CPU LLM and can take well over the 30 s default
    proxyTimeout: 180_000,
  },
  async rewrites() {
    const sim = process.env.SIM_URL ?? "http://127.0.0.1:8765";
    return [{ source: "/api/:path*", destination: `${sim}/api/:path*` }];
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
