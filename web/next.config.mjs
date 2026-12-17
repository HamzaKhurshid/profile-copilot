/** @type {import('next').NextConfig} */
const nextConfig = {
  // The dev server is bound to 127.0.0.1, and both names for this computer may open it.
  allowedDevOrigins: ["localhost", "127.0.0.1"],
  agentRules: false,
  experimental: { agentUpgrade: false },
};

export default nextConfig;
