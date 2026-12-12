"use strict";
/**
 * Copy the shared shell page stylesheet (repo-root shell-ui/shell-ui.css, owned by the visual
 * design) next to the bundled pages. Looks in ../shell-ui (repo layout) and ./shell-ui (the
 * Windows build copy). Without it the pages fall back to a minimal built-in style.
 */
const fs = require("fs");
const path = require("path");

const dest = path.join(__dirname, "..", "src", "pages", "shell-ui.css");
const candidates = [
  path.join(__dirname, "..", "..", "shell-ui", "shell-ui.css"),
  path.join(__dirname, "..", "shell-ui", "shell-ui.css"),
];
const src = candidates.find((p) => fs.existsSync(p));
if (src) {
  fs.copyFileSync(src, dest);
  console.log(`shell-ui.css <- ${src}`);
} else {
  fs.copyFileSync(path.join(__dirname, "..", "src", "pages", "fallback.css"), dest);
  console.warn("shell-ui/shell-ui.css not found: using the minimal fallback style");
}
