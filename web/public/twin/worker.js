// Runs the Python twin (web/sim/twin) inside Pyodide in a module Web Worker.
// Protocol:
//   in:  { id, method, path, body }           -> out: { type: "reply", id, payload }
//   out: { type: "status", phase, detail }     startup progress / fatal error
//   out: { type: "state", payload }            pushed after ticks, like the SSE stream
const PYODIDE_VERSION = "314.0.8";
const PYODIDE_CDN = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;
const PYODIDE_LOCAL = new URL(`/pyodide/v${PYODIDE_VERSION}/`, self.location.origin).href;
const LOOP_MS = 50;
const MAX_TICKS_PER_SECOND = 20;
const STATE_PUSH_MS = 200;
const IDLE_PUSH_MS = 2000;
const LAB_BUDGET_MS = 70;
// One lab step costs more than a small slice, so at high sim speeds the lab is capped to a share of wall time.
const labShare = (speed) => (speed <= 2 ? 1 : 1.2 / speed);

let bridge = null;
const pending = [];

const status = (phase, detail) => self.postMessage({ type: "status", phase, detail });

function reply(msg) {
  let payload;
  try {
    payload = bridge.handle(msg.method, msg.path, msg.body ?? null);
  } catch (err) {
    payload = JSON.stringify({ status: 500, data: { detail: String(err?.message ?? err).split("\n").slice(-2).join(" ") } });
  }
  self.postMessage({ type: "reply", id: msg.id, payload });
}

self.onmessage = (e) => {
  if (bridge) reply(e.data);
  else pending.push(e.data);
};

function runLoop() {
  let carry = 0;
  let last = performance.now();
  let lastPush = 0;
  let lastT = null;
  let labCredit = 0;
  const loop = () => {
    const now = performance.now();
    const elapsed = (now - last) / 1000;
    last = now;
    try {
      const clock = JSON.parse(bridge.clock());
      if (clock.paused) {
        carry = 0;
      } else {
        carry = Math.min(carry + elapsed * clock.speed, MAX_TICKS_PER_SECOND * 0.25);
        while (carry >= 1) {
          carry -= 1;
          bridge.tick();
        }
      }
      labCredit = Math.min(labCredit + elapsed * 1000 * (clock.paused ? 1 : labShare(clock.speed)), 400);
      if (labCredit > 0) {
        const w0 = performance.now();
        bridge.work(LAB_BUDGET_MS);
        labCredit -= performance.now() - w0;
      }
      const t = JSON.parse(bridge.clock()).t;
      const since = performance.now() - lastPush;
      if ((t !== lastT && since >= STATE_PUSH_MS) || since >= IDLE_PUSH_MS) {
        lastT = t;
        lastPush = performance.now();
        self.postMessage({ type: "state", payload: bridge.handle("GET", "state", null) });
      }
    } catch (err) {
      status("error", `Simulation step failed: ${String(err?.message ?? err).split("\n").slice(-2).join(" ")}`);
    }
    setTimeout(loop, Math.max(0, LOOP_MS - (performance.now() - now)));
  };
  loop();
}

// Self-hosted copy first (scripts/copy-pyodide.mjs), jsDelivr if it is missing.
async function loadRuntime() {
  try {
    const manifest = await fetch(`${PYODIDE_LOCAL}manifest.json`).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))));
    const { loadPyodide } = await import(`${PYODIDE_LOCAL}pyodide.mjs`);
    return { loadPyodide, indexURL: PYODIDE_LOCAL, packageBaseUrl: manifest.packagesLocal ? PYODIDE_LOCAL : PYODIDE_CDN };
  } catch {
    const { loadPyodide } = await import(`${PYODIDE_CDN}pyodide.mjs`);
    return { loadPyodide, indexURL: PYODIDE_CDN, packageBaseUrl: PYODIDE_CDN };
  }
}

async function boot() {
  try {
    status("loading", "Downloading the Python runtime");
    const [runtime, pkg] = await Promise.all([
      loadRuntime(),
      fetch(new URL("./twin-py.json", import.meta.url), { cache: "no-cache" }).then((r) => {
        if (!r.ok) throw new Error(`twin package missing (${r.status})`);
        return r.json();
      }),
    ]);
    const py = await runtime.loadPyodide({ indexURL: runtime.indexURL, packageBaseUrl: runtime.packageBaseUrl, env: { LLM_DISABLED: "1", TWIN_NO_SUMO: "1", HOME: "/home/pyodide" } });
    status("loading", "Loading numpy");
    await py.loadPackage("numpy");
    status("loading", "Generating the city and seeding the RAN");
    const base = "/home/pyodide/netcity";
    for (const [rel, text] of Object.entries(pkg.files)) {
      const path = `${base}/${rel}`;
      py.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
      py.FS.writeFile(path, text);
    }
    py.runPython(`import sys; sys.path.insert(0, "${base}")`);
    bridge = py.pyimport("twin.bridge");
    bridge.boot(7);
    status("ready", pkg.version);
    for (const msg of pending.splice(0)) reply(msg);
    runLoop();
  } catch (err) {
    status("error", String(err?.message ?? err).split("\n").slice(-2).join(" "));
  }
}

boot();
