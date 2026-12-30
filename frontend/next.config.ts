import type { NextConfig } from "next";

// Render gives the private address without a scheme, for example tarnfield-backend:10000.
const backend = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/^(?!https?:\/\/)/, "http://");

const nextConfig: NextConfig = {
  // Every page is private, per-user data, so nothing is cached between visits. Leaving cacheComponents
  // off also means a half-written decision is never kept alive behind another submission.
  output: "standalone",
  // The default is 30 seconds. A hosted backend that is starting up can need longer to answer the first request.
  experimental: { proxyTimeout: 120_000 },
  turbopack: {
    rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } },
  },
  // The browser only ever talks to this origin. The backend address and all keys stay on the server.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
};

export default nextConfig;
