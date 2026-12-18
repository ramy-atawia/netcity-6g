import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const venv = join(root, "sim", ".venv");
const py = join(venv, "bin", "python");
const req = join(root, "sim", "requirements-prod.txt");

function run(cmd, args, opts = {}) {
  const r = spawnSync(cmd, args, { stdio: "inherit", ...opts });
  if (r.status !== 0) throw new Error(`${cmd} ${args.join(" ")} failed (${r.status})`);
}

if (!existsSync(py)) {
  mkdirSync(dirname(venv), { recursive: true });
  console.log("==> Creating Python venv for the twin engine");
  run("python3", ["-m", "venv", venv]);
  run(py, ["-m", "pip", "install", "-q", "--upgrade", "pip"]);
  run(py, ["-m", "pip", "install", "-q", "-r", req]);
} else {
  // Refresh lean deps so production stays aligned with requirements-prod.txt
  run(py, ["-m", "pip", "install", "-q", "-r", req]);
}
