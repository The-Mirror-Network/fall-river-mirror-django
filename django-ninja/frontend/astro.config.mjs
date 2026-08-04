import { defineConfig } from "astro/config";

const publicUrl = process.env.DJANGO_PUBLIC_URL ?? "http://localhost:9005";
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
    },
  },
});
