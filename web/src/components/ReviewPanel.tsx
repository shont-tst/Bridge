import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { RANKS, SEAT_NAME, callLabel, cardLabel, compass, contractLabel, overUnder, partnerOf, sameSide, signed, whyText } from "../cards";
import type { BidReview, BoardResult, CardReview, RealPlay, SecondRun, SecondTable as Second, Seat } from "../types";
import AuctionView from "./AuctionView";
import ConventionPage from "./ConventionPage";
import { usePrefs } from "../prefs";
import { ReviewInfo, SecondTableInfo } from "./Explain";
import Hand from "./Hand";
import PlayView from "./PlayView";
import SuitText from "./SuitText";
import TrickArea from "./TrickArea";
import Sheet from "./Sheet";

// the rules of thumb's titles by id (server game/rules.py), fetched once when a review first needs them
let titles: Promise<Record<string, string>> | null = null;
function useRuleTitles(needed: boolean): Record<string, string> {
  const [t, setT] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!needed) return;
    titles ??= fetch("/api/rules")
      .then((r) => r.json())
      .then((l: { id: string; title: string }[]) => Object.fromEntries(l.map((x) => [x.id, x.title])))
      .catch(() => {
        titles = null;
        return {};
      });
    let off = false;
    void titles.then((x) => !off && setT(x));
    return () => {
      off = true;
    };
  }, [needed]);
  return t;
}

function Card({ card }: { card: string }) {
  return <SuitText text={cardLabel(card)} />;
}

/** "a", "a and b", "a, b and c", skipping empty parts. */
const listed = (parts: string[]) => {
  const p = parts.filter(Boolean);
  return p.length > 1 ? `${p.slice(0, -1).join(", ")} and ${p[p.length - 1]}` : p[0] ?? "";
};

// points better on the odds for a Mistake, and for a Close call (as the server's game/verdict.py)
const CLEAR = 25;
const MARGIN = 10;
type Kind = "mistake" | "close" | "guess" | "unlucky";

/** What the review calls a costly card with odds: a Mistake when another card was at least 25 points the better bet
 * (unless that card only works with a right guess later), a Close call at 10 to 24 points, else Unlucky. */
export const verdictOf = (c: CardReview): Kind | null => {
  const o = c.odds;
  if (!o) return null;
  const gap = o.best !== c.card ? Math.max(0, o.best_pct - o.played) : 0;
  return gap >= CLEAR ? (o.guess ? "guess" : "mistake") : gap >= MARGIN ? "close" : "unlucky";
};
// a card where another one was the better bet, as the trick pop-up rings it
const betterBet = (c: CardReview) => verdictOf(c) !== "unlucky";
// what the review lists unless the player asks for everything: mistakes, and cards it has no odds for yet
const listedAlways = (c: CardReview) => {
  const v = verdictOf(c);
  return v === null || v === "mistake";
};

/** "2 close calls and 1 unlucky": the cards a mistakes-only review leaves out, by kind. */
function leftOut(cards: CardReview[]): string {
  const n = (k: Kind) => cards.filter((c) => verdictOf(c) === k).length;
  const [cl, g, u] = [n("close"), n("guess"), n("unlucky")];
  return listed([
    cl ? `${cl} ${cl === 1 ? "close call" : "close calls"}` : "",
    g ? `${g} ${g === 1 ? "later guess" : "later guesses"}` : "",
    u ? `${u} unlucky` : "",
  ]);
}

/** "3 from 2 mistakes, 1 from a close call, 2 unlucky": what a list of costly cards cost, in tricks, by verdict. */
function breakdown(cards: CardReview[], charged: (c: CardReview) => number): string {
  const by = (k: Kind) => cards.filter((c) => verdictOf(c) === k);
  const t = (cs: CardReview[]) => cs.reduce((a, c) => a + charged(c), 0);
  const [m, cl, g, u] = (["mistake", "close", "guess", "unlucky"] as Kind[]).map(by);
  const name = (cs: CardReview[], one: string, many: string) => (cs.length === 1 ? one : `${cs.length} ${many}`);
  const parts = [
    t(m) ? [t(m), name(m, "a mistake", "mistakes")] : null,
    t(cl) ? [t(cl), name(cl, "a close call", "close calls")] : null,
    t(g) ? [t(g), name(g, "a later guess", "later guesses")] : null,
  ].filter((x): x is [number, string] => !!x);
  const unlucky = t(u);
  if (parts.length === 1 && !unlucky) return parts[0][1];
  return [...parts.map(([n, w]) => `${n} from ${w}`), unlucky ? `${unlucky} unlucky` : ""].filter(Boolean).join(", ") || (unlucky ? "unlucky" : "");
}

/** A card that cost a trick with all cards seen, weighed on the layouts its player could not rule out:
 * a mistake when another card was clearly the better bet (with the rule of thumb it broke, when one fits), a close
 * call when it was only a little better, a guess when it was better only with a right guess later, unlucky when the
 * card played was as good a bet or better. */
function Verdict({ c, goal, rule, onRule }: { c: CardReview; goal: string; rule?: string; onRule?: () => void }) {
  const o = c.odds!;
  const pct = (n: number) => <><b>{n}%</b> of the time</>;
  if (o.tricks == null)
    // boards reviewed before 1.29: odds for making or beating the contract
    return (
      <div className="odds">
        <Card card={o.best} /> <SuitText text={goal} /> {pct(o.best_pct)}, <Card card={c.card} /> {pct(o.played)}.
      </div>
    );
  const tricks = `${o.tricks} ${o.tricks === 1 ? "trick" : "tricks"}`;
  const v = verdictOf(c);
  if (v === "mistake") {
    const other = o.hindsight && o.hindsight !== o.best;
    return (
      <div className="odds">
        <span className="tag mistake">Mistake</span> Better bet <Card card={o.best} />: {tricks} <b>{o.best_pct}%</b> vs{" "}
        <b>{o.played}%</b>.{other && <> <Card card={o.hindsight!} /> would have worked this time.</>}
        {rule && onRule && (
          <>
            {" "}<span className="muted">Rule:</span>{" "}
            <button className="text-link rule-link" onClick={onRule}>{rule}</button>
          </>
        )}
      </div>
    );
  }
  if (v === "close")
    return (
      <div className="odds">
        <span className="tag close">Close call</span> <Card card={o.best} /> was a little better: {tricks} <b>{o.best_pct}%</b> vs{" "}
        <b>{o.played}%</b>.
      </div>
    );
  if (v === "guess")
    return (
      <div className="odds">
        <span className="tag close">Needs a guess</span> <Card card={o.best} /> is better on paper, but only if you guess right
        later in the hand: {tricks} <b>{o.best_pct}%</b> vs <b>{o.played}%</b>.
      </div>
    );
  const h = o.hindsight ?? c.best[0];
  const close = o.hindsight_pct == null || o.played - o.hindsight_pct < 10;
  return (
    <div className="odds">
      <span className="tag unlucky">Unlucky</span> <Card card={h} /> would have worked this time, but <Card card={c.card} /> was{" "}
      {close ? "as good a bet" : "the better bet"}: <b>{o.played}%</b>
      {o.hindsight_pct != null && <> vs <b>{o.hindsight_pct}%</b></>}.
    </div>
  );
}

/** "4♠ by South =", "3NT by West −2", "Passed out". */
const contractResult = (c: BoardResult["contract"], tricks: number) => {
  if (!c) return "Passed out";
  return `${contractLabel(c)}\u00a0${overUnder(tricks - (c.level + 6))}`;
};

/** The second table's IMPs: the average of its replays once it has several. */
const secondImps = (s: Second) => s.average?.imps ?? s.imps;

/** "6NT by North = 3 times, −1 twice": how the replays went, most common first. */
function runsSummary(runs: SecondRun[]): string {
  const groups = new Map<string, Map<string, number>>();
  for (const r of runs) {
    const c = r.contract ? contractLabel(r.contract) : "Passed out";
    const res = r.contract ? overUnder(r.tricks - (r.contract.level + 6)) : "";
    const g = groups.get(c) ?? new Map<string, number>();
    g.set(res, (g.get(res) ?? 0) + 1);
    groups.set(c, g);
  }
  const total = (g: Map<string, number>) => [...g.values()].reduce((a, b) => a + b, 0);
  return [...groups]
    .sort((x, y) => total(y[1]) - total(x[1]))
    .map(([c, g]) =>
      c === "Passed out"
        ? `passed out ${times(total(g))}`
        : `${c} ${[...g].sort((x, y) => y[1] - x[1]).map(([res, n]) => `${res} ${times(n)}`).join(", ")}`,
    )
    .join("; ");
}

/** The same deal played again with level 10 for your side, in IMPs against your result, with its auction and play:
 * the body of the review's Second table pull-down, whose line carries the IMPs. Once it's been played several times,
 * the IMPs are their average, and buttons pick which replay's auction and play show. */
function SecondTable({ s, pending }: { s?: Second; pending?: boolean }) {
  const [about, setAbout] = useState(false);
  const [pick, setPick] = useState(0);
  if (!s) return pending ? <p className="muted">Playing it again with level 10 for your side…</p> : null;
  const runs = s.runs && s.runs.length > 1 ? s.runs : null;
  const shown: SecondRun = runs?.[pick] ?? s;
  const imps = secondImps(s);
  const split = s.average ?? s;
  const impsButton = (
    /* tap the IMPs for what they are and how they're worked out */
    <button className={`imps ${imps > 0 ? "plus-ink" : imps < 0 ? "minus-ink" : "muted"}`} onClick={() => setAbout(true)}>
      {signed(imps)} {Math.abs(imps) === 1 ? "IMP" : "IMPs"}
    </button>
  );
  return (
    <div className="second-table">
      {runs ? (
        <p>
          Level {s.level} {s.side ? "for your side" : "in your seat"} played it <b>{runs.length} times</b>:{" "}
          <SuitText text={runsSummary(runs)} />. {impsButton} on average. <SecondTableInfo />
        </p>
      ) : (
        <p>
          Level {s.level} {s.side ? "for your side" : "in your seat"}: <SuitText text={contractResult(s.contract, s.tricks)} />. {signed(s.score)} vs your {signed(s.table_score)}:{" "}
          {impsButton} <SecondTableInfo />
        </p>
      )}
      {split.bidding_imps != null && split.play_imps != null && (
        <p>From the bidding {signed(split.bidding_imps)}, from the play {signed(split.play_imps)}.</p>
      )}
      {about && <SecondTableInfo onClose={() => setAbout(false)} />}
      {runs && (
        <>
          <h4>Replays</h4>
          <div className="seg replays" role="group" aria-label="Replays">
            {runs.map((r, i) => (
              <button key={i} className={i === pick ? "on" : ""} onClick={() => setPick(i)}>
                {i + 1} · {signed(r.imps)}
              </button>
            ))}
          </div>
          <p className="muted small">
            <SuitText text={`Replay ${pick + 1}: ${contractResult(shown.contract, shown.tricks)}, ${signed(shown.score)} vs your ${signed(s.table_score)}.`} />
          </p>
        </>
      )}
      <h4>Their auction</h4>
      <AuctionView auction={shown.auction} dealer={shown.auction[0]?.seat ?? "N"} turn={null} room="" board={0} />
      {shown.play.length > 0 && (
        <>
          <h4>Their play</h4>
          <PlayView play={shown.play} whys={{}} dummy={shown.contract ? partnerOf(shown.contract.declarer) : undefined} contract={shown.contract} room="" board={0} />
          {shown.claimed ? <p className="muted small">Claimed the last {shown.claimed === 1 ? "trick" : `${shown.claimed} tricks`}.</p> : null}
        </>
      )}
    </div>
  );
}

/** Trick `n` (from 1) of the play: its cards in order, and who won it. */
function trickOf(result: BoardResult, n: number) {
  const cards = (result.play ?? []).slice((n - 1) * 4, n * 4).map(([seat, card]) => ({ seat, card }));
  if (cards.length === 0) return null;
  const trump = result.contract?.strain;
  const beats = (a: string, b: string) =>
    a[0] === b[0] ? RANKS.indexOf(a[1]) > RANKS.indexOf(b[1]) : a[0] === trump;
  const winner = cards.reduce((w, c) => (beats(c.card, w.card) ? c : w)).seat;
  return { leader: cards[0].seat, cards, winner: cards.length === 4 ? winner : undefined };
}

/** What `seat` held when trick `n` began. */
function heldAt(result: BoardResult, seat: Seat, n: number): string[] {
  const gone = new Set((result.play ?? []).slice(0, (n - 1) * 4).filter(([s]) => s === seat).map(([, c]) => c));
  return result.hands[seat].split(".").flatMap((p, i) => [...p].map((r) => "SHDC"[i] + r)).filter((c) => !gone.has(c));
}

/** The trick a costly card was played to, laid out as at the table, with the hand(s) its player could see and the
 * review's words for it again. */
function TrickPopup({ c, result, me, who, line, onClose }: {
  c: CardReview;
  result: BoardResult;
  me: Seat;
  who: (s: Seat) => string;
  line: React.ReactNode;
  onClose: () => void;
}) {
  const trick = trickOf(result, c.trick)!;
  const pos = compass(me);
  const better = c.odds ? (betterBet(c) ? c.odds.best : c.odds.hindsight ?? c.best[0]) : c.best[0];
  // the hands on show, as at the table: yours and dummy's, and the hand the card came from if it's neither
  const dummy = result.contract ? partnerOf(result.contract.declarer) : undefined;
  const shown = new Set<Seat>([me, c.seat, ...(dummy ? [dummy] : [])]);
  // dummy is "dummy", not the bot or player sitting there
  const label = (s: Seat) => (s === me ? "You" : s === dummy ? "Dummy" : who(s));
  const inline = (s: Seat) => (s === dummy && s !== me ? "dummy" : label(s));
  // each side's tricks before this one, shown as at the table: declarer taken/needed, and the
  // defenders' count by you, or else by the defender on your right
  const k = result.contract;
  const won = { NS: 0, EW: 0 };
  for (let n = 1; n < c.trick; n++) {
    const w = trickOf(result, n)?.winner;
    if (w) won[sameSide(w, "N") ? "NS" : "EW"]++;
  }
  const counter = (s: Seat) =>
    !!k && (s === k.declarer || (!sameSide(s, k.declarer) && (sameSide(me, k.declarer) ? s === pos.right : s === me)));
  return (
    <Sheet title={<>Trick {c.trick}</>} onClose={onClose} className="trick-sheet">
      <div className="trick-table">
        {(["top", "left", "right", "bottom"] as const).map((p) => {
          const s = pos[p];
          const name = (
            <div className={`seat-name ${s === trick.winner ? "won" : ""}`}>
              {label(s)}
              {k && counter(s) && (
                <span className="tricks">
                  {" "}
                  • {won[sameSide(s, "N") ? "NS" : "EW"]}
                  {s === k.declarer && <small>/{k.level + 6}</small>}
                </span>
              )}
            </div>
          );
          return (
            <div key={p} className={`seat-${p}`}>
              {p !== "bottom" && name}
              {shown.has(s) && <Hand cards={heldAt(result, s, c.trick)} compact hinted={s === c.seat ? better : undefined} />}
              {p === "bottom" && name}
            </div>
          );
        })}
        <div className="seat-mid">
          <TrickArea trick={trick} me={me} costly={c.card} />
        </div>
      </div>
      <p className="small">
        <SuitText
          text={trick.cards.map((x, i) => `${i === 0 ? label(x.seat) : inline(x.seat)} ${i === 0 ? "led " : ""}${cardLabel(x.card)}`).join(", ")}
        />
        {trick.winner && <>. {label(trick.winner)} won the trick.</>}
      </p>
      <div className="review trick-review">{line}</div>
      {better && (
        <p className="small muted">
          <span className="hint-ring card-ring"><SuitText text={cardLabel(better)} /></span>, {betterBet(c) ? "the better bet" : "the card that would have worked this time"}. Hands and trick counts as they were before the trick.
        </p>
      )}
    </Sheet>
  );
}

function Call({ call }: { call: string }) {
  return <SuitText text={callLabel(call)} />;
}

const SAME = 20; // points either way that count as no difference (as in server bidpath.py)
const SMALL = 75; // an average cost under this is within the estimate's noise (as in server bidpath.py)

/** Helped, Cost or No difference for a call off the system, as BidOutcome tags it (null while it's worked out). */
function bidTag(b: BidReview, pending?: boolean) {
  const o = b.outcome;
  if (!o || (pending && !o.avg)) return null;
  const sign = b.seat === "N" || b.seat === "S" ? 1 : -1;
  const diff = o.avg ? o.avg.points_ns * sign : (o.actual_dd_ns - o.system_dd_ns) * sign;
  return diff > SAME ? <span className="tag helped">Helped {signed(diff)}</span>
    : diff < -SAME ? <span className="tag mistake">Cost {signed(diff)}</span>
    : <span className="tag unlucky">No difference</span>;
}

/** Whether a call off the system cost its side on average (or on this deal, before averages): what a mistakes-only
 * review lists. A small average cost (under SMALL) is listed only when it also cost on this deal, since 30 deals bid
 * by bots can't tell it apart from no difference. A call with nothing worked out yet stays listed. */
const bidCost = (b: BidReview, pending?: boolean): boolean => {
  const o = b.outcome;
  if (!o || (pending && !o.avg)) return true;
  const sign = b.seat === "N" || b.seat === "S" ? 1 : -1;
  const here = (o.actual_dd_ns - o.system_dd_ns) * sign;
  if (!o.avg) return here < -SAME;
  const avg = o.avg.points_ns * sign;
  return avg <= -SMALL || (avg < -SAME && here < -SAME);
};

/** How this deal went against the 30-deal average, when they differ: "No harm this time" beside a Cost the deal
 * didn't pay at all, "Cost little this time" when it paid 20 points or less, and so on. Null when they agree or the
 * average isn't worked out yet. */
function thisTime(b: BidReview): string | null {
  const o = b.outcome;
  if (!o?.avg) return null;
  const sign = b.seat === "N" || b.seat === "S" ? 1 : -1;
  const kind = (d: number) => (d > SAME ? 1 : d < -SAME ? -1 : 0);
  const points = (o.actual_dd_ns - o.system_dd_ns) * sign;
  const here = kind(points);
  const usual = kind(o.avg.points_ns * sign);
  if (here === usual) return null;
  if (usual < 0) return here > 0 ? "Worked this time" : points < 0 ? "Cost little this time" : "No harm this time";
  if (usual > 0) return here < 0 ? "Cost this time" : points > 0 ? "Helped little this time" : "No gain this time";
  return here > 0 ? "Worked this time" : "Cost this time";
}

/** Did leaving the system help? The auction bid again from the system's call, both contracts scored with all cards
 * face up, from the bidder's side: on average over deals like this one when the server has worked that out (2.5 on),
 * else on this deal alone. */
function BidOutcome({ b, pending }: { b: BidReview; pending?: boolean }) {
  const o = b.outcome;
  if (!o) return null;
  const note = thisTime(b);
  const tag = bidTag(b, pending);
  return (
    <>
      {tag ? <> {tag}{note && <span className="muted"> {note}.</span>}</> : <span className="muted"> Working out the odds…</span>}
      <RealLine o={o} />
    </>
  );
}

/** "On 30 deals played out by level 10, 5♦ made 28 times and 6NT 11 times." Worked out in the server's spare time,
 * so nothing shows until it's there. */
function RealLine({ o }: { o: NonNullable<BidReview["outcome"]> }) {
  const r = o.real;
  if (!r || !("deals" in r)) return null;
  const sys = r.system.contract;
  const mine = r.mine.contract;
  const short = (c: NonNullable<RealPlay["mine"]["contract"]>) => contractLabel(c).split(" by ")[0];
  // the declarer only when the two would read the same without it
  const label = (c: NonNullable<RealPlay["mine"]["contract"]>, other: RealPlay["mine"]["contract"]) =>
    other && short(other) === short(c) ? contractLabel(c) : short(c);
  const made = (x: RealPlay["mine"], other: RealPlay["mine"]["contract"]) =>
    `${label(x.contract!, other)} made ${times(x.made ?? 0)}`;
  const text = !sys && !mine ? null
    : !sys ? `${made(r.mine, null)}; the system passes it out`
    : !mine ? `${made(r.system, null)}; at the table it was passed out`
    : JSON.stringify(sys) === JSON.stringify(mine) ? made(r.system, null)
    : `${made(r.system, mine)} and ${label(mine, sys)} ${times(r.mine.made ?? 0)}`;
  if (!text) return null;
  return (
    <div className="odds">
      <SuitText text={`On ${r.deals} deals played out by level 10, ${text}.`} />
    </div>
  );
}

const times = (n: number) => (n === 1 ? "once" : n === 2 ? "twice" : `${n} times`);

/** After the board: a few lines that sum it up (par, your play, your bidding, the second table), the hands, then a
 * pull-down for each part in full: the auction, the play, the cards that cost a trick (each marked a mistake or
 * unlucky on the odds), the calls that left the system, the second table and the tricks with all cards seen. Tapping
 * a line opens its pull-down. Without a review (an old board, or one it couldn't be worked out for), just par, the
 * hands and the pull-downs there are. */
export default function ReviewPanel({ result, me, nameOf, help, watching, par, hands, auction, play: playRecord, dd, onReplay }: {
  result: BoardResult;
  me: Seat;
  nameOf: (s: Seat) => string;
  help?: { hints?: number; undos?: number; coach?: number }; // what you used on this board
  watching?: boolean;
  par?: React.ReactNode; // "+110 for you (3♣ by North or South)"
  hands: React.ReactNode;
  auction?: React.ReactNode;
  play?: React.ReactNode; // the play, trick by trick
  dd?: React.ReactNode; // the tricks with all cards seen
  onReplay?: (from: number) => void; // Play on from here (the calls and cards before it), Play this deal again (0)
}) {
  const [everyone, setEveryone] = useState(false);
  const [alternatives, setAlternatives] = useState(false);
  const [open, setOpen] = useState<CardReview | null>(null);
  // mistakes only, unless the player ticks "show close calls and unlucky" (kept on this device, also in Settings)
  const [prefs, setPrefs] = usePrefs();
  const all = prefs.reviewAll;
  const [rule, setRule] = useState<string | null>(null); // a rule of thumb's page, from a Mistake's Rule link
  const ruleTitles = useRuleTitles(!!result.review?.play?.cards?.some((c) => c.rule));
  const pulls = useRef<Record<string, HTMLDetailsElement | null>>({});
  const raw = result.review;
  const review = raw && !raw.error ? raw : undefined;
  const play = review?.play;
  const allBids = review?.bidding ?? [];
  const minor = allBids.filter((b) => b.minor).length;
  // mistakes only: the calls off the system that cost on average, unless the player asks for every one
  const costs = (b: BidReview) => all || bidCost(b, raw?.odds_pending);
  const bidsAll = alternatives ? allBids : allBids.filter((b) => !b.minor);
  const bids = bidsAll.filter(costs);
  const bidsHidden = bidsAll.length - bids.length;
  const offSystem = allBids.filter((b) => !b.minor && costs(b));
  const offAny = allBids.filter((b) => !b.minor).length;
  const ours = (s: Seat) => (s === "N" || s === "S") === (me === "N" || me === "S");
  // what a card is charged: its cost, less any the other side gave straight back
  const charged = (c: CardReview) => c.lost - (c.back ?? 0);
  const costly = (play?.cards ?? []).filter((c) => charged(c) > 0);
  // A costly call whose better contract (ours, same strain) takes enough tricks with best play but more than the
  // play took: the tricks it needs, and the cards that lost them (unlucky ones aside). Mistakes only lists them too.
  const shortOf = (b: BidReview) => {
    const sc = b.outcome?.system_contract;
    const at = result.contract;
    if (!sc || !at || !play || !ours(b.seat) || !ours(sc.declarer) || !ours(at.declarer) || sc.strain !== at.strain) return null;
    const need = sc.level + 6;
    if (result.declarer_tricks >= need || play.dd_declarer_tricks < need) return null;
    const cards = costly.filter((c) => ours(c.by) && c.odds && verdictOf(c) !== "unlucky").sort((x, y) => x.trick - y.trick);
    return { sc, need, took: result.declarer_tricks, cards };
  };
  const needed = new Set(allBids.filter((b) => !b.minor && bidCost(b, raw?.odds_pending)).flatMap((b) => shortOf(b)?.cards ?? []));
  const kept = (c: CardReview) => listedAlways(c) || needed.has(c);
  const listable = (play?.cards ?? []).filter((c) => (charged(c) > 0 || (c.given_back && c.lost > 0)) && (everyone || ours(c.by)));
  const hidden = listable.filter((c) => !kept(c));
  const shown = all ? listable : listable.filter(kept);
  const lostOurs = costly.filter((c) => ours(c.by)).reduce((a, c) => a + charged(c), 0);
  // mistakes only: what the other side gave through its mistakes
  const gifts = costly.filter((c) => !ours(c.by) && (all || listedAlways(c))).reduce((a, c) => a + charged(c), 0);
  const tricks = (n: number) => `${n} ${n === 1 ? "trick" : "tricks"}`;
  const who = (s: Seat) => (s === me ? "You" : nameOf(s));
  // which calls and cards came right after a hint or an AI coach question (#153: so it's clear which turn a hint was for)
  const marks = result.asked ?? [];
  const markOf = (kind: "call" | "card", index: number) => marks.find((m) => m.kind === kind && m.index === index);
  const cardIndex = (c: CardReview) => (result.play ?? []).findIndex(([s, card], i) => s === c.seat && card === c.card && Math.floor(i / 4) + 1 === c.trick);
  const after = (m?: { asked: ("hints" | "coach")[] }) =>
    m && <span className="muted"> {m.asked.includes("hints") ? "After a hint." : "After asking the AI coach."}</span>;
  const order: Seat[] = ["N", "E", "S", "W"];
  const seatOfCall = (i: number) => order[(order.indexOf(result.dealer ?? "N") + i) % 4];
  // "Pass after East's Dbl": a call is named by the last call before it that wasn't a pass
  const callPlace = (i: number) => {
    const calls = result.calls ?? [];
    let j = i - 1;
    while (j >= 0 && calls[j] === "P") j--;
    return `${callLabel(calls[i])}${j >= 0 ? ` after ${seatOfCall(j) === me ? "your" : `${nameOf(seatOfCall(j))}'s`} ${callLabel(calls[j])}` : ""}`;
  };
  const myHints = marks
    .filter((m) => m.seat === me && m.asked.includes("hints"))
    .map((m) =>
      m.kind === "call"
        ? result.calls?.[m.index] ? callPlace(m.index) : null
        : result.play?.[m.index] ? `${cardLabel(result.play[m.index][1])} at trick ${Math.floor(m.index / 4) + 1}` : null,
    )
    .filter((x): x is string => !!x);
  // the hand whose cards someone else chose: dummy, or a bot declarer's hand that the person opposite played
  const playedFor = play?.cards.find((c) => c.seat !== c.by)?.seat;
  const dummy = result.contract ? partnerOf(result.contract.declarer) : undefined;
  const c0 = result.contract;
  const contract = c0 ? `${c0.level}${c0.strain === "N" ? "NT" : { S: "♠", H: "♥", D: "♦", C: "♣" }[c0.strain]}` : "";
  // what a costly card cost and the better bet, in the list and again in its trick's pop-up
  const from = (seat: Seat, by: Seat) =>
    seat !== by && <> {seat === dummy ? "from dummy" : `from ${nameOf(seat)}'s hand`}</>;
  // who played what and what it cost, then what came of it
  const costFacts = (c: CardReview) => (
    <>
      {who(c.by)} played <Card card={c.card} />
      {from(c.seat, c.by)}
      {charged(c) > 0 && <> <span className="minus-ink">(−{tricks(charged(c))})</span></>}.
      {charged(c) > 0 && c.later_back && (
        <>
          {" "}{who(c.later_back.by)} gave {c.later_back.tricks && c.later_back.tricks < charged(c) ? `${c.later_back.tricks} back` : "it back"} at trick {c.later_back.trick} with <Card card={c.later_back.card} />
          {from(c.later_back.seat, c.later_back.by)}.
        </>
      )}
      {after(markOf("card", cardIndex(c)))}
      {c.given_back && (
        <>
          {" "}{who(c.given_back.by)} gave it straight back with <Card card={c.given_back.card} />
          {from(c.given_back.seat, c.given_back.by)}.
        </>
      )}
    </>
  );
  const why = (c: CardReview) =>
    charged(c) > 0 && c.why && (
      <div className="odds muted">
        <SuitText text={`Why: ${whyText(c.why, nameOf, me)}`} />
      </div>
    );
  const costLine = (c: CardReview) => (
    <>
      {costFacts(c)}
      {charged(c) <= 0 ? null : c.odds ? (
        <Verdict c={c} goal={c.odds.goal === "make" ? `makes ${contract}` : `beats ${contract}`}
          rule={c.rule ? ruleTitles[c.rule] : undefined} onRule={c.rule ? () => setRule(c.rule!) : undefined} />
      ) : (
        <>
          {" "}Better: {c.best.slice(0, 4).map((b, j) => (
            <span key={b}>
              {j > 0 && ", "}
              <Card card={b} />
            </span>
          ))}
          {c.best.length > 4 && "…"}
          {review?.odds_pending && <div className="odds muted">Working out the odds…</div>}
        </>
      )}
      {why(c)}
    </>
  );

  // "6♦ takes 12 tricks with best play; here 11. The missing trick went at trick 3."
  const shortNote = (b: BidReview) => {
    const s = shortOf(b);
    if (!s) return null;
    const label = `${s.sc.level}${s.sc.strain === "N" ? "NT" : { S: "♠", H: "♥", D: "♦", C: "♣" }[s.sc.strain]}`;
    const gone = s.need - s.took;
    return (
      <div className="odds">
        <SuitText text={label} /> takes {s.need} tricks with best play; here {s.took}
        {s.cards.length ? (
          <>
            : see {s.cards.length === 1 ? "trick" : "tricks"}{" "}
            {s.cards.map((c, i) => (
              <span key={i}>
                {i > 0 && (i === s.cards.length - 1 ? " and " : ", ")}
                {result.play?.length ? <button className="trick-link" onClick={() => setOpen(c)}>{c.trick}</button> : c.trick}
              </span>
            ))}
            .
          </>
        ) : (
          <>. The cards lay badly for the {gone === 1 ? "last one" : "rest"}.</>
        )}
      </div>
    );
  };

  // Next time (mistakes only): your own mistakes and costly calls lead with what to do instead
  const tips = !all && !watching;
  const tipCard = (c: CardReview) => tips && c.by === me && charged(c) > 0 && verdictOf(c) === "mistake" && c.odds?.tricks != null;
  const tipBid = (b: BidReview) => tips && b.seat === me && !b.minor && !!b.outcome && bidCost(b, review?.odds_pending);
  // "at trick 3, lead ♠K from dummy"
  const doInstead = (c: CardReview, cap = false) => (
    <>
      {cap ? "At" : "at"} trick {c.trick}, {cardIndex(c) % 4 === 0 ? "lead" : "play"} <Card card={c.odds!.best} />
      {from(c.seat, c.by)}
    </>
  );
  // "bid 2♦ instead of 3NT", "pass instead of 2♠"
  const bidInstead = (b: BidReview, meanings: boolean, cap = false) => (
    <>
      {b.system_call === "P" ? (cap ? "Pass" : "pass") : <>{cap ? "Bid" : "bid"} <Call call={b.system_call} /></>}
      {meanings && b.system_meaning && b.system_call !== "P" && <span className="muted"> (<SuitText text={b.system_meaning} />)</span>} instead of{" "}
      <Call call={b.call} />
      {meanings && b.meaning && <span className="muted"> (<SuitText text={b.meaning} />)</span>}
    </>
  );
  const tipLine = (c: CardReview) => {
    const o = c.odds!;
    const n = `${o.tricks} ${o.tricks === 1 ? "trick" : "tricks"}`;
    return (
      <>
        <div>
          <b>Next time:</b> {doInstead(c)}.
          {c.rule && ruleTitles[c.rule] && (
            <>
              {" "}<span className="muted">Rule:</span>{" "}
              <button className="text-link rule-link" onClick={() => setRule(c.rule!)}>{ruleTitles[c.rule]}</button>
            </>
          )}
        </div>
        <div className="odds">
          It takes {n} <b>{o.best_pct}%</b> of the time. <Card card={c.card} /> {o.played === 0 ? "never does" : <>only <b>{o.played}%</b></>}.
          {o.hindsight && o.hindsight !== o.best && <> <Card card={o.hindsight} /> would have worked this time.</>}
        </div>
        {why(c)}
        <div className="odds muted">
          {result.play?.length ? <button className="trick-link" onClick={() => setOpen(c)}>Trick {c.trick}</button> : <>Trick {c.trick}</>}: {costFacts(c)}
        </div>
      </>
    );
  };

  // the summary lines
  const whyLost = breakdown(costly.filter((c) => ours(c.by) && c.odds), charged);
  // mistakes only: "1 mistake (−1 trick)", once every costly card of your side has its odds
  const oursCostly = costly.filter((c) => ours(c.by));
  const mistakes = oursCostly.filter((c) => verdictOf(c) === "mistake");
  const mistakesOnly = !all && oursCostly.every((c) => c.odds);
  const mistakeTricks = mistakes.reduce((a, c) => a + charged(c), 0);
  const myTips = costly.filter(tipCard).sort((a, b) => a.trick - b.trick);
  const myBidTips = allBids.filter(tipBid);
  // a partner who is a person: their mistakes get a summary line of their own (dummy has nothing to change)
  const mate = partnerOf(me);
  const mateMistakes = nameOf(mate).startsWith("Bot ") ? [] : mistakes.filter((c) => c.by === mate);
  const more = (n: number) => n > 0 && <span className="muted"> And {n} more.</span>;
  const second = review?.second?.[me];
  const impsOf = (s: Second) => {
    const n = secondImps(s);
    return (
      <b className={n > 0 ? "plus-ink" : n < 0 ? "minus-ink" : "muted"}>
        {signed(n)} {Math.abs(n) === 1 ? "IMP" : "IMPs"}
      </b>
    );
  };
  // a line opens its pull-down and brings it into view
  const openPull = (id: string) => () => {
    const d = pulls.current[id];
    if (!d) return;
    d.open = true;
    d.scrollIntoView({ block: "start", behavior: "smooth" });
  };
  const line = (id: string, label: string, value: React.ReactNode) => (
    <tr key={`${id}-${label}`} onClick={openPull(id)}>
      <th>{label}</th>
      <td>{value}</td>
      <td className="go" aria-hidden="true">›</td>
    </tr>
  );
  const pull = (id: string, label: string, body: React.ReactNode, note?: React.ReactNode) => (
    <details key={id} className="whats-new review-pull" ref={(el) => { pulls.current[id] = el; }}>
      <summary>
        {label}
        {note != null && <span className="pull-note">{note}</span>}
      </summary>
      <div className="pull-body">{body}</div>
    </details>
  );

  return (
    <section className="review">
      {review && (
        <h3>
          Review <ReviewInfo />
        </h3>
      )}
      <table className="review-lines">
        <tbody>
          {par && (
            <tr>
              <th>Par</th>
              <td>{par}</td>
              <td />
            </tr>
          )}
          {play && line("cards", watching ? "Play" : tips && mistakesOnly ? "Next time" : "Your play", tips && mistakesOnly ? (
            myTips.length ? (
              <>
                {doInstead(myTips[0], true)}.
                {more(myTips.length - 1)}
              </>
            ) : me === dummy && !play.cards.some((c) => c.by === me) ? "Nothing to change. You were dummy." : "Nothing to change."
          ) : (
            <>
              {mistakesOnly ? (
                mistakes.length === 0 ? "No mistakes" : (
                  <>
                    {mistakes.length === 1 ? "1 mistake" : `${mistakes.length} mistakes`} <span className="minus-ink">(−{tricks(mistakeTricks)})</span>
                  </>
                )
              ) : lostOurs === 0 ? "No tricks lost" : <>Lost <span className="minus-ink">{tricks(lostOurs)}</span>{whyLost && <span className="muted"> ({whyLost})</span>}</>}
              {gifts > 0 && <>. {watching ? "The other side gave" : "Opponents gave you"} <span className="plus-ink">{gifts}</span></>}.
            </>
          ))}
          {play && tips && mistakesOnly && mateMistakes.length > 0 && line("cards", nameOf(mate), (
            <>
              {mateMistakes.length === 1 ? "1 mistake" : `${mateMistakes.length} mistakes`}{" "}
              <span className="minus-ink">(−{tricks(mateMistakes.reduce((a, c) => a + charged(c), 0))})</span>.
            </>
          ))}
          {review && line("bidding", "Bidding", tips && myBidTips.length ? (
            <>
              {bidInstead(myBidTips[0], false, true)}.{more(myBidTips.length - 1)}
            </>
          ) : tips && offSystem.length === 0 ? "Nothing to change." : offSystem.length === 0 ? (offAny ? "No costly calls." : "Every call matched the system.") : offSystem.length === 1 ? (
            <>
              {offSystem[0].seat === me ? "Your" : `${nameOf(offSystem[0].seat)}'s`} <Call call={offSystem[0].call} /> instead of{" "}
              <Call call={offSystem[0].system_call} /> {bidTag(offSystem[0], review.odds_pending)}
              {thisTime(offSystem[0]) && <span className="muted"> {thisTime(offSystem[0])}</span>}
            </>
          ) : all ? `${offSystem.length} calls left the system.` : `${offSystem.length} costly calls.`)}
          {(second || review?.second_pending) && line("second", "Second table", second ? (
            <>
              {impsOf(second)}{" "}
              <span className="muted">
                {second.average ? `(average of ${second.average.runs} replays)` : <>(level {second.level}: <SuitText text={contractResult(second.contract, second.tricks)} />)</>}
              </span>
            </>
          ) : <span className="muted">Playing it again…</span>)}
        </tbody>
      </table>
      {hands}
      <div className="review-pulls">
        {auction && pull("auction", "Auction", auction)}
        {playRecord && pull("play", "Play", playRecord)}
        {play && pull("cards", all ? "Cards that cost a trick" : watching ? "Mistakes" : "Next time", (
          <>
            {result.contract && (
              <p>
                With perfect play (cards face up) {SEAT_NAME[result.contract.declarer]} could take <strong>{play.dd_declarer_tricks}</strong>{" "}
                {play.dd_declarer_tricks === 1 ? "trick" : "tricks"} (took {result.declarer_tricks}).
              </p>
            )}
            <table className="lost-summary">
              <tbody>
                {(["N", "S", "E", "W"] as Seat[])
                  .filter((s) => s !== playedFor)
                  .map((s) => {
                    // mistakes only: your side's figure counts its mistakes ("−1 trick (a mistake)")
                    const mine = costly.filter((c) => c.by === s && (!mistakesOnly || !ours(s) || listedAlways(c)));
                    const lost = mine.reduce((a, c) => a + charged(c), 0);
                    // in tricks, like the total: "−3 tricks (2 from a mistake, 1 unlucky)"
                    const why = breakdown(mine.filter((c) => c.odds), charged);
                    const declaring = play.cards.some((c) => c.by === s && c.role === "declarer");
                    return (
                      <tr key={s} className={s === me ? "me" : ""}>
                        <td>{who(s)}</td>
                        <td>{declaring ? "declaring" : "defending"}</td>
                        <td className={lost ? "" : "muted"}>
                          {lost === 0 ? (mistakesOnly && ours(s) ? "no mistakes" : "no tricks lost") : ours(s) ? `−${tricks(lost)}` : <span className="plus-ink">gave you {tricks(lost)}</span>}
                          {why && <span className="muted"> ({why})</span>}
                        </td>
                      </tr>
                    );
                  })}
              </tbody>
            </table>
            <label className="small pull-check">
              <input type="checkbox" checked={everyone} onChange={(e) => setEveryone(e.target.checked)} /> include bots
            </label>
            {hidden.length > 0 && (
              <label className="small pull-check">
                <input type="checkbox" checked={all} onChange={(e) => setPrefs({ reviewAll: e.target.checked })} /> show {leftOut(hidden)}
              </label>
            )}
            {shown.length === 0 ? (
              <p className="muted">
                {hidden.length ? "No mistakes." : `None. Every card ${everyone ? "at the table" : "your side played"} kept the most tricks possible.`}
              </p>
            ) : (
              <ul className="review-list">
                {shown.map((c, i) => (
                  <li key={i} className={c.by === me ? "me" : ""}>
                    {tipCard(c) ? tipLine(c) : <>
                    {result.play?.length ? (
                      <button className="trick-link" onClick={() => setOpen(c)}>
                        Trick {c.trick}
                      </button>
                    ) : (
                      <span className="muted">Trick {c.trick}</span>
                    )}
                    <span className="muted">:</span> {costLine(c)}
                    </>}
                    {onReplay && c.by === me && charged(c) > 0 && cardIndex(c) >= 0 && (
                      <button className="small replay-here" onClick={() => onReplay((result.calls?.length ?? 0) + cardIndex(c))}>
                        Play on from here
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </>
        ), shown.length ? shown.length : "none")}
        {review && pull("bidding", "Bidding", (
          <>
            {minor > 0 && (
              <label className="small pull-check">
                <input type="checkbox" checked={alternatives} onChange={(e) => setAlternatives(e.target.checked)} /> show {minor} sensible{" "}
                {minor === 1 ? "alternative" : "alternatives"}
              </label>
            )}
            {(bidsHidden > 0 || (all && bidsAll.some((b) => !bidCost(b, review.odds_pending)))) && (
              <label className="small pull-check">
                <input type="checkbox" checked={all} onChange={(e) => setPrefs({ reviewAll: e.target.checked })} /> show{" "}
                {all ? bidsAll.filter((b) => !bidCost(b, review.odds_pending)).length : bidsHidden} that cost little or nothing
              </label>
            )}
            {bids.length === 0 ? (
              <p className="muted">{bidsAll.length ? "No costly calls." : "Every call matched the system."}</p>
            ) : (
              <ul className="review-list">
                {bids.map((b) => (
                  <li key={b.index} className={b.seat === me ? "me" : ""}>
                    {tipBid(b) ? (
                      <>
                        <div><b>Next time:</b> {bidInstead(b, true)}.</div>
                        {after(markOf("call", b.index))}
                        <BidOutcome b={b} pending={review.odds_pending} />
                        {shortNote(b)}
                      </>
                    ) : <>
                    {who(b.seat)} bid <Call call={b.call} />. The system bids <Call call={b.system_call} />
                    {b.system_meaning && <span className="muted"> (<SuitText text={b.system_meaning} />)</span>}.{b.minor && <span className="muted"> A sensible alternative.</span>}
                    {after(markOf("call", b.index))}
                    <BidOutcome b={b} pending={review.odds_pending} />
                        {shortNote(b)}
                    </>}
                  </li>
                ))}
              </ul>
            )}
          </>
        ), all ? (offSystem.length ? `${offSystem.length} off the system` : "on the system") : offSystem.length ? `${offSystem.length} costly` : offAny ? "none costly" : "on the system")}
        {(second || review?.second_pending) && pull("second", "Second table", <SecondTable s={second} pending={review?.second_pending} />,
          second ? impsOf(second) : undefined)}
        {dd && pull("dd", "Tricks with all cards seen", dd)}
      </div>
      {onReplay && result.calls?.length ? (
        <button className="replay-deal" onClick={() => onReplay(0)}>
          Play this deal again
        </button>
      ) : null}
      {rule &&
        createPortal(
          <Sheet back={{ to: "Review", onClick: () => setRule(null) }} onClose={() => setRule(null)}>
            <ConventionPage id={rule} rule practicing={false} />
          </Sheet>,
          document.body,
        )}
      {open && <TrickPopup c={open} result={result} me={me} who={who} line={costLine(open)} onClose={() => setOpen(null)} />}
      {help && (help.hints || help.undos || help.coach) ? (
        <p className="muted small">
          You used {listed([
            help.hints ? `${help.hints} ${help.hints === 1 ? "hint" : "hints"}` : "no hints",
            help.undos ? `${help.undos} ${help.undos === 1 ? "undo" : "undos"}` : "",
            help.coach ? `the AI coach on ${help.coach} ${help.coach === 1 ? "turn" : "turns"}` : "",
          ])}{" "}
          on this board.
          {myHints.length > 0 && (
            <>
              {" "}Hints for: <SuitText text={listed(myHints)} />.
            </>
          )}
        </p>
      ) : null}
    </section>
  );
}
