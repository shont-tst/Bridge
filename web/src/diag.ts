/** What this device was doing, sent along with feedback (components/Feedback.tsx) so a report of something going
 * wrong says where: the server shows it under Device in the GitHub issue (server/bridge/feedback.py clean_device).
 * Nothing personal: the kind of device, its speed, where the game runs, the engine's state, errors and the connection. */

export const diag = {
  where: "", // where the table runs, set when the app connects (connection.ts)
  lastServer: 0, // when the server last said anything (ms)
  hintAt: 0, // a hint asked for and not back yet: when (ms)
  lastHint: "", // the last hint that reached this screen (or the error instead), and when
  heard: [] as string[], // the last few messages from the table: their kind and when
  problems: "", // today's problems on this device and how often each happened (report.ts)
  onFault: null as ((what: string) => void) | null, // an engine failed: report.ts reports it on its own
  onProblem: null as ((what: string) => void) | null, // something else went wrong worth reporting (report.ts)
};

/** A message from the table, for the report: the last eight are kept. */
export function noteHeard(kind: string) {
  diag.heard.push(`${kind} ${clock()}`);
  if (diag.heard.length > 8) diag.heard.shift();
}

const errors: string[] = [];
export const clock = () => new Date().toTimeString().slice(0, 8);

/** An error worth knowing about in the next report: the last five are kept. */
export function noteError(where: string, message: unknown) {
  const line = `${where}: ${String(message).replace(/\s+/g, " ").slice(-140)}`;
  errors.push(`${clock()} ${line}`);
  if (errors.length > 5) errors.shift();
  if (where.endsWith("engine")) diag.onFault?.(line);
}

/** Something went wrong that's worth a report of its own (the background engine's self-check failed, say). */
export function noteProblem(what: string) {
  noteError("check", what);
  diag.onProblem?.(what);
}

if (typeof window !== "undefined") {
  window.addEventListener("error", (e) => noteError("app", e.message));
  window.addEventListener("unhandledrejection", (e) => noteError("app", (e.reason && e.reason.message) || e.reason));
}

export const ago = (ms: number) => (ms ? `${Math.round((Date.now() - ms) / 1000)} s ago` : "never");

/** The lines for a report, given what the caller knows (device, speed, engine). */
export function diagLines(base: Record<string, string>): Record<string, string> {
  const out: Record<string, string> = { ...base };
  if (diag.where) out.where = diag.where;
  out.connection = (navigator.onLine ? "online" : "offline") + (diag.lastServer ? `, server last heard ${ago(diag.lastServer)}` : "");
  if (diag.hintAt) out.hint = `asked ${ago(diag.hintAt)}, not back yet`;
  if (diag.lastHint) out.last_hint = diag.lastHint;
  if (diag.heard.length) out.heard = diag.heard.join(", ");
  if (errors.length) out.errors = errors.join(" | ");
  if (diag.problems) out.problems_today = diag.problems;
  return out;
}
