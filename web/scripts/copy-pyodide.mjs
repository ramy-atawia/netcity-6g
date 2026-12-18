// Self-hosts the Pyodide runtime under public/pyodide/v<version>/ so the in-browser
// engine loads from this origin. The core comes from the pinned npm package; the numpy
// wheel is downloaded once and checked against the lockfile hash. If the download fails
// the manifest says so and the worker fetches numpy from jsDelivr instead.
import { createHash } from "node:crypto";
import { copyFile, mkdir, readFile, stat, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const pkgDir = join(root, "node_modules", "pyodide");
const { version } = JSON.parse(await readFile(join(pkgDir, "package.json"), "utf8"));
const out = join(root, "public", "pyodide", `v${version}`);
const CDN = `https://cdn.jsdelivr.net/pyodide/v${version}/full/`;
const CORE = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"];
const PACKAGES = ["numpy"];

await mkdir(out, { recursive: true });
for (const f of CORE) await copyFile(join(pkgDir, f), join(out, f));

const lock = JSON.parse(await readFile(join(pkgDir, "pyodide-lock.json"), "utf8"));
const sha = (buf) => createHash("sha256").update(buf).digest("hex");
const exists = (p) => stat(p).then(() => true, () => false);

let packagesLocal = true;
for (const name of PACKAGES) {
  const { file_name: file, sha256 } = lock.packages[name];
  const dest = join(out, file);
  if ((await exists(dest)) && sha(await readFile(dest)) === sha256) continue;
  try {
    const res = await fetch(CDN + file, { signal: AbortSignal.timeout(60_000) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const buf = Buffer.from(await res.arrayBuffer());
    if (sha(buf) !== sha256) throw new Error("checksum mismatch");
    await writeFile(dest, buf);
  } catch (e) {
    packagesLocal = false;
    console.warn(`copy-pyodide: ${file} not self-hosted (${e.message}); the browser will load it from jsDelivr`);
  }
}

await writeFile(join(out, "manifest.json"), JSON.stringify({ version, packagesLocal, cdn: CDN }) + "\n");
console.log(`copy-pyodide: Pyodide ${version} in public/pyodide/v${version} (packages ${packagesLocal ? "local" : "from CDN"})`);
