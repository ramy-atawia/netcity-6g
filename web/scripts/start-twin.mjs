/**
 * Starts the FastAPI twin on loopback for the Next.js server.
 *
 * Paths must use process.cwd() (the app root), not import.meta.url — Next bundles
 * this file under .next/server, so a relative path from the bundle misses sim/.
 */
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const root = process.env.TWIN_ROOT || process.cwd();
const port = Number(process.env.SIM_PORT || 8765);
const host = "127.0.0.1";
const reqFile = join(root, "sim", "requirements-prod.txt");

export function simUrl() {
  return `http://${host}:${port}`;
}

function shouldAutostart() {
  if (process.env.TWIN_AUTOSTART === "1") return true;
  if (process.env.TWIN_AUTOSTART === "0") return false;
  return process.env.NODE_ENV === "production" || Boolean(process.env.CURSOR_APP_ID || process.env.VERCEL);
}

async function healthy() {
  try {
    const r = await fetch(`${simUrl()}/api/health`, { signal: AbortSignal.timeout(1000) });
    return r.ok;
  } catch {
    return false;
  }
}

function waitHealthy(ms = 120_000) {
  const start = Date.now();
  return new Promise((resolve, reject) => {
    const tick = async () => {
      if (await healthy()) return resolve(true);
      if (Date.now() - start > ms) return reject(new Error(`twin health check timed out on :${port}`));
      setTimeout(tick, 400);
    };
    tick();
  });
}

function run(cmd, args, opts = {}) {
  const r = spawnSync(cmd, args, { encoding: "utf8", ...opts });
  if (r.status !== 0) {
    const err = (r.stderr || r.stdout || "").trim() || `${cmd} exited ${r.status}`;
    throw new Error(err.slice(0, 500));
  }
  return r;
}

/** Prefer a durable venv in the app tree; fall back to /tmp on read-only deploys. */
function resolveVenvPython() {
  const candidates = [
    join(root, "sim", ".venv"),
    join("/tmp", "netcity-twin-venv"),
  ];
  for (const dir of candidates) {
    const py = join(dir, "bin", "python");
    if (existsSync(py)) return py;
  }
  return null;
}

function ensurePythonEnv() {
  const existing = resolveVenvPython();
  if (existing) return existing;

  if (!existsSync(reqFile)) {
    throw new Error(`Missing ${reqFile} (cwd=${root})`);
  }
  const python = process.env.TWIN_PYTHON_BIN || "python3";
  const check = spawnSync(python, ["--version"], { encoding: "utf8" });
  if (check.status !== 0) {
    throw new Error(`python3 is not available on this host (${check.stderr || check.error || "not found"})`);
  }

  let venvDir = join(root, "sim", ".venv");
  try {
    mkdirSync(venvDir, { recursive: true });
    writeFileSync(join(venvDir, ".write-test"), "ok");
  } catch {
    venvDir = join("/tmp", "netcity-twin-venv");
    mkdirSync(venvDir, { recursive: true });
  }

  console.log(`==> Creating twin venv at ${venvDir}`);
  run(python, ["-m", "venv", venvDir]);
  const py = join(venvDir, "bin", "python");
  run(py, ["-m", "pip", "install", "-q", "--upgrade", "pip"]);
  run(py, ["-m", "pip", "install", "-q", "-r", reqFile]);
  return py;
}

let starting = null;

export async function ensureTwin() {
  if (globalThis.__netcityTwinReady) return;
  if (starting) return starting;
  starting = (async () => {
    if (await healthy()) {
      globalThis.__netcityTwinReady = true;
      return;
    }
    if (!shouldAutostart()) {
      throw new Error("Twin engine is not running. Start it with ./dev.sh from the project root.");
    }

    const py = process.env.TWIN_PYTHON || ensurePythonEnv();
    if (!existsSync(py)) {
      throw new Error(`Twin Python missing at ${py}`);
    }
    if (!existsSync(join(root, "sim", "twin", "api.py"))) {
      throw new Error(`Twin package missing under ${join(root, "sim")} (cwd=${root})`);
    }

    const env = {
      ...process.env,
      TWIN_NO_SUMO: process.env.TWIN_NO_SUMO ?? "1",
      LLM_DISABLED: process.env.LLM_DISABLED ?? (process.env.LLM_BASE_URL ? "0" : "1"),
      PYTHONUNBUFFERED: "1",
      PYTHONPATH: join(root, "sim"),
    };
    console.log(`==> Starting twin with ${py} (cwd=${join(root, "sim")})`);
    const child = spawn(
      py,
      ["-m", "uvicorn", "twin.api:app", "--host", host, "--port", String(port), "--log-level", "info"],
      { cwd: join(root, "sim"), env, stdio: ["ignore", "inherit", "inherit"] },
    );
    child.on("exit", (code, signal) => {
      globalThis.__netcityTwinReady = false;
      starting = null;
      console.error(`twin engine exited code=${code} signal=${signal}`);
    });
    await waitHealthy();
    globalThis.__netcityTwinReady = true;
  })();
  try {
    await starting;
  } finally {
    starting = null;
  }
}
