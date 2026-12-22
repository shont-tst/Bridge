import type { RubberState } from "../types";
import RubberPad from "./RubberPad";
import Sheet from "./Sheet";

type Finished = RubberState["finished"][number];

/** The end of a rubber, for someone watching: who won, and the final pad over the last board's review. (A player sees
 * it on the score card: BoardScore.) */
export default function RubberOver({ rubber, onClose }: { rubber: Finished; onClose: () => void }) {
  const games = rubber.games ? `${rubber.games[rubber.winner]} games to ${rubber.games[rubber.winner === "NS" ? "EW" : "NS"]}` : null;
  const by = Math.abs(rubber.NS - rubber.EW);
  const title = `${rubber.winner === "NS" ? "North–South" : "East–West"} won the rubber`;
  return (
    <Sheet title={title} onClose={onClose} className="scoresheet rubber-over">
      <p className="muted">
        {games ? `${games}, ` : ""}by {by} points (North–South {rubber.NS}, East–West {rubber.EW})
      </p>
      {rubber.lines && rubber.game_ends && <RubberPad lines={rubber.lines} gameEnds={rubber.game_ends} we="NS" finished />}
    </Sheet>
  );
}
