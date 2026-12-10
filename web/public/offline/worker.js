// The app's offline engine: the server's own game (bridge/local.py), in Python built for the browser (Pyodide).
// Two of these run at an offline table: the game, and a helper that works out hints and review odds ahead of time,
// so the game never waits on them. They talk to each other directly over a MessageChannel the page gives them.
// The page (src/offline.ts) starts them, passes the phones' messages in and out, and keeps the table it's handed.
let py = null;
let host = null; // the game's LocalHost, once started
let queue = Promise.resolve(); // the game's messages, one at a time and in order
let helperPort = null;

const post = (m, transfer) => self.postMessage(m, transfer || []);

async function boot(version, pyodide) {
  importScripts(`/offline/pyodide/${pyodide}/pyodide.js`);
  py = await loadPyodide({ indexURL: `/offline/pyodide/${pyodide}/` });
  const res = await fetch(`/offline/engine.zip?v=${encodeURIComponent(version)}`);
  if (!res.ok) throw new Error(`the engine didn't download (${res.status})`);
  py.unpackArchive(await res.arrayBuffer(), "zip", { extractDir: "/engine" });
  py.runPython(`
import os, sys
os.environ["BRIDGE_SOLVER_IN_PROCESS"] = "1"   # no worker processes in a browser
os.environ["BRIDGE_DATA_DIR"] = "/tmp/bridge"
sys.path.insert(0, "/engine")
import bridge.local
`);
}

async function startGame(m) {
  py.globals.set("js_post", (conn, text) => post({ op: "post", conn, text }));
  py.globals.set("js_helper", helperPort ? (n, call) => {
    // the game's Python hands over a Uint8Array already (to_js in startGame); a copy of its own, to hand on
    const bytes = call instanceof Uint8Array ? call.slice() : call.toJs();
    if (typeof call.destroy === "function") call.destroy();
    helperPort.postMessage({ n, call: bytes }, [bytes.buffer]);
  } : null);
  py.globals.set("start_args", py.toPy({ snapshot: m.snapshot || null, settings: m.settings || {}, code: m.code || "HOME", practice: m.practice || null }));
  await py.runPythonAsync(`
import json
from bridge.local import LocalHost
_a = start_args
host = LocalHost(js_post, snapshot=json.loads(_a["snapshot"]) if _a["snapshot"] else None,
                 settings=dict(_a["settings"]), code=_a["code"], practice=_a["practice"],
                 helper=(lambda n, call: js_helper(n, __import__("pyodide.ffi").ffi.to_js(call))) if js_helper else None)
`);
  host = py.globals.get("host");
  if (helperPort) {
    helperPort.onmessage = (ev) => {
      const { n, answer, failed } = ev.data;
      // straight away, not behind the game's queue: a message there may be waiting for this very answer
      try {
        if (failed !== undefined) host.helper_failed(n, failed);
        else host.helper_done(n, answer);
      } catch (e) {
        report(e);
      }
    };
  }
}

function report(e) {
  post({ op: "fault", message: String((e && e.message) || e).slice(-800) });
}

// the helper: runs one job at a time, handed over by the game
function startHelper() {
  py.runPython("import bridge.local\nbridge.local.ROLE = 'helper'"); // for the self-check (LocalHost.self_check)
  const run = py.globals.get("bridge").local.helper_run;
  helperPort.onmessage = (ev) => {
    const { n, call } = ev.data;
    let answer;
    try {
      const out = run(call);
      answer = out.toJs();
      out.destroy();
    } catch (e) {
      // the engine itself failed (say DDS ran out of memory), not just the job: Python can't be trusted after that,
      // so the game is told at once and does this work itself from now on (bridge/local.py HelperExecutor.failed)
      report(e);
      helperPort.postMessage({ n, failed: String((e && e.message) || e).slice(-300) });
      return;
    }
    helperPort.postMessage({ n, answer }, [answer.buffer]);
  };
}

self.onmessage = async (ev) => {
  const m = ev.data;
  try {
    if (m.op === "ping") {
      // for a feedback report (src/diag.ts): answered at once, unless Python is busy with something right now
      post({ op: "pong", id: m.id });
    } else if (m.op === "boot") {
      if (m.port) helperPort = m.port;
      const t0 = performance.now();
      await boot(m.version, m.pyodide);
      if (m.role === "helper") startHelper();
      post({ op: "booted", seconds: (performance.now() - t0) / 1000 });
    } else if (m.op === "start") {
      await startGame(m);
      post({ op: "started" });
    } else if (m.op === "msg") {
      queue = queue.then(() => host.receive(m.conn, m.text)).catch(report);
    } else if (m.op === "close") {
      queue = queue.then(() => host.close(m.conn)).catch(report);
    } else if (m.op === "bench") {
      // the speed check (bridge/game/speed.py), in turn with the game's work
      queue = queue.then(() => post({ op: "bench", seconds: py.runPython("from bridge.game.speed import bench\nbench()") }))
        .catch((e) => post({ op: "error", message: String((e && e.message) || e).slice(-800) }));
    } else if (m.op === "work") {
      // a job from the server at a table there: this player's own hint, odds or second table (bridge/game/offload.py)
      queue = queue.then(() => {
        py.globals.set("work_job", m.job);
        post({ op: "work", id: m.id, text: py.runPython("from bridge.game.offload import run as _run\n_run(work_job)") });
      }).catch((e) => post({ op: "work", id: m.id, text: JSON.stringify({ error: String((e && e.message) || e) }) }));
    } else if (m.op === "report") {
      // feedback sent from this table: what the server would add to the note (bridge/local.py LocalHost.report)
      queue = queue.then(() => post({ op: "report", id: m.id, text: host.report(m.text) }))
        .catch((e) => post({ op: "report", id: m.id, text: JSON.stringify({ error: String((e && e.message) || e) }) }));
    } else if (m.op === "check") {
      // once per version on each device: does the helper really do the helper's work? (bridge/local.py self_check)
      queue = queue.then(async () => post({ op: "check", id: m.id, text: await host.self_check() }))
        .catch((e) => post({ op: "check", id: m.id, text: JSON.stringify({ ok: false, why: String((e && e.message) || e).slice(-160) }) }));
    } else if (m.op === "snapshot") {
      queue = queue.then(() => post({ op: "snapshot", text: host.snapshot() })).catch(report);
    }
  } catch (e) {
    post({ op: "error", message: String((e && e.message) || e).slice(-800) });
  }
};
