/** @type {import('next').NextConfig} */
const nextConfig = {
  // The dev server is bound to 127.0.0.1, and both names for this computer may open it.
  poweredByHeader: false, // do not announce the framework in every response
  allowedDevOrigins: ["localhost", "127.0.0.1"],
  agentRules: false,
  experimental: { agentUpgrade: false },
};

export default nextConfig;
