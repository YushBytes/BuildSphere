import type { NextConfig } from "next";

// Security headers for every route. The browser only ever talks to this app; the BuildSphere API key stays on the
// server (see src/app/api/bs/[...path]/route.ts), so connect-src can stay 'self'.
const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "no-referrer" },
  // Phase 9: explicit first-party capture only; never delegate microphone access to preview/third-party frames.
  { key: "Permissions-Policy", value: "camera=(), microphone=(self), geolocation=()" },
];

const config: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  output: "standalone",
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default config;
