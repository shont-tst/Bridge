import { useEffect, useState } from "react";
import { SEAT_NAME, callLabel } from "../cards";
import type { ConventionPage as Page } from "../types";
import SuitText from "./SuitText";

/** One convention: how it works, example auctions with the system's meanings, and a practice button. A card-play
 * rule of thumb (`rule`) has the same kind of page, and its Practice opens Your mistakes with only that rule's hands. */
export default function ConventionPage({ id, practicing, onPractice, onBack, home, back = "Settings", rule, waiting = 0 }: {
  id: string;
  back?: string; // where the back button goes
  home?: boolean; // opened from the home screen (its menu, or Learn & practice): Practice starts a bot table
  practicing: boolean;
  onPractice?: (on: boolean) => void; // a rule's page opened from the review has none: practice is in Learn & practice
  onBack: () => void;
  rule?: boolean; // a rule of thumb (server game/rules.py), not a convention or lesson
  waiting?: number; // a rule's puzzles waiting in Your mistakes
}) {
  const [page, setPage] = useState<Page | null>(null);
  useEffect(() => {
    fetch(rule ? `/api/rules/${encodeURIComponent(id)}` : `/api/conventions/${encodeURIComponent(id)}`).then((r) => r.json()).then(setPage).catch(() => {});
  }, [id, rule]);

  return (
    <div className="lesson">
      <button className="small" onClick={onBack}>
        ‹ {back}
      </button>
      {!page ? (
        <p className="muted">Loading…</p>
      ) : (
        <>
          <h2>{page.title}</h2>
          {page.explainer?.map((p, i) => (
            <p key={i}>
              <SuitText text={p} />
            </p>
          ))}
          {page.examples?.map((ex) => (
            <div key={ex.title} className="example">
              <h4>Example: {ex.title}</h4>
              <ol>
                {ex.calls
                  .filter((c) => c.call !== "P")
                  .map((c, i) => (
                    <li key={i}>
                      <span className="example-seat">{SEAT_NAME[c.seat]}</span>{" "}
                      <strong>
                        <SuitText text={callLabel(c.call)} />
                      </strong>
                      {c.artificial && <span className="badge">alert</span>} <span className="muted">
                        <SuitText text={c.text} />
                      </span>
                    </li>
                  ))}
              </ol>
              {ex.calls.every((c) => c.call === "P" || c.seat === "N" || c.seat === "S") && (
                <p className="muted small">Opponents pass throughout.</p>
              )}
            </div>
          ))}
          {page.situations?.map((s) => (
            <div key={s.title} className="example">
              <h4>
                Example: <SuitText text={s.title} />
              </h4>
              <p>
                {s.hand.split("\n").map((line, i) => (
                  <span key={i}>
                    {i > 0 && <br />}
                    <SuitText text={line} />
                  </span>
                ))}
              </p>
              {s.play ? (
                <p>
                  <SuitText text={s.play} />
                </p>
              ) : (
                <ul>
                  <li>
                    <strong>Standard:</strong> <SuitText text={s.standard ?? ""} />
                  </li>
                  <li>
                    <strong>Upside-down:</strong> <SuitText text={s.upside ?? ""} />
                  </li>
                </ul>
              )}
            </div>
          ))}
          {rule ? (
            <>
              <p className="muted small">
                {!onPractice
                  ? "Practice your own hands where this rule applied from Learn & practice."
                  : waiting
                    ? "Practice brings back your own hands where this rule applied, as puzzles in Your mistakes."
                    : "None to practice now. Your mistakes where this rule applies come back here as puzzles."}
              </p>
              {onPractice && waiting > 0 && (
                <button className="primary" onClick={() => onPractice(true)}>
                  Practice ({waiting} {waiting === 1 ? "hand" : "hands"})
                </button>
              )}
            </>
          ) : (
            <>
              <p className="muted small">
                {page.practice_note ?? `Practice deals put this ${page.core ? "lesson" : "convention"} in South's hands (as ${page.student}).`}{" "}
                {home ? "Starts a table with bots." : "Both players see the next boards."}
              </p>
              {onPractice && (
                <button className="primary" onClick={() => onPractice(!practicing)}>
                  {practicing ? "Stop practicing" : page.core ? "Practice this" : "Practice this convention"}
                </button>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
