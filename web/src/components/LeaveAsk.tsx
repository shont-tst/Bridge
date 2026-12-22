/** Leaving a table for good asks first: come back later, or quit. In the ☰ menu under Leave, and on the score card
 * under Quit. */
export default function LeaveAsk({ others, where, onLeave, onQuit }: {
  others: boolean; // other people are at the table
  where?: "local" | "wifi" | "invite";
  onLeave: () => void; // Return later
  onQuit: () => void;
}) {
  return (
    <div className="leave-ask">
      <p className="muted">
        {!others
          ? "Return later keeps the table. Quit ends it on all your devices."
          : where === "local"
            ? "Return later keeps the table. Quit ends it, for your partner too."
            : "Return later keeps your seat. Quit gives it to a bot, and the game goes on for the others."}
      </p>
      <div className="sheet-actions">
        <button className="small" onClick={onLeave}>
          Return later
        </button>
        <button className="small leave" onClick={onQuit}>
          Quit table
        </button>
      </div>
    </div>
  );
}
