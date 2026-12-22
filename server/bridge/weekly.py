"""This week: one thing to work on, picked each Monday from the player's mistakes in the week before.

Every mistake a player made in that week (Monday to Sunday, Pacific time) is a puzzle (puzzles.py `spots`): a card the
review marked Mistake or a call that cost on average. They are sorted into habits: the rule of thumb a card broke
when one fits (game/rules.py), and otherwise the kind of mistake (puzzles.KINDS: bidding, declarer play in a suit or
in notrump, opening leads, the rest of defense). The habit with the most mistakes is the one to work on, a rule of
thumb before a kind when they tie, since it says more exactly what to do. Under MIN_MISTAKES in the week, or no habit
that came up at least MIN_HABIT times, there is no note: a week of few mistakes needs no advice.

The note compares the week with the one before, links the week's boards that show it, and opens a practice set: the
player's own puzzles of that habit, and for a rule of thumb, new deals where it comes up (drills.py), made in the
server's spare time (idle.py).
"""
from __future__ import annotations

import datetime as dt
import time
from zoneinfo import ZoneInfo

from .game.rules import RULES
from .puzzles import kind_of

PACIFIC = ZoneInfo("America/Los_Angeles")
MIN_MISTAKES = 3  # mistakes in the week, at least, for a note
MIN_HABIT = 2  # and the habit picked came up this many times, at least
BOARDS = 2  # the week's boards linked from the note

# a habit as a title ("Work on: ...") and as what the player kept doing ("... were <doing>")
KIND_TITLES = {"bidding": "Bidding", "suit": "Declarer play in a suit", "notrump": "Declarer play in notrump",
               "leads": "Opening leads", "defense": "Defense"}
KIND_DOING = {"bidding": "calls that cost", "suit": "in declarer play in a suit contract",
              "notrump": "in declarer play in notrump", "leads": "opening leads", "defense": "on defense"}
RULE_DOING = {
    "second_hand_low": "playing high second hand",
    "third_hand_high": "playing low third hand",
    "cover_honor": "not covering an honor",
    "draw_trumps": "cashing winners before drawing trumps",
    "trumps_gone": "leading trumps after they were gone",
    "keep_length": "discarding from a suit dummy could run",
    "keep_winners": "discarding a winner",
    "partners_winner": "ruffing partner's winner",
}


def week_start(at: float) -> dt.date:
    """The Monday (Pacific time) of the week `at` falls in."""
    d = dt.datetime.fromtimestamp(at, PACIFIC).date()
    return d - dt.timedelta(days=d.weekday())


def _bounds(monday: dt.date) -> tuple[float, float]:
    start = dt.datetime.combine(monday, dt.time.min, PACIFIC)
    end = dt.datetime.combine(monday + dt.timedelta(days=7), dt.time.min, PACIFIC)
    return start.timestamp(), end.timestamp()


def habit_of(f: dict, spot: dict) -> str:
    """"rule:<id>" for a card that broke a rule of thumb, else "kind:<kind>"."""
    rule = spot.get("rule")
    return f"rule:{rule}" if rule in RULES else f"kind:{kind_of(f, spot)}"


def _mistakes(facts: list[dict], start: float, end: float) -> list[tuple[dict, dict]]:
    return [(f, s) for f in facts if start <= (f.get("at") or 0) < end for s in f.get("puzzles") or []]


def note(facts: list[dict], now: float | None = None) -> dict | None:
    """The note for the week before the current one (from the player's board facts, stats.board_facts), or None."""
    now = time.time() if now is None else now
    monday = week_start(now) - dt.timedelta(days=7)
    start, end = _bounds(monday)
    week = _mistakes(facts, start, end)
    if len(week) < MIN_MISTAKES:
        return None
    counts: dict[str, int] = {}
    for f, s in week:
        h = habit_of(f, s)
        counts[h] = counts.get(h, 0) + 1
    habit = max(counts, key=lambda h: (counts[h], h.startswith("rule:")))
    if counts[habit] < MIN_HABIT:
        return None
    before = sum(1 for f, s in _mistakes(facts, start - 7 * 86400, start) if habit_of(f, s) == habit)
    shown, boards = set(), []
    for f, s in sorted(week, key=lambda fs: -(fs[0].get("at") or 0)):
        if habit_of(f, s) == habit and f.get("key") not in shown and len(boards) < BOARDS:
            shown.add(f.get("key"))
            boards.append({"key": f.get("key"), "board": f.get("board")})
    what, which = habit.split(":", 1)
    out = {"week": monday.isoformat(), "habit": habit, "count": counts[habit], "total": len(week),
           "before": before, "boards": boards}
    if what == "rule":
        out.update(rule=which, title=RULES[which]["title"], doing=RULE_DOING.get(which, "breaking this rule"))
    else:
        out.update(kind=which, title=KIND_TITLES.get(which, which), doing=KIND_DOING.get(which, which))
    return out
