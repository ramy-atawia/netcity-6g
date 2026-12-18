// Bundles the Python twin package into public/twin/twin-py.json so the browser
// worker can load it into Pyodide. Runs before `next dev` and `next build`.
import { createHash } from "node:crypto";
import { mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join, relative } from "node:path";

const root = process.cwd();
const src = join(root, "sim", "twin");
const outDir = join(root, "public", "twin");
const SKIP = new Set(["api.py"]);

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return name === "__pycache__" ? [] : walk(p);
    return name.endsWith(".py") && !SKIP.has(name) ? [p] : [];
  });
}

const files = {};
for (const p of walk(src).sort()) {
  files[relative(join(root, "sim"), p).split("\\").join("/")] = readFileSync(p, "utf8");
}
const version = createHash("sha256").update(JSON.stringify(files)).digest("hex").slice(0, 12);

mkdirSync(outDir, { recursive: true });
writeFileSync(join(outDir, "twin-py.json"), JSON.stringify({ version, files }));
console.log(`==> Packed ${Object.keys(files).length} twin modules for the browser (${version})`);
