export async function register() {
  if (process.env.NEXT_RUNTIME !== "nodejs") return;
  // Start (or attach to) the loopback twin engine once per server process.
  const { ensureTwin } = await import("../scripts/start-twin.mjs");
  try {
    await ensureTwin();
    console.log("NetCity twin engine is ready");
  } catch (err) {
    console.error("NetCity twin engine failed to start:", err);
  }
}
