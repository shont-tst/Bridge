import { useState } from "react";
import { createPortal } from "react-dom";
import type { WeekNote as Note } from "../types";
import ConventionPage from "./ConventionPage";
import Sheet from "./Sheet";

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** "4 of your 7 mistakes last week were playing high second hand (2 the week before)." */
export function weekLine(w: Note): string {
  const before = w.before ? `${w.before} the week before` : "none the week before";
  return `${w.count} of your ${w.total} mistakes last week were ${w.doing} (${before}).`;
}

/** How many puzzles the practice has, and where they come from. */
export function weekPractice(w: Note): string {
  if (w.own && w.new) return `${w.own} from your hands and ${plural(w.new, "new deal")} like them.`;
  if (w.new) return `${plural(w.new, "new deal")} like your hands.`;
  if (w.own) return w.own === 1 ? "From your own hands." : "All from your own hands.";
  return "";
}

const lower = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);

/** This week, at the top of My stats: one habit to work on from last week's mistakes (server weekly.py), the boards
 * that show it, the rule of thumb's page when it is one, and practice puzzles. */
export default function WeekCard({ week, onBoard, onPractice }: {
  week: Note;
  onBoard: (key: string) => void; // open a board of last week's
  onPractice?: () => void; // the practice set (left out at a table)
}) {
  const [rule, setRule] = useState(false);
  const n = week.own + week.new;
  return (
    <div className="week-card">
      <span className="k">This week</span>
      <span className="focus">Work on: {lower(week.title)}</span>
      <span className="d">{weekLine(week)}</span>
      <span className="ex">
        {week.boards.map((b) => (
          <button key={b.key} className="link" onClick={() => onBoard(b.key)}>
            Board {b.board} ›
          </button>
        ))}
        {week.rule && (
          <button className="link" onClick={() => setRule(true)}>
            The rule ›
          </button>
        )}
      </span>
      {onPractice && n > 0 && (
        <>
          <button className="primary" onClick={onPractice}>
            Practice {plural(n, "puzzle")}
          </button>
          <span className="small">{weekPractice(week)}</span>
        </>
      )}
      {rule &&
        week.rule &&
        createPortal(
          <Sheet back={{ to: "My stats", onClick: () => setRule(false) }} onClose={() => setRule(false)}>
            <ConventionPage id={week.rule} rule home practicing={false} />
          </Sheet>,
          document.body,
        )}
    </div>
  );
}
