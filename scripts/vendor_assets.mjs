// Copy htmx and the web fonts from node_modules into parkezy/static/vendor,
// so the app works offline and never depends on a CDN.
import { copyFileSync, mkdirSync } from "node:fs";

const out = "parkezy/static/vendor";
mkdirSync(`${out}/fonts`, { recursive: true });
copyFileSync("node_modules/htmx.org/dist/htmx.min.js", `${out}/htmx.min.js`);

const fonts = {
  "inter": [400, 500, 600],
  "space-grotesk": [500, 600, 700],
  "jetbrains-mono": [500],
};
for (const [family, weights] of Object.entries(fonts)) {
  for (const w of weights) {
    const file = `${family}-latin-${w}-normal.woff2`;
    copyFileSync(`node_modules/@fontsource/${family}/files/${file}`, `${out}/fonts/${file}`);
  }
}
console.log("vendored htmx and fonts into", out);
