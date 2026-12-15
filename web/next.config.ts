import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  experimental: {
    // Dev rewrites stop at 30s. A question with retries can take longer.
    proxyTimeout: 480_000,
  },
  async rewrites() {
    const api = process.env.FAMILYKG_API_ORIGIN ?? "http://127.0.0.1:8641";
    return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
  },
};

export default nextConfig;
