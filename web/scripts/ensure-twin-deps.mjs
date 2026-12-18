import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

// Build-time helper: prefer the real project root (cwd when npm runs the script).
const root = process.env.TWIN_ROOT || process.cwd();
const venv = join(root, "sim", ".venv");
const py = join(venv, "bin", "python");
const req = join(root, "sim", "requirements-prod.txt");

function run(cmd, args) {
  const r = spawnSync(cmd, args, { stdio: "inherit" });
  if (r.status !== 0) throw new Error(`${cmd} ${args.join(" ")} failed (${r.status})`);
}

if (!existsSync(req)) {
  console.warn(`skip twin:deps — ${req} not found (cwd=${root})`);
  process.exit(0);
}

if (!existsSync(py)) {
  mkdirSync(dirname(venv), { recursive: true });
  console.log("==> Creating Python venv for the twin engine");
  run("python3", ["-m", "venv", venv]);
  run(py, ["-m", "pip", "install", "-q", "--upgrade", "pip"]);
}
run(py, ["-m", "pip", "install", "-q", "-r", req]);
console.log("==> Twin Python deps ready");
