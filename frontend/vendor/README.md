# Vendored map renderer

MapLibre GL JS 6.20.0, BSD-3-Clause, downloaded from the official npm release tarball:
https://registry.npmjs.org/maplibre-gl/-/maplibre-gl-6.20.0.tgz

Project: https://github.com/maplibre/maplibre-gl-js
Documentation: https://maplibre.org/maplibre-gl-js/docs/

The distribution files are unmodified. `maplibre/LICENSE.txt` retains the upstream license and third-party notices. The empty shared module is part of the upstream distribution. The main ES module resolves its worker locally; all files are served from this application. No CDN, remote tile, glyph, sprite, analytics or remote routing request is configured.

SHA-256:
- maplibre-gl.mjs: 3e7652abcc851c11130c2cf8420466a6406fa21005b7dead60c3cbd822daf5f9
- maplibre-gl-worker.mjs: 03106a5a6e0cff7d459d36f6ca0c3fdea15cfcacec85b5ad19370a49512de598
- maplibre-gl-shared.mjs: e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
- maplibre-gl.css: a90798a1953017790e590f7e1bd35ff103a8a4263972cb47290b78adf86f8c20
- LICENSE.txt: ee5fc05a0677eaf69601d2c7db0d9ecd6cc27c3abc1d0733bc9ed34707cf8ef2

The host server must serve `.mjs` as JavaScript and allow a same-origin module worker. The browser needs WebGL support. Test runs use Chromium's software renderer to exercise WebGL in headless mode; normal browsers choose their own graphics device.
