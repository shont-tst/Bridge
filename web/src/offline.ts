import { VERSION } from "./version";
import { deviceId, deviceName } from "./connection";
import type { TableBrief } from "./types";
import { ago, noteError, noteProblem } from "./diag";

/** Playing with no internet, or none good enough: the server's own game runs on this phone (public/offline/worker.js,
 * server/bridge/local.py), and the table it plays is kept here until the server can take it back.
 *
 * - While you play the bots on the server, the server sends this phone a copy of the table after every change (a
 *   "carry" message, kept as CARRY). If the server stops answering, the table carries on here from that copy.
 * - With no internet at all, Play with bots starts a table here.
 * - Finished boards wait here (BOARDS) until they can go to your account, for My stats and the review.
 * - Once the server answers again, the table goes back to it at the end of the board (unless this device is set to
 *   play the bots here). */

const TABLE = "bridge-offline-table"; // the table being played here: {snap (JSON text), room}
const CARRY = "bridge-carry"; // the server table's latest copy: {room, snap (JSON text)}
const BOARDS = "bridge-offline-boards"; // finished boards for your account: [{user, rec}]
const DROPS = "bridge-offline-drops"; // boards Undo took back after they went to your account
const READY = "bridge-offline-ready"; // the version whose engine files are all on this phone
const SPEED = "bridge-speed"; // the latest speed check: {at (ms), here, server (seconds), power}


interface Kept {
  snap: string;
  room: string;
}

function read<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

function write(key: string, value: unknown) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* full or private mode: the game goes on, it just won't be kept */
  }
}

/** This browser can run the engine: a worker, WebAssembly, and somewhere to keep the files. */
export function offlineSupported(): boolean {
  return typeof Worker !== "undefined" && typeof WebAssembly !== "undefined" && "serviceWorker" in navigator;
}

/** Every file the engine needs is on this phone, so it can start with no internet. */
export function offlineReady(): boolean {
  return offlineSupported() && read<string | null>(READY, null) === VERSION;
}

/** Bot tables play on this device, not the server: chosen by the app, never by a switch. Yes once a speed check has
 * found this device as fast as the server or faster (SLOWER). A new device plays on the server until its first
 * check (checkSpeedSoon, as the app opens), so a slow one never has a slow first game. The check runs again when the
 * charger goes in or out, so a laptop that slows down on battery moves its bots to the server from the next board. A slow device plays here too when the server is
 * nearly full (POST /api/rooms answers `play_here`, and Lobby.tsx falls back), and with no internet. */
export function botsHere(): boolean {
  const s = read<Speed | null>(SPEED, null);
  return !!s && s.here > 0 && s.server > 0 && s.here / s.server <= SLOWER;
}

const key = (r: any) => `${r.finished_at}-${r.room}-${r.board}`;

// --- getting the files onto the phone ---------------------------------------------------------------------------
// Two caches, which the service worker (public/sw.js) answers from when there's no internet: the app itself (its page
// and the files it loads, refreshed with each version), and the engine (Pyodide, kept until Pyodide is updated, and
// the game, about 260 KB, again with each version). update.ts's Reload keeps the engine's.
export const APP_CACHE = "bridge-app";
export const ENGINE_CACHE = "bridge-engine";
const FILES = ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"];
const pyodideUrl = (f: string) => `/offline/pyodide/${__PYODIDE__}/${f}`;
const engineUrl = () => `/offline/engine.zip?v=${encodeURIComponent(VERSION)}`;
const path = (u: string) => {
  const url = new URL(u, location.href);
  return url.pathname + url.search;
};
let preparing: Promise<boolean> | null = null;
// how far the first download has got, 0 to 1, for the menu's switch (weighted by each file's rough size)
const WEIGHT: Record<string, number> = { "pyodide.asm.wasm": 9, "python_stdlib.zip": 2.4, "pyodide.asm.js": 1.2 };
const progress = new Set<(done: number) => void>();
export function onOfflineProgress(fn: (done: number) => void): () => void {
  progress.add(fn);
  return () => progress.delete(fn);
}

/** Puts what the app needs with no internet on this phone (about 12 MB the first time, then a few hundred KB with each
 * new version), so it's there before the internet goes. */
export function prepareOffline(): Promise<boolean> {
  if (!offlineSupported() || typeof caches === "undefined") return Promise.resolve(false);
  if (offlineReady()) return Promise.resolve(true);
  preparing ??= (async () => {
    try {
      await navigator.serviceWorker.register("/sw.js");
      const engine = await caches.open(ENGINE_CACHE);
      const wanted = [...FILES.map(pyodideUrl), engineUrl()];
      const weight = (url: string) => WEIGHT[url.split("/").pop()!] ?? 0.3;
      const total = wanted.reduce((a, u) => a + weight(u), 0) + 1; // + 1 for the app's own files
      let done = 0;
      const tell = () => progress.forEach((fn) => fn(Math.min(1, done / total)));
      for (const url of wanted) {
        done += weight(url);
        if (await engine.match(url)) continue;
        const res = await fetch(url, { cache: "no-store" });
        if (!res.ok) throw new Error(url);
        await engine.put(url, res);
        tell();
      }
      for (const req of await engine.keys()) if (!wanted.includes(path(req.url))) await engine.delete(req);
      // the app: this page and the files it loaded, and the lists the table menu shows
      const app = await caches.open(APP_CACHE);
      await import("./components/WifiPair"); // loaded only when it's used, so load it now to keep it
      const loaded = [...document.querySelectorAll("script[src], link[rel=stylesheet], link[rel=modulepreload]")].map(
        (el) => (el as HTMLScriptElement).src || (el as HTMLLinkElement).href,
      );
      const own = [...loaded, ...performance.getEntriesByType("resource").map((e) => e.name)]
        .filter((u) => u && new URL(u).origin === location.origin && (new URL(u).pathname.startsWith("/assets/") || loaded.includes(u)))
        .map(path)
        .filter((u, i, all) => all.indexOf(u) === i);
      const page = ["/", "/manifest.webmanifest", "/icon.svg", "/icon-192.png", "/apple-touch-icon.png", "/offline/worker.js",
        "/api/conventions", "/api/lessons", ...own];
      for (const url of page) {
        const res = await fetch(url, { cache: "no-store" });
        if (!res.ok) throw new Error(url);
        await app.put(url, res);
      }
      for (const req of await app.keys()) if (path(req.url).startsWith("/assets/") && !own.includes(path(req.url))) await app.delete(req);
      write(READY, VERSION);
      done = total;
      tell();
      return true;
    } catch {
      return false;
    } finally {
      preparing = null;
    }
  })();
  return preparing;
}

// --- the engine -------------------------------------------------------------------------------------------------
type Msg = { op: string; [k: string]: any };

class Engine {
  game: Worker;
  helper: Worker | null = null;
  booted: Promise<void>;
  started: Promise<void> | null = null;
  room: string | null = null; // the table it's playing
  dropped = false; // let go (dropEngine): anything it said just before, still on its way, is no longer wanted
  sockets = new Map<number, { hear: (text: string) => void }>();
  next = 1;

  constructor() {
    this.game = new Worker("/offline/worker.js");
    const channel = new MessageChannel();
    const boots: Promise<unknown>[] = [this.ask(this.game, { op: "boot", version: VERSION, pyodide: __PYODIDE__, role: "game", port: channel.port1 }, "booted", [channel.port1])];
    // the helper works out hints and the review's odds ahead of time; a phone short of memory plays without it
    const memory = (navigator as { deviceMemory?: number }).deviceMemory;
    if (!memory || memory >= 2) {
      this.helper = new Worker("/offline/worker.js");
      boots.push(this.ask(this.helper, { op: "boot", version: VERSION, pyodide: __PYODIDE__, role: "helper", port: channel.port2 }, "booted", [channel.port2]).catch(() => {
        this.helper?.terminate();
        this.helper = null;
      }));
    }
    this.game.addEventListener("message", (ev) => this.heard(ev.data as Msg));
    // for a feedback report: when each copy last said anything, and anything that went wrong
    this.game.addEventListener("message", (ev) => {
      this.heardAt.game = Date.now();
      if ((ev.data as Msg).op === "error") noteError("game engine", (ev.data as Msg).message);
    });
    this.game.addEventListener("error", (e) => noteError("game engine", e.message || "stopped"));
    this.helper?.addEventListener("message", (ev) => {
      this.heardAt.helper = Date.now();
      const m = ev.data as Msg;
      if (m.op === "fault" || m.op === "error") noteError("background engine", m.message);
    });
    this.helper?.addEventListener("error", (e) => noteError("background engine", e.message || "stopped"));
    this.booted = Promise.all(boots).then(() => undefined);
    this.booted.then(() => (this.ready = Date.now()), (e) => noteError("engine start", (e as Error).message));
  }

  heardAt = { game: 0, helper: 0 };
  ready = 0; // when it finished starting
  readonly made = Date.now();
  readonly version = VERSION; // the engine.zip it asked for

  /** Whether `w` answers a ping within a second and a half: Python busy with a long job (or stopped) doesn't. */
  ping(w: Worker): Promise<boolean> {
    const id = this.next++;
    return new Promise((resolve) => {
      const done = (yes: boolean) => {
        w.removeEventListener("message", on);
        clearTimeout(timer);
        resolve(yes);
      };
      const on = (ev: MessageEvent) => (ev.data as Msg).op === "pong" && (ev.data as Msg).id === id && done(true);
      const timer = window.setTimeout(() => done(false), 1500);
      w.addEventListener("message", on);
      w.postMessage({ op: "ping", id });
    });
  }

  private ask(w: Worker, m: Msg, answer: string, transfer: Transferable[] = []): Promise<Msg> {
    return new Promise((resolve, reject) => {
      const on = (ev: MessageEvent) => {
        const r = ev.data as Msg;
        if (r.op === answer || r.op === "error") {
          w.removeEventListener("message", on);
          if (r.op === "error") reject(new Error(r.message));
          else resolve(r);
        }
      };
      w.addEventListener("message", on);
      w.addEventListener("error", (e) => reject(new Error(e.message || "the engine didn't start")), { once: true });
      w.postMessage(m, transfer);
    });
  }

  private heard(m: Msg) {
    if (this.dropped) return; // a last copy of a table just quit mustn't bring it back to Your tables
    if (m.op === "post") {
      if (m.conn === 0) {
        const said = JSON.parse(m.text);
        if (said.type === "fault") noteError("game engine", said.message); // a hint that failed, say (bridge/local.py)
        else kept(said);
      }
      else this.sockets.get(m.conn)?.hear(m.text);
    } else if (m.op === "fault") {
      console.warn("offline engine:", m.message);
      noteError("game engine", m.message);
    }
  }

  /** Plays `room`: carries on with the copy kept on this phone, or starts a new table. Once only (see engineFor). */
  table(room: string, fresh?: { settings: object; practice?: string }): Promise<void> {
    if (this.started) return this.started;
    this.room = room;
    const keptTable = read<Kept | null>(TABLE, null);
    const snapshot = !fresh && keptTable?.room === room ? keptTable.snap : null;
    this.started = this.booted.then(() =>
      this.ask(this.game, { op: "start", snapshot, code: room, settings: fresh?.settings ?? {}, practice: fresh?.practice }, "started").then(() => undefined),
    );
    void this.started.then(() => window.setTimeout(() => void checkSpeed(this), 3000), () => {});
    void this.started.then(() => window.setTimeout(() => void selfCheck(this), 8000), () => {});
    return this.started;
  }

  /** The background engine's self-check (bridge/local.py LocalHost.self_check), as {ok, where, why, seconds}. */
  check(): Promise<{ ok: boolean; where?: string; why?: string; seconds?: number }> {
    const id = this.next++;
    return new Promise((resolve) => {
      const on = (ev: MessageEvent) => {
        const r = ev.data as Msg;
        if (r.op !== "check" || r.id !== id) return;
        this.game.removeEventListener("message", on);
        try {
          resolve(JSON.parse(r.text));
        } catch {
          resolve({ ok: false, why: "unreadable answer" });
        }
      };
      this.game.addEventListener("message", on);
      this.game.postMessage({ op: "check", id });
    });
  }

  /** Waits until the copy that runs the speed check (bench) isn't busy, say with a hint, so the check never holds one
   * up. Python busy with a job doesn't answer a ping. False if it stays busy for two minutes: the check waits for the
   * next table. */
  async idle(): Promise<boolean> {
    const w = this.helper ?? this.game;
    for (let i = 0; i < 12; i++) {
      if (this.dropped) return false;
      if (await this.ping(w)) return true;
      await new Promise((r) => window.setTimeout(r, 10000));
    }
    return false;
  }

  /** Seconds this device takes over the speed check (server/bridge/game/speed.py), on the helper when there is one,
   * so the game doesn't wait. */
  bench(): Promise<number> {
    return this.ask(this.helper ?? this.game, { op: "bench" }, "bench").then((r) => Number(r.seconds));
  }

  /** A job from the server at a table there: this player's own hint, card odds layouts or second table
   * (server/bridge/game/offload.py), worked out on the helper when there is one. Answers JSON text. */
  working = new Map<number, number>(); // jobs from the server not answered yet: when each came

  work(job: string): Promise<string> {
    const id = this.next++;
    const w = this.helper ?? this.game;
    this.working.set(id, Date.now());
    return this.booted.then(() => new Promise((resolve) => {
      const on = (ev: MessageEvent) => {
        const r = ev.data as Msg;
        if (r.op !== "work" || r.id !== id) return;
        w.removeEventListener("message", on);
        this.working.delete(id);
        resolve(r.text);
      };
      w.addEventListener("message", on);
      w.postMessage({ op: "work", id, job });
    }));
  }

  /** Feedback about this table: the board report the server would add to the note (bridge/local.py LocalHost.report). */
  report(about: object): Promise<Record<string, unknown>> {
    const id = this.next++;
    return new Promise((resolve, reject) => {
      const on = (ev: MessageEvent) => {
        const r = ev.data as Msg;
        if (r.op !== "report" || r.id !== id) return;
        this.game.removeEventListener("message", on);
        const out = JSON.parse(r.text);
        if (out.error) reject(new Error(out.error));
        else resolve(out.about);
      };
      this.game.addEventListener("message", on);
      this.game.postMessage({ op: "report", id, text: JSON.stringify(about) });
    });
  }

  open(sock: { hear: (text: string) => void }) {
    const conn = this.next++;
    this.sockets.set(conn, sock);
    return conn;
  }

  send(conn: number, text: string) {
    this.game.postMessage({ op: "msg", conn, text });
  }

  close(conn: number) {
    this.sockets.delete(conn);
    this.game.postMessage({ op: "close", conn });
  }
}

// --- is the server faster? ------------------------------------------------------------------------------------
// Each time the app opens (App.tsx), and at a table (on this device: Engine.table, or on the server: checkSpeedSoon)
// when the last check is more than STALE old, this device and the server each time the same piece of bot thinking. The server times its share live, alongside every other table's bots, so a busy
// server is slower. If this device takes more than SLOWER times as long, the server plays the bots (botsHere), and
// tables move between the two between boards (App.tsx). A laptop can think twice as fast plugged in as on battery, so
// where the browser says (Chrome and Edge, not Safari or Firefox), the check also runs again when the charger goes in
// or out (onChargerChange). The device's share runs when its engine isn't busy, and never holds up the game.
export const SLOWER = 1; // slower at all: the server (it was 1.25 until 2.94)
const STALE = 60 * 60_000; // an iPad or a laptop tab can stay open for days, and Safari never says when the charger changes
interface Speed {
  at: number; // when, ms
  here: number;
  server: number;
  power?: "charger" | "battery"; // where the browser says
}
let checking: Promise<boolean> | null = null; // the check running now
const slowWatchers = new Set<() => void>();
const due = () => {
  const at = read<Partial<Speed> | null>(SPEED, null)?.at; // an older check, kept by month, has none
  return !at || Date.now() - at >= STALE;
};

/** Runs the check if the last one is more than STALE old, or `again` (the app opening, Check again, or the charger
 * going in or out).
 * True when a result is kept. A check already running is waited for rather than run twice. */
function checkSpeed(e: Engine, again = false): Promise<boolean> {
  if (checking) return checking;
  if (!navigator.onLine || (!again && !due())) return Promise.resolve(false);
  checking = (async () => {
    try {
      if (document.hidden) return retryWhenSeen(); // a phone asleep or another app in front: its clock runs, the engine doesn't
      if (!(await e.idle())) return false; // busy all along: try again next time
      const server = fetch("/api/speed", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null));
      const before = hides;
      let here = await e.bench();
      // a much slower time than last check's is more likely a pause (a call coming in, say) than a slower device: once more
      const last = read<Partial<Speed> | null>(SPEED, null);
      if (last?.here && here > 3 * last.here && hides === before && !document.hidden) here = Math.min(here, await e.bench());
      if (hides !== before || document.hidden) return retryWhenSeen(); // put away part way: the time counts the sleep too
      const s = await server;
      if (!s || s.version !== VERSION || !(s.seconds > 0) || !(here > 0)) return false; // try again next time
      write(SPEED, { at: Date.now(), here, server: s.seconds, power: await power() } satisfies Speed);
      slowWatchers.forEach((fn) => fn());
      return true;
    } catch {
      return false; // no answer: try again next time
    } finally {
      checking = null;
    }
  })();
  return checking;
}

// The app put away (phone locked, another app in front): the engine stops, but the clock it times itself with goes on,
// so a check that spans it would come out many times too slow ("0× the server's speed"). Such a check is dropped, and
// runs again once the app is back in front.
let hides = 0;
let retrying = false;
if (typeof document !== "undefined") document.addEventListener("visibilitychange", () => document.hidden && hides++);
function retryWhenSeen(): false {
  if (!retrying) {
    retrying = true;
    const back = () => {
      if (document.hidden) return;
      document.removeEventListener("visibilitychange", back);
      retrying = false;
      window.setTimeout(() => checkSpeedSoon(true), 2000);
    };
    document.addEventListener("visibilitychange", back);
  }
  return false;
}

// --- the charger ------------------------------------------------------------------------------------------------
type Battery = EventTarget & { charging: boolean };
let battery: Promise<Battery | null> | null = null;
const theBattery = () =>
  (battery ??= (navigator as { getBattery?: () => Promise<Battery> }).getBattery?.().catch(() => null) ?? Promise.resolve(null));
const power = async (): Promise<Speed["power"]> => {
  const b = await theBattery();
  return b ? (b.charging ? "charger" : "battery") : undefined;
};

/** Calls `fn` a little after a charger goes in or out (where the browser says), once the device has settled into its
 * new speed and a wobbly plug has stopped wobbling. Returns a function that stops it. */
export function onChargerChange(fn: () => void): () => void {
  let timer = 0;
  let b: Battery | null = null;
  let stopped = false;
  const changed = () => {
    clearTimeout(timer);
    timer = window.setTimeout(fn, 10000);
  };
  void theBattery().then((got) => {
    if (stopped || !got) return;
    b = got;
    b.addEventListener("chargingchange", changed);
  });
  return () => {
    stopped = true;
    clearTimeout(timer);
    b?.removeEventListener("chargingchange", changed);
  };
}

/** How fast this device is next to the server on its latest speed check (2 = twice as fast), for the account menu's
 * Bots and hints note; null before the first check. */
export function speedVsServer(): number | null {
  const s = read<Speed | null>(SPEED, null);
  return s && s.here > 0 && s.server > 0 ? s.server / s.here : null;
}

/** As the app opens and when the charger goes in or out (`again`), and at a table on the server when the last check
 * is more than STALE old:
 * get the engine ready in the background if it isn't, and run the check, so the device learns whether to play its bots itself from the next
 * board on. */
export function checkSpeedSoon(again = false) {
  if (checking || !offlineSupported() || !navigator.onLine || (!again && !due())) return;
  void prepareOffline().then((ok) => {
    if (!ok) return;
    const e = theEngine();
    return e.booted.then(() => checkSpeed(e, again)).then(() => {
      if (!botsHere() && engine === e && !e.started) dropEngine(); // a slow device: free its memory for the game
    });
  }, () => {});
}

/** The menu's Check again: a new check right away, however recent the last one. Uses the
 * table's engine when one is playing here, or starts one for the check and lets it go after, as checkSpeedSoon does.
 * True when a new result is kept. */
export async function checkSpeedNow(): Promise<boolean> {
  if (checking) return checking;
  if (!navigator.onLine || !(await prepareOffline().catch(() => false))) return false;
  const e = theEngine();
  try {
    await e.booted;
    return await checkSpeed(e, true);
  } catch {
    return false;
  } finally {
    if (!botsHere() && engine === e && !e.started) dropEngine();
  }
}

/** This device works out its player's own hints, card odds and second table at tables on the server: it plays its
 * bots itself (it's as fast as the server or faster) and the engine's files are here. */
export function helpsServer(): boolean {
  return botsHere() && offlineReady();
}

/** Do one job for the server (see Engine.work); with the engine started first if it isn't yet. */
export function deviceWork(job: string): Promise<string> {
  return theEngine().work(job);
}

export function onSpeedChecked(fn: () => void): () => void {
  slowWatchers.add(fn);
  return () => void slowWatchers.delete(fn);
}

let engine: Engine | null = null;

/** For a feedback report (diag.ts): this device's speed against the server, and how its two engine copies are doing. */
const CHECKED = "bridge-helper-check"; // the background engine's self-check: the version it last ran for, and how it went

type Checked = { version: string; ok: boolean; where?: string; why?: string; seconds?: number; at: number };

/** Once per version on each device, a few seconds after a table opens here: does work meant for the background
 * engine really run there? If not, the app says so on its own (report.ts), since hints could then be lost. */
async function selfCheck(e: Engine) {
  if (!e.helper || read<Checked | null>(CHECKED, null)?.version === VERSION) return;
  const r = await e.check();
  write(CHECKED, { ...r, version: VERSION, at: Date.now() } satisfies Checked);
  if (!r.ok) noteProblem(`the background engine's self-check failed (${r.why ?? r.where ?? "no answer"})`);
}

export async function engineStatus(): Promise<Record<string, string>> {
  const out: Record<string, string> = {};
  const s = read<Partial<Speed> | null>(SPEED, null);
  out.speed = s?.here && s.server
    ? `${(s.server / s.here).toFixed(2)}× the server (${s.at ? ago(s.at) : "an older check"}${s.power ? `, on ${s.power}` : ""})`
    : "not checked yet";
  const e = engine;
  if (!e) {
    out.engine = "not started";
    return out;
  }
  const [game, helper] = await Promise.all([e.ping(e.game), e.helper ? e.ping(e.helper) : Promise.resolve(null)]);
  const say = (answers: boolean | null, heard: number) =>
    answers === null ? "none" : `${answers ? "answers" : "no answer (busy or stopped)"}, last heard ${ago(heard)}`;
  out.engine = `version ${e.version}, ${e.ready ? `started ${ago(e.ready)}` : `starting for ${ago(e.made).replace(" ago", "")}`}` +
    (e.room ? `, table ${e.room.slice(0, 8)}` : "");
  out.game = say(game, e.heardAt.game);
  out.background = say(helper, e.heardAt.helper);
  const c = read<Checked | null>(CHECKED, null);
  if (c) out.self_check = `${c.ok ? "passed" : `failed: ${c.why ?? c.where ?? "?"}`} on ${c.version}, ${c.seconds ?? "?"} s`;
  if (e.working.size) out.jobs = `${e.working.size} from the server, oldest ${ago(Math.min(...e.working.values()))}`;
  return out;
}
const theEngine = () => (engine ??= new Engine());
function dropEngine() {
  if (engine) engine.dropped = true;
  engine?.game.terminate();
  engine?.helper?.terminate();
  engine = null;
}

/** The engine for `room`: one engine plays one table, so another table (or a new one) gets fresh workers. */
function engineFor(room: string, fresh?: object): Engine {
  if (engine?.started && (engine.room !== room || fresh)) dropEngine();
  return theEngine();
}

/** Done with the table on this phone: a fresh engine gets ready for the next one. */
export function retireEngine() {
  if (!engine?.started) return;
  dropEngine();
  warmEngine();
}

let quitDone: Promise<unknown> = Promise.resolve();

/** A table being quit (App.tsx quit): Your tables asks the server for its list once that's through, or the list can
 * come back with the table still on it. */
export function quitting(p: Promise<unknown>) {
  quitDone = p.catch(() => {});
}

export const afterQuit = () => quitDone;

/** Start the engine early (it takes a few seconds), e.g. when the server stops answering. */
export function warmEngine() {
  if (offlineReady()) theEngine();
}

/** What the game hands back after every change: the table to keep, boards for your account, settings to remember. */
let boardsKept: (() => void) | null = null;
/** App.tsx sends finished boards to your account as soon as there are some (when there's internet). */
export function onBoardsKept(fn: (() => void) | null) {
  boardsKept = fn;
}

let parking: ((snap: object) => void) | null = null;
/** App.tsx sends each copy of the table to your account on the server, so your other devices can carry on with it. */
export function parkWith(fn: ((snap: object) => void) | null) {
  parking = fn;
}

// the table here that another device carried on with (by when it was started, as one started here is always "HOME"):
// a last copy of it from the engine as this phone lets it go doesn't keep it here, or Your tables would list it twice
let given: number | null = null;

function kept(m: { type: string; snap: object; boards?: { user: string | null; rec: any }[]; drop?: { user: string | null; rec: any }[]; chose?: object[] }) {
  const snap = m.snap as { code: string; created?: number };
  const gone = given !== null && snap.created === given;
  if (!gone) write(TABLE, { snap: JSON.stringify(m.snap), room: snap.code } satisfies Kept);
  if (!gone) parking?.(m.snap);
  let boards = read<{ user: string | null; rec: any }[]>(BOARDS, []);
  // a board's record comes again once its review is complete: the newer one replaces it
  for (const b of m.boards ?? []) {
    // a partner's board on this phone's Wi-Fi table goes to their phone (wifi.ts)
    if (b.user && !forward?.(b.user, b.rec)) boards = [...boards.filter((x) => key(x.rec) !== key(b.rec)), b];
  }
  const drops = read<{ user: string; rec: any }[]>(DROPS, []);
  for (const d of m.drop ?? []) {
    const queued = boards.some((x) => key(x.rec) === key(d.rec));
    boards = boards.filter((x) => key(x.rec) !== key(d.rec));
    if (!queued && d.user) drops.push({ user: d.user, rec: d.rec });
  }
  write(BOARDS, boards);
  write(DROPS, drops);
  if (m.boards?.length || m.drop?.length) boardsKept?.();
  if (m.chose?.length) {
    try {
      const prefs = JSON.parse(localStorage.getItem("bridge-prefs") || "{}");
      prefs.table = Object.assign(prefs.table || {}, ...m.chose);
      localStorage.setItem("bridge-prefs", JSON.stringify(prefs));
    } catch {
      /* not remembered: fine */
    }
  }
}

/** A WebSocket to the table on this phone: the app's table code (connection.ts) uses it just as it uses the server's. */
export class LocalSocket {
  static readonly OPEN = 1;
  readyState = 0;
  onopen: (() => void) | null = null;
  onmessage: ((ev: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  private conn = 0;
  private engine: Engine;

  constructor(room: string, fresh?: { settings: object; practice?: string }) {
    const e = engineFor(room, fresh);
    this.engine = e;
    e.table(room, fresh).then(
      () => {
        if (this.readyState === 3) return;
        this.conn = e.open(this);
        this.readyState = 1;
        this.onopen?.();
      },
      (err) => {
        console.warn("offline engine:", String(err?.message || err));
        dropEngine(); // the next table here starts it afresh
        if (this.readyState === 3) return;
        this.readyState = 1;
        this.onmessage?.({ data: JSON.stringify({ type: "error", fatal: true, message: `The game couldn't start on this ${deviceName() || "device"}` }) });
        this.readyState = 3;
      },
    );
  }

  hear(text: string) {
    if (this.readyState === 1) this.onmessage?.({ data: text });
  }

  send(text: string) {
    if (this.readyState === 1) this.engine.send(this.conn, text);
  }

  close() {
    if (this.readyState === 1) this.engine.close(this.conn);
    this.readyState = 3;
  }
}

/** Someone else at this phone's table, joined over the Wi-Fi (wifi.ts): `send` passes on what their phone says, and
 * `hear` what the table says to them. */
export interface Link {
  send: (text: string) => void;
  hear: (text: string) => void;
  close: () => void;
}

export function hostLink(toPartner: (text: string) => void): Link {
  const e = theEngine();
  const conn = e.open({ hear: toPartner });
  return { send: (text) => e.send(conn, text), hear: toPartner, close: () => e.close(conn) };
}

let forward: ((user: string, rec: unknown) => boolean) | null = null;
export function forwardBoards(fn: (user: string, rec: unknown) => boolean) {
  forward = fn;
}

/** A board played at a table on another phone, for your account: it waits here like the boards played on this one. */
export function keepBoard(user: string, rec: any) {
  write(BOARDS, [...read<{ user: string | null; rec: any }[]>(BOARDS, []).filter((x) => key(x.rec) !== key(rec)), { user, rec }]);
}

/** The board report for feedback about `room`, when that table is played on this phone (the server has no copy of
 * it); null when it's a table on the server. */
export function localReport(room: unknown, about: object): Promise<Record<string, unknown>> | null {
  return engine?.started && engine.room === room ? engine.report(about) : null;
}

/** Whether this phone is playing a table now, so a partner can join it. */
export function hostingTable(): boolean {
  return !!engine?.started;
}

// --- the server's copy -------------------------------------------------------------------------------------------
export function keepCarry(room: string, snap: object) {
  write(CARRY, { room, snap: JSON.stringify(snap) } satisfies Kept);
}

export function forgetCarry() {
  write(CARRY, null);
}

/** The server stopped answering at this table: there's a copy here to carry on from. */
export function canCarryOn(room: string): boolean {
  return offlineReady() && read<Kept | null>(CARRY, null)?.room === room;
}

/** Carry on with the server's last copy of `room` on this phone. */
export function carryOn(room: string) {
  const c = read<Kept | null>(CARRY, null);
  if (c?.room === room) write(TABLE, c);
}

/** A table being played on this phone, to go back to. */
export function keptTable(): string | null {
  return read<Kept | null>(TABLE, null)?.room ?? null;
}

export function forgetTable() {
  write(TABLE, null);
}

/** The table kept on this phone, as a line of the home screen's Your tables (the server's Rooms.tables_of, brief),
 * and its seat's token, to quit it with. */
export function keptBrief(user?: string | null): (TableBrief & { token?: string }) | null {
  const kept = read<Kept | null>(TABLE, null);
  if (!kept) return null;
  try {
    const snap = JSON.parse(kept.snap);
    const seats = Object.keys(snap.players ?? {});
    const seat = seats.find((s) => user && snap.players[s].user === user) ?? seats[0];
    const me = seat ? snap.players[seat] : null;
    const mine = seat === "N" || seat === "S" ? "NS" : "EW";
    const lines: { side: string; points: number }[] = snap.rubber?.lines ?? [];
    const rubber = snap.settings?.scoring === "rubber";
    const sum = (ours: boolean) => lines.filter((l) => (l.side === mine) === ours).reduce((a, l) => a + l.points, 0);
    return {
      room: kept.room, seat: seat ?? "S", board: snap.board_no ?? 0, people: [], here: [],
      we: rubber ? sum(true) : null, they: rubber ? sum(false) : null,
      last: me?.last || snap.saved || 0, lesson: snap.settings?.practice ?? null, local: true, token: me?.token,
    };
  } catch {
    return { room: kept.room, seat: "S", board: 0, people: [], here: [], we: null, they: null, last: 0, lesson: null, local: true };
  }
}

// --- back to the server -------------------------------------------------------------------------------------------
/** The server answers. */
export async function serverAnswers(): Promise<boolean> {
  try {
    const ctl = new AbortController();
    const t = window.setTimeout(() => ctl.abort(), 4000);
    const res = await fetch("/api/version", { cache: "no-store", signal: ctl.signal });
    clearTimeout(t);
    return res.ok;
  } catch {
    return false;
  }
}

/** Sends boards played here to your account. Returns how many went. */
export async function sendBoards(token: string | null, userId: string | null): Promise<number> {
  if (!token || !userId) return 0;
  const boards = read<{ user: string | null; rec: any }[]>(BOARDS, []).filter((b) => b.user === userId);
  const drops = read<{ user: string; rec: any }[]>(DROPS, []).filter((b) => b.user === userId);
  if (!boards.length && !drops.length) return 0;
  let sent = 0;
  const headers = { "Content-Type": "application/json", Authorization: `Bearer ${token}` };
  for (const b of boards) {
    const res = await fetch("/api/me/offline-boards", { method: "POST", headers, body: JSON.stringify({ boards: [b.rec] }) });
    // a board the server can't read never holds up the others; it's tried again for a week, then let go
    if (res.status === 400 && Date.now() / 1000 - (Number(b.rec?.finished_at) || 0) < 7 * 86400) continue;
    if (!res.ok && res.status !== 400) break;
    if (res.ok) sent++;
    write(BOARDS, read<{ user: string | null; rec: any }[]>(BOARDS, []).filter((x) => key(x.rec) !== key(b.rec)));
  }
  if (drops.length) {
    const res = await fetch("/api/me/offline-boards", { method: "POST", headers, body: JSON.stringify({ drop: drops.map((d) => d.rec) }) });
    if (res.ok) write(DROPS, read<{ user: string; rec: any }[]>(DROPS, []).filter((d) => d.user !== userId));
  }
  return sent;
}

/** Sends this phone's table to your account on the server (Rooms.park). Returns the table's code there once another
 * of your devices has carried on with it. */
export async function parkTable(snap: object, seat: string, auth: string): Promise<{ taken?: string; closed?: string }> {
  const res = await fetch("/api/me/parked", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${auth}` },
    body: JSON.stringify({ snap, token: seat, device: deviceId() }), // two devices at once meet at one table (Rooms.park)
  });
  if (!res.ok) return {};
  const body = await res.json().catch(() => ({}));
  if (body.taken || body.closed) { // gone to another device, or closed on the Admin page
    write(TABLE, null);
    given = (snap as { created?: number }).created ?? null;
  }
  return body;
}

/** Where to ask whether the Admin page closed a table: by its code, and by this phone's seat at it (the copy here
 * can have another code than the server's, "HOME" for one started here). */
export function closedUrl(room: string, seat?: string | null): string {
  return `/api/rooms/${encodeURIComponent(room)}/closed` + (seat ? `?seat=${encodeURIComponent(seat)}` : "");
}

/** Whether the Admin page closed the table `room` played here (asked with this phone's seat at it). */
export async function tableClosed(room: string, seat?: string | null): Promise<boolean> {
  const kept = read<Kept | null>(TABLE, null);
  const res = await fetch(closedUrl(room, seat || (kept?.room === room ? keptSeat(kept) : null)));
  return res.ok && !!(await res.json()).closed;
}

function keptSeat(kept: Kept): string | null {
  try {
    const players = (JSON.parse(kept.snap) as { players?: Record<string, { token?: string }> }).players ?? {};
    return Object.values(players).find((p) => p.token)?.token ?? null;
  } catch {
    return null;
  }
}

/** The Admin page closed this table: a copy of it here is let go. */
export class TableClosed extends Error {}

/** Whether the Admin page closed the table kept here (it's let go if so). False when the server can't be asked. */
export async function keptTableClosed(): Promise<boolean> {
  const kept = read<Kept | null>(TABLE, null);
  const room = kept?.room;
  if (!room) return false;
  try {
    const res = await fetch(closedUrl(room, keptSeat(kept)));
    if (!res.ok || !(await res.json()).closed) return false;
  } catch {
    return false;
  }
  if (keptTable() === room) write(TABLE, null);
  return true;
}

/** The table played here goes back to the server. Returns its code there. */
export async function carryBack(token: string, auth: string | null): Promise<string> {
  const t = read<Kept | null>(TABLE, null);
  if (!t) throw new Error("no table to send back");
  const res = await fetch("/api/rooms/carry", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(auth ? { Authorization: `Bearer ${auth}` } : {}) },
    body: JSON.stringify({ snap: JSON.parse(t.snap), token, here: true }), // kept here while the server is nearly full
  });
  const body = await res.json().catch(() => ({}));
  if (res.status === 410) {
    write(TABLE, null);
    throw new TableClosed(body.detail || "This table was closed");
  }
  if (!res.ok) throw new Error(body.detail || "The server didn't take the table back");
  write(TABLE, null);
  return body.code as string;
}
