import { api, loadToken } from "./account";
import { VERSION } from "./version";
import { engineStatus, localReport } from "./offline";
import { deviceName } from "./connection";
import { diag, diagLines } from "./diag";

const within = <T,>(p: Promise<T>, ms: number): Promise<T | null> =>
  Promise.race([p, new Promise<null>((r) => window.setTimeout(() => r(null), ms))]);

/** Sends feedback: the player's words, what it's about (a board, call or card at a table) and a few details about the
 * app on this device (diag.ts; the Privacy note says so). A table played on this device has no copy on the server,
 * so the device sends the board along; if its engine doesn't answer in a few seconds, it goes without. */
export async function sendFeedback(text: string, about?: Record<string, unknown>) {
  const what = about && (Object.values(about)[0] as { room?: unknown } | undefined);
  const local = what ? localReport(what.room, about!) : null;
  const report = local ? await within(local, 5000) : null;
  const sent = local ? (report ? { report } : {}) : about;
  const device = diagLines({ device: deviceName() || "unknown", ...((await within(engineStatus(), 3000).catch(() => null)) ?? {}) });
  await api("/api/feedback", { text, version: VERSION, ...sent, device }, loadToken());
}

const AUTO = "bridge-auto-report"; // today's problems on this device: how often each happened, and which were sent
const AUTO_CAP = 10; // reports sent on their own per device per day, whatever the kinds

type Day = { day: string; seen: Record<string, number>; sent: string[] };

const problems = (day: Day) => Object.entries(day.seen).map(([k, n]) => `${k} ×${n}`).join(" | ");

try {
  // Feedback written later today, after a reload, still says what went wrong earlier.
  const kept = JSON.parse(localStorage.getItem(AUTO) || "null") as Day | null;
  if (kept && kept.day === new Date().toDateString() && kept.seen) diag.problems = problems(kept);
} catch {
  /* no storage: nothing to carry over */
}

/** Something went wrong (a hint that never came back, an engine error): report it without being asked, only when
 * signed in. Each kind of problem is sent once a day, and no more than AUTO_CAP in all, since a problem that breaks
 * once tends to break over and over; each report counts how often today's problems happened so far. Marked as
 * automatic, so it reads apart from what players write. */
export function autoReport(what: string, about?: Record<string, unknown>) {
  if (!loadToken()) return;
  const today = new Date().toDateString();
  const kind = what.slice(0, 120);
  let day: Day;
  try {
    const kept = JSON.parse(localStorage.getItem(AUTO) || "null") as Day | null;
    day = kept && kept.day === today && kept.seen && Array.isArray(kept.sent) ? kept : { day: today, seen: {}, sent: [] };
    day.seen[kind] = (day.seen[kind] || 0) + 1;
    const send = !day.sent.includes(kind) && day.sent.length < AUTO_CAP;
    if (send) day.sent.push(kind);
    localStorage.setItem(AUTO, JSON.stringify(day));
    if (!send) return;
  } catch {
    return;
  }
  diag.problems = problems(day);
  void sendFeedback(`Automatic error report: ${what}`, about).catch(() => {});
}

diag.onFault = (line) => autoReport(`the game engine on this device failed (${line})`);
diag.onProblem = (what) => autoReport(what);
