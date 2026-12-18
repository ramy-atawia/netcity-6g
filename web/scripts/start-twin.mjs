/**
 * Starts the FastAPI twin on loopback and keeps it alive for the Next process.
 * Local `./dev.sh` owns uvicorn; production / `next start` boots it here.
 */
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const py = process.env.TWIN_PYTHON || join(root, "sim", ".venv", "bin", "python");
const port = Number(process.env.SIM_PORT || 8765);
const host = "127.0.0.1";

export function simUrl() {
  return `http://${host}:${port}`;
}

function shouldAutostart() {
  if (process.env.TWIN_AUTOSTART === "1") return true;
  if (process.env.TWIN_AUTOSTART === "0") return false;
  // Published / production Next server: boot the twin ourselves.
  return process.env.NODE_ENV === "production" || Boolean(process.env.CURSOR_APP_ID || process.env.VERCEL);
}

async function healthy() {
  try {
    const r = await fetch(`${simUrl()}/api/health`, { signal: AbortSignal.timeout(800) });
    return r.ok;
  } catch {
    return false;
  }
}

function waitHealthy(ms = 90_000) {
  const start = Date.now();
  return new Promise((resolve, reject) => {
    const tick = async () => {
      if (await healthy()) return resolve(true);
      if (Date.now() - start > ms) return reject(new Error(`twin health check timed out on :${port}`));
      setTimeout(tick, 300);
    };
    tick();
  });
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
    if (!existsSync(py)) {
      throw new Error(`Twin Python missing at ${py}. Run: npm run twin:deps`);
    }
    const env = {
      ...process.env,
      TWIN_NO_SUMO: process.env.TWIN_NO_SUMO ?? "1",
      LLM_DISABLED: process.env.LLM_DISABLED ?? (process.env.LLM_BASE_URL ? "0" : "1"),
      PYTHONUNBUFFERED: "1",
    };
    const child = spawn(
      py,
      ["-m", "uvicorn", "twin.api:app", "--host", host, "--port", String(port), "--log-level", "warning"],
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
