import { useState } from "react";
import { contractLabel, overUnder, signed } from "../cards";
import type { BoardResult, RubberState, Seat } from "../types";
import LeaveAsk from "./LeaveAsk";
import RubberPad from "./RubberPad";
import Sheet from "./Sheet";
import SuitText from "./SuitText";
import Trophy from "./Trophy";

/**
 * Rubber scoring, at the end of a board: the board's result and the score pad first, with the way on from there.
 * The board that ends the rubber says who won it and shows the finished pad; a win gets a gold banner.
 */
export default function BoardScore({ result, rubber, me, onReview, onNext, canNext, nextLabel, others, where, onLeave, onQuit }: {
  result: BoardResult;
  rubber: RubberState;
  me: Seat;
  onReview: () => void;
  onNext: () => void;
  canNext: boolean;
  nextLabel: string;
  others: boolean; // other people are at the table
  where?: "local" | "wifi" | "invite";
  onLeave: () => void; // Quit, then Return later
  onQuit?: () => void; // Quit, then Quit table
}) {
  const [quitting, setQuitting] = useState(false); // Quit was tapped: ask first, as Leave in the ☰ menu does
  const we = me === "N" || me === "S" ? "NS" : "EW";
  const they = we === "NS" ? "EW" : "NS";
  const mine = we === "NS" ? result.score_ns : -result.score_ns;
  const c = result.contract;
  const made = c ? result.declarer_tricks - (c.level + 6) : 0;
  const ended = rubber.finished.find((f) => f.board === result.board);
  const games = ended?.games ? `${ended.games[ended.winner]} games to ${ended.games[ended.winner === "NS" ? "EW" : "NS"]}, ` : "";
  const won = !!ended && ended.winner === we;
  return (
    <div className={`result board-score ${won ? "won" : ended ? "lost" : ""}`}>
      {won ? (
        <div className="win-banner">
          <Trophy />
          <h2>You won the rubber!</h2>
          <p>{games}by {Math.abs(ended.NS - ended.EW)} points</p>
        </div>
      ) : (
        <>
          <h2>{ended ? "You lost the rubber" : `Board ${result.board}`}</h2>
          {ended && <p className="muted">{games}by {Math.abs(ended.NS - ended.EW)} points</p>}
        </>
      )}
      <div className="big">
        <SuitText text={contractLabel(c)} />
        {c && <span> {overUnder(made)}</span>}
        <span className={`score ${mine >= 0 ? "plus" : "minus"}`}> {signed(mine)} for you</span>
      </div>
      {ended?.lines && ended.game_ends ? (
        <RubberPad lines={ended.lines} gameEnds={ended.game_ends} we={we} finished />
      ) : (
        <>
          <p className="muted">
            Rubber {rubber.number} · games: we {rubber.games[we]}, they {rubber.games[they]}
          </p>
          <RubberPad lines={rubber.lines} gameEnds={rubber.game_ends} we={we} />
        </>
      )}
      <div className="result-actions">
        <button onClick={onQuit ? () => setQuitting(true) : onLeave}>Quit</button>
        <button onClick={onReview}>Review board</button>
        <button className="primary" onClick={onNext} disabled={!canNext}>
          {nextLabel}
        </button>
      </div>
      {quitting && onQuit && (
        <Sheet title="Leave the table" onClose={() => setQuitting(false)}>
          <LeaveAsk others={others} where={where} onLeave={onLeave} onQuit={onQuit} />
        </Sheet>
      )}
    </div>
  );
}
