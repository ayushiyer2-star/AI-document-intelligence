/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
  webpack: (config) => {
    // pdf.js references the optional Node "canvas" package; the browser build never needs it
    config.resolve.alias.canvas = false;
    return config;
  },
};

export default nextConfig;
