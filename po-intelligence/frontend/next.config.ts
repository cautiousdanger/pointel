import type { NextConfig } from "next";

// In Docker, frontend proxies /api to the backend service name.
// Locally (npm run dev outside Docker), point at host backend port.
const API_PROXY_TARGET =
  process.env.API_PROXY_TARGET?.replace(/\/$/, "") || "http://backend:8000";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // /api/* is handled by app/api/[...path]/route.ts (long-timeout proxy).
  // Only proxy lightweight health endpoints via rewrite.
  async rewrites() {
    return [
      {
        source: "/health",
        destination: `${API_PROXY_TARGET}/health`,
      },
      {
        source: "/ready",
        destination: `${API_PROXY_TARGET}/ready`,
      },
      {
        source: "/me",
        destination: `${API_PROXY_TARGET}/me`,
      },
    ];
  },
};

export default nextConfig;
