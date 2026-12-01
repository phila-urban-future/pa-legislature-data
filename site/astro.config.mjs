// Published to GitHub Pages at https://phila-urban-future.github.io/pa-legislature-data/.
// SITE_URL and BASE_PATH override that for local previews or a custom domain.
import { defineConfig } from "astro/config";

export default defineConfig({
  site: process.env.SITE_URL ?? "https://phila-urban-future.github.io",
  base: process.env.BASE_PATH ?? "/pa-legislature-data",
  trailingSlash: "always",
  build: { format: "directory" },
});
