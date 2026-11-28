import { defineConfig } from "astro/config";

import react from "@astrojs/react";
import tailwindcss from "@tailwindcss/vite";

const publicUrl = process.env.DJANGO_PUBLIC_URL ?? "http://localhost:9005";
const apiTarget = process.env.SITE_DATA_API_URL ?? "http://localhost:8005";
const behindHttpsProxy = process.env.ASTRO_BEHIND_HTTPS_PROXY === "1";

let hmr;
if (behindHttpsProxy && publicUrl.startsWith("https://")) {
  const { hostname } = new URL(publicUrl);
  hmr = { protocol: "wss", host: hostname, clientPort: 443 };
}

export default defineConfig({
  output: "static",
  site: publicUrl,

  vite: {
    server: {
      host: true,
      allowedHosts: true,
      hmr,
      // Astro dev (:4321) serves HTML; /api/image/* must reach Django, not Vite.
      proxy: {
        "/api": {
          target: apiTarget,
          changeOrigin: true,
        },
        "/admin": {
          target: apiTarget,
          changeOrigin: true,
        },
      },
    },

    plugins: [tailwindcss()],
    optimizeDeps: {
      exclude: ["@ffmpeg/ffmpeg", "@ffmpeg/util"],
    },
  },

  integrations: [react()]
});