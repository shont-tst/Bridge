import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import type { Account } from "../account";
import type { ConventionInfo, LessonInfo, WeekNote } from "../types";
import { READY } from "../tutorial/lessons";
import { useProgress } from "../tutorial/progress";
import { CHEAT_SHEET } from "./CheatSheet";
import ConventionPage from "./ConventionPage";
import SuitText from "./SuitText";
import { byGroup } from "../groups";
import PuzzleIntro from "./PuzzleIntro";
import { weekPractice } from "./WeekNote";
import Sheet from "./Sheet";
import BackLink from "./BackLink";
import { Chevron } from "./Icons";

// card play lessons, in the order the ☰ menu lists them (their on/off switches stay there)
const CARD_PLAY: LessonInfo[] = [
  { id: "leads", title: "Opening leads", description: "Standard leads: top of a sequence, fourth best." },
  { id: "signals", title: "Signals", description: "Defenders signal with the spot cards they play." },
];

const Inside = ({ title, blurb, right }: { title: string; blurb: string; right?: React.ReactNode }) => (
  <>
    <span className="t">
      <b>{title}</b>
      <span>
        <SuitText text={blurb} />
      </span>
    </span>
    {right}
    <Chevron />
  </>
);

const Row = ({ title, blurb, right, onClick, disabled, className = "" }: { title: string; blurb: string; right?: React.ReactNode; onClick: () => void; disabled?: boolean; className?: string }) => (
  <li>
    <button className={`tut-step hub-row ${className}`} onClick={onClick} disabled={disabled}>
      <Inside title={title} blurb={blurb} right={right} />
    </button>
  </li>
);

/** Learn & practice, from the home screen: Learn to play, Your mistakes, and every lesson with practice deals. */
export default function LearnHub({ account, mistakes, mistakeKinds = {}, mistakeRules = {}, week, error, onClose, onLearn, onPuzzles, onStats, onPractice }: {
  account: Account;
  mistakes: number; // Your mistakes waiting as puzzles
  mistakeKinds?: Record<string, number>; // the same by kind (PuzzleIntro)
  mistakeRules?: Record<string, number>; // card puzzles waiting by the rule of thumb they broke (server game/rules.py)
  week?: WeekNote | null; // This week: the habit to work on from last week's mistakes (server weekly.py)
  error?: string | null;
  onClose: () => void;
  onLearn: () => void; // Learn to play
  onPuzzles?: (kind?: string) => void; // Your mistakes (signed in only): every kind, only one, one rule ("rule:<id>"), or "week"
  onStats?: () => void; // My stats (signed in only)
  onPractice: (id: string) => void; // a bot table on this lesson
}) {
  const progress = useProgress(account);
  const [bidding, setBidding] = useState<LessonInfo[]>([]);
  const [lesson, setLesson] = useState<string | null>(null);
  const [rules, setRules] = useState<LessonInfo[]>([]); // card play's rules of thumb
  const [rule, setRule] = useState<string | null>(null); // the rule whose page is open
  const [intro, setIntro] = useState(false); // Your mistakes: how it works, and what to practice
  useEffect(() => {
    // bidding lessons on the base system, then the conventions that have one
    Promise.all([fetch("/api/lessons").then((r) => r.json()), fetch("/api/conventions").then((r) => r.json())])
      .then(([l, c]: [LessonInfo[], ConventionInfo[]]) => {
        // in the conventions' groups and order, a group's lessons on the base system first
        const convs = c.filter((x) => x.lesson && !x.core);
        const groups = [...new Set(convs.map((x) => x.group ?? ""))];
        const rest = l.filter((x) => !groups.includes(x.group ?? ""));
        setBidding([...groups.flatMap((g) => [...l.filter((x) => (x.group ?? "") === g), ...convs.filter((x) => (x.group ?? "") === g)]), ...rest]);
      })
      .catch(() => {});
    fetch("/api/rules").then((r) => r.json()).then(setRules).catch(() => {});
  }, []);
  const [wide, setWide] = useState(false);
  useEffect(() => {
    const on = () => setWide(window.innerWidth >= 640 && window.innerHeight >= 540);
    on();
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);

  const done = progress.done.filter((n) => READY.includes(n)).length;
  const steps = done === READY.length ? <span className="tag">Done</span> : done ? <span className="tag">{done} of {READY.length}</span> : null;
  const open = (id: string) => setLesson(id);

  return (
    <div className={`app tut ${wide ? "wide" : ""}`}>
      <div className="topbar">
        <BackLink to="Home" onClick={onClose} />
      </div>
      <div className="tut-page">
        <h2>Learn &amp; practice</h2>
        {error && <div className="error">{error}</div>}
        <ul className="tut-steps hub">
          {onStats && <Row title="My stats" blurb="Your level, and where you gain or lose points." onClick={onStats} />}
          <Row title="Learn to play" blurb="Seven short steps for beginners." right={steps} onClick={onLearn} />
          {onPuzzles && week && week.own + week.new > 0 && (
            <Row
              className="week-row"
              title={`This week: ${week.title.charAt(0).toLowerCase()}${week.title.slice(1)}`}
              blurb={`${week.count} of your ${week.total} mistakes last week. ${weekPractice(week)}`}
              right={<span className="hub-count">{week.own + week.new}</span>}
              onClick={() => onPuzzles("week")}
            />
          )}
          {onPuzzles && (
            <Row
              title="Your mistakes"
              blurb={mistakes ? "Hands you got wrong, as puzzles." : "Hands you get wrong come back here as puzzles."}
              right={mistakes ? <span className="hub-count">{mistakes}</span> : <span className="tag none">None now</span>}
              onClick={() => setIntro(true)}
              disabled={!mistakes}
            />
          )}
        </ul>
        <h3 className="hub-h">Bidding</h3>
        <ul className="tut-steps hub">
          <li>
            <a className="tut-step hub-row" href={CHEAT_SHEET} target="_blank" rel="noopener noreferrer">
              <Inside title="Cheat sheet" blurb="The whole bidding system on one page." />
            </a>
          </li>
        </ul>
        {byGroup(bidding).map(([group, list]) => (
          <div key={group}>
            {group && (
              <h4 className="hub-group">
                <SuitText text={group} />
              </h4>
            )}
            <ul className="tut-steps hub">
              {list.map((t) => (
                <Row key={t.id} title={t.title} blurb={t.description} onClick={() => open(t.id)} />
              ))}
            </ul>
          </div>
        ))}
        <h3 className="hub-h">Card play</h3>
        <ul className="tut-steps hub">
          {CARD_PLAY.map((t) => (
            <Row key={t.id} title={t.title} blurb={t.description} onClick={() => open(t.id)} />
          ))}
        </ul>
        {rules.length > 0 && (
          <>
            <h3 className="hub-h">Rules of thumb</h3>
            <ul className="tut-steps hub">
              {rules.map((t) => (
                <Row
                  key={t.id}
                  title={t.title}
                  blurb={t.description}
                  right={onPuzzles && mistakeRules[t.id] ? <span className="hub-count">{mistakeRules[t.id]}</span> : undefined}
                  onClick={() => setRule(t.id)}
                />
              ))}
            </ul>
          </>
        )}
      </div>
      {intro && onPuzzles &&
        createPortal(
          <Sheet back={{ to: "Learn & practice", onClick: () => setIntro(false) }} onClose={() => setIntro(false)}>
            <PuzzleIntro
              total={mistakes}
              kinds={mistakeKinds}
              onStart={(kind) => {
                setIntro(false);
                onPuzzles(kind);
              }}
            />
          </Sheet>,
          document.body,
        )}
      {rule &&
        createPortal(
          <Sheet back={{ to: "Learn & practice", onClick: () => setRule(null) }} onClose={() => setRule(null)}>
            <ConventionPage
              id={rule}
              rule
              home
              practicing={false}
              waiting={onPuzzles ? mistakeRules[rule] ?? 0 : 0}
              onPractice={
                onPuzzles
                  ? () => {
                      setRule(null);
                      onPuzzles(`rule:${rule}`);
                    }
                  : undefined
              }
            />
          </Sheet>,
          document.body,
        )}
      {lesson &&
        createPortal(
          <Sheet back={{ to: "Learn & practice", onClick: () => setLesson(null) }} onClose={() => setLesson(null)}>
            <ConventionPage
              id={lesson}
              home
              practicing={false}
              onPractice={() => {
                setLesson(null);
                onPractice(lesson);
              }}
            />
          </Sheet>,
          document.body,
        )}
    </div>
  );
}
