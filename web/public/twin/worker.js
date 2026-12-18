// Runs the Python twin (web/sim/twin) inside Pyodide in a module Web Worker.
// Protocol:
//   in:  { id, method, path, body }           -> out: { type: "reply", id, payload }
//   out: { type: "status", phase, detail }     startup progress / fatal error
//   out: { type: "state", payload }            pushed after ticks, like the SSE stream
const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const LOOP_MS = 50;
const MAX_TICKS_PER_SECOND = 20;
const STATE_PUSH_MS = 200;
const IDLE_PUSH_MS = 2000;
const LAB_BUDGET_MS = 70;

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
      bridge.work(LAB_BUDGET_MS);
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

async function boot() {
  try {
    status("loading", "Downloading the Python runtime");
    const [{ loadPyodide }, pkg] = await Promise.all([
      import(`${PYODIDE_URL}pyodide.mjs`),
      fetch(new URL("./twin-py.json", import.meta.url), { cache: "no-cache" }).then((r) => {
        if (!r.ok) throw new Error(`twin package missing (${r.status})`);
        return r.json();
      }),
    ]);
    const py = await loadPyodide({ indexURL: PYODIDE_URL, env: { LLM_DISABLED: "1", TWIN_NO_SUMO: "1", HOME: "/home/pyodide" } });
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
