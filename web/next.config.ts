import type { NextConfig } from "next";

/**
 * Static export.
 *
 * Blackstart is a finished study rendered from precomputed JSON, not an app
 * with a runtime. Nothing on the page needs a server: the components fetch
 * `/data/*.json` in the browser, and those files are built by
 * `analysis/export_site_data.py` and shipped as plain assets. Exporting to
 * static HTML means the deploy has no runtime cost, no cold start and no bill,
 * which is the whole reason this project can live on a free tier forever.
 *
 * `images.unoptimized` is required under `output: "export"` -- the default
 * image loader needs a server to resize on request, and without this the build
 * fails the moment anything uses `next/image`.
 */
const nextConfig: NextConfig = {
  output: "export",

  images: {
    unoptimized: true,
  },

  // Emit `/methods/index.html` rather than `/methods.html`, so a static host
  // resolves directory-style URLs without per-host rewrite rules.
  trailingSlash: true,
};

export default nextConfig;
