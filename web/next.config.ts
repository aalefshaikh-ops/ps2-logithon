import type { NextConfig } from "next";

// Optional same-origin proxy. Set NEXT_PUBLIC_API_URL=/api in the browser and API_PROXY_TARGET
// to the FastAPI origin. Default setup (absolute NEXT_PUBLIC_API_URL) calls FastAPI directly.
const API_TARGET = (process.env.API_PROXY_TARGET ?? "http://localhost:8000").replace(/\/+$/, "");

const nextConfig: NextConfig = {
  reactStrictMode: true,
  agentRules: false,
  experimental: { agentUpgrade: false },
  devIndicators: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_TARGET}/:path*` }];
  },
};

export default nextConfig;
