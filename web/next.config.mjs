// Browser security headers. They limit what a page can load and who can embed it; they do not hide a visitor's own requests.
// 'unsafe-inline' is needed for the small scripts Next.js puts in the page.
const CONTENT_SECURITY_POLICY = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self'",
  "connect-src 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];
// `npm run dev` needs eval and a websocket for live reloading, so the policy is for the production build only.
if (process.env.NODE_ENV === "production") {
  securityHeaders.push({ key: "Content-Security-Policy", value: CONTENT_SECURITY_POLICY });
}

/** @type {import('next').NextConfig} */
const nextConfig = {
  // The dev server is bound to 127.0.0.1, and both names for this computer may open it.
  poweredByHeader: false, // do not announce the framework in every response
  allowedDevOrigins: ["localhost", "127.0.0.1"],
  agentRules: false,
  experimental: { agentUpgrade: false },
  headers: async () => [{ source: "/:path*", headers: securityHeaders }],
};

export default nextConfig;
