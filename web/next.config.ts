import type { NextConfig } from "next";

// The UI talks to the Python API (api/server.py) through /api on the same origin.
const API = process.env.NEGOTIA_API_URL ?? "http://127.0.0.1:8000";

// cacheComponents is off: every screen is a live client view of the API, nothing to prerender.
const nextConfig: NextConfig = {
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
};

export default nextConfig;
