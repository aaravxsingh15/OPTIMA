import type { NextConfig } from "next";

// On Vercel, vercel.json routes /api/* to the Python service on the same domain.
// Locally, or when the analytics API is hosted elsewhere, /api/* is proxied to OPTIMA_API_URL.
const api = process.env.OPTIMA_API_URL ?? (process.env.VERCEL ? undefined : "http://127.0.0.1:8000");

const config: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
  experimental: { proxyTimeout: 120_000 },
  async rewrites() {
    return api ? [{ source: "/api/:path*", destination: `${api.replace(/\/$/, "")}/api/:path*` }] : [];
  },
  async headers() {
    return [{
      source: "/(.*)",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "no-referrer" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
      ],
    }];
  },
};

export default config;
