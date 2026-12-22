/** Conventions and bidding lessons come from the server tagged with their group (Openings, After 1NT or 2NT, ...)
 * and already in the app's order: this splits such a list into its groups, keeping that order. */
export function byGroup<T extends { group?: string }>(items: T[]): [string, T[]][] {
  const out: [string, T[]][] = [];
  for (const x of items) {
    const g = x.group ?? "";
    const last = out[out.length - 1];
    if (last && last[0] === g) last[1].push(x);
    else out.push([g, [x]]);
  }
  return out;
}
