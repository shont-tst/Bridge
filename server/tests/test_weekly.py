"""The weekly note (weekly.py), its new deals (drills.py), and its practice set (puzzles.Puzzles.week)."""
import asyncio
import datetime as dt
import random

import pytest

from bridge import drills, idle
from bridge.game.room import Room
from bridge.puzzles import Puzzles, puzzle_id, spots
from bridge.store import SqliteStore
from bridge.weekly import PACIFIC, note, week_start

from test_puzzles import Accounts, legal_at, played_board, with_mistake

# Wednesday December 16, 2026, noon Pacific: the note covers Monday December 7 to Sunday December 13
NOW = dt.datetime(2026, 12, 16, 12, tzinfo=PACIFIC).timestamp()
LAST_WEEK = dt.datetime(2026, 12, 9, 12, tzinfo=PACIFIC).timestamp()
WEEK_BEFORE = dt.datetime(2026, 12, 2, 12, tzinfo=PACIFIC).timestamp()
DEFENDING = {"level": 4, "strain": "H", "declarer": "E", "doubled": 0}


def fact(at: float, key: str, *spots_: dict, board: int = 1) -> dict:
    return {"at": at, "key": key, "board": board, "seat": "S", "contract": DEFENDING, "puzzles": list(spots_)}


SHL = {"kind": "card", "index": 9, "rule": "second_hand_low"}
DEF = {"kind": "card", "index": 13}  # defense, no rule
CALL = {"kind": "call", "index": 3}


def test_the_week_runs_monday_to_sunday_pacific():
    assert week_start(NOW) == dt.date(2026, 12, 14)
    sunday_night = dt.datetime(2026, 12, 13, 23, 59, tzinfo=PACIFIC).timestamp()
    assert week_start(sunday_night) == dt.date(2026, 12, 7)


def test_the_note_picks_the_habit_that_came_up_most_and_compares_with_the_week_before():
    facts = [fact(LAST_WEEK, "a", SHL, DEF, board=4), fact(LAST_WEEK + 60, "b", SHL, CALL, board=7),
             fact(LAST_WEEK + 120, "c", SHL, board=9), fact(WEEK_BEFORE, "d", SHL), fact(NOW - 60, "e", DEF, DEF, DEF)]
    n = note(facts, NOW)
    assert n["week"] == "2026-12-07" and n["habit"] == "rule:second_hand_low" and n["rule"] == "second_hand_low"
    assert n["count"] == 3 and n["total"] == 5 and n["before"] == 1
    assert n["title"] == "Second hand low" and n["doing"] == "playing high second hand"
    assert n["boards"] == [{"key": "c", "board": 9}, {"key": "b", "board": 7}]  # newest first, two at most


def test_a_rule_of_thumb_wins_a_tie_and_a_kind_is_used_when_no_rule_fits():
    tie = [fact(LAST_WEEK, "a", SHL, SHL, DEF, DEF)]
    assert note(tie, NOW)["rule"] == "second_hand_low"
    kinds = [fact(LAST_WEEK, "a", DEF, DEF, CALL)]
    n = note(kinds, NOW)
    assert n["kind"] == "defense" and n["title"] == "Defense" and n["doing"] == "on defense" and "rule" not in n


def test_no_note_for_a_quiet_week_or_one_with_no_habit():
    assert note([fact(LAST_WEEK, "a", SHL, SHL)], NOW) is None  # under 3 mistakes
    assert note([fact(LAST_WEEK, "a", SHL, DEF, CALL)], NOW) is None  # nothing came up twice
    assert note([fact(NOW - 60, "a", SHL, SHL, SHL)], NOW) is None  # this week's don't count until next Monday


def test_a_new_deal_is_a_puzzle_like_one_from_a_saved_board(monkeypatch):
    monkeypatch.setenv("BRIDGE_SOLVER_IN_PROCESS", "1")
    rng = random.Random(3)
    rec = next((r for _ in range(40) if (r := drills.find("draw_trumps", rng))), None)
    assert rec, "no deal found"
    seat = rec["seat"]
    (spot,) = spots(rec, seat)
    assert spot["kind"] == "card" and spot["rule"] == "draw_trumps" and spot["index"] == len(rec["play"]) - 1
    c = rec["review"]["play"]["cards"][spot["index"]]
    assert c["odds"]["best_pct"] - c["odds"]["played"] >= 25 and c["lost"] > 0

    store = SqliteStore(":memory:")
    store.put("drills", "u1", "2026-12-07-draw_trumps-0", rec)
    p = Puzzles(store, Accounts())
    pid = puzzle_id(drills.PREFIX + "2026-12-07-draw_trumps-0", spot)
    spec = p.spec("u1", pid)
    assert spec["puzzle"]["drill"] is True and spec["seat"] == seat
    assert spec["from"] == len(rec["calls"]) + spot["index"]
    t = legal_at(spec)  # the table can be set up at that spot
    assert c["card"] in t.play.legal_cards()
    room = Room("WEEK")
    room.start_replay(spec, [pid], 0, "u1", "This week")
    shown = room.settings.replay_shown()
    assert shown["title"] == "This week" and shown["drill"] is True and shown["key"] is None  # no saved board to open
    # the next puzzle in a set can be from another seat: the player moves to it
    other = next(x for x in "NESW" if x != seat)
    room = Room("MOVE")
    room.start_replay({**spec, "seat": other}, [pid, pid], 0, "u1", "This week")
    room.join("Ann", user="u1")
    assert list(room.players) == [other]
    room.start_replay(spec, [pid, pid], 1, "u1", "This week")
    assert list(room.players) == [seat] and room.table.phase == "playing"


@pytest.fixture(scope="module")
def board():
    return played_board()


def _week_boards(board) -> list[dict]:
    """Three of the player's boards last week, each with a card that broke second hand low."""
    out = []
    for n in range(3):
        rec, i = with_mistake(board)
        rec["review"]["play"]["cards"][i]["rule"] = "second_hand_low"
        out.append({**rec, "key": f"000{n}-PLAY-1", "finished_at": LAST_WEEK + n})
    return out


def test_the_practice_set_has_your_own_puzzles_then_the_new_deals(board, tmp_path):
    recs = _week_boards(board)
    store = SqliteStore(tmp_path / "s.db")
    p = Puzzles(store, Accounts(*recs))
    drill = {"seat": "W", "drill": "second_hand_low",
             "review": {"play": {"cards": [{"by": "W", "lost": 1, "card": "H8", "rule": "second_hand_low",
                                            "odds": {"best": "H2", "best_pct": 90, "played": 20}}]}}}
    store.put("drills", "u1", "2026-12-07-second_hand_low-0", drill)
    store.put("drills", "u1", "2026-11-30-second_hand_low-0", drill)  # an older week's: not in this set
    store.put("drills", "u1", "2026-12-07-tries", {"second_hand_low": 12})
    w = p.week("u1", NOW)
    assert w["rule"] == "second_hand_low" and w["own"] == 3 and w["new"] == 1
    new = "wk:2026-12-07-second_hand_low-0~c0"
    assert w["queue"][-1] == new and len(w["queue"]) == 4
    p.mark("u1", new, True, now=NOW)  # answered: back in 3 days, like any puzzle
    assert p.week("u1", NOW + 60)["new"] == 0
    s = p.summary("u1")
    assert "week" not in s or "queue" not in s["week"]
    # the AI coach sees the note in coaching_overview's your_mistakes, every field described
    from test_connector_fields import undescribed
    assert not undescribed("coaching_overview", {"your_mistakes": {**s, "rules": {}, "week": {k: v for k, v in w.items()
                                                                                 if k != "queue"}}})


class FakeAccounts:
    def __init__(self, store, facts):
        self.store, self._facts = store, facts

    def all_users(self):
        return [{"id": "u1"}]

    def facts(self, uid):
        return self._facts


def test_spare_time_makes_the_new_deals_once_and_drops_old_weeks(monkeypatch):
    monkeypatch.setattr(idle, "until_idle", lambda: asyncio.sleep(0))
    store = SqliteStore(":memory:")
    store.put("drills", "u1", "2026-11-23-keep_winners-0", {"drill": "keep_winners"})  # weeks before last: dropped
    store.put("drills", "u1", "2026-11-30-keep_winners-0", {"drill": "keep_winners"})  # last week's: kept
    facts = [fact(LAST_WEEK, "a", SHL, SHL, DEF)]
    calls = []

    def find(rule, seed):
        calls.append(seed)
        return {"drill": rule} if len(calls) % 3 == 0 else None  # one deal in three works

    monkeypatch.setattr(idle, "find_drill", find)
    accounts = FakeAccounts(store, facts)
    assert asyncio.run(idle.drills_pass(accounts, pause=0, now=NOW)) == drills.NEW
    assert len(calls) == 3 * drills.NEW
    rows = dict(store.query("drills", "u1"))
    assert "2026-11-23-keep_winners-0" not in rows and "2026-11-30-keep_winners-0" in rows
    assert [k for k in rows if k.startswith("2026-12-07-second_hand_low-")] == [
        f"2026-12-07-second_hand_low-{n}" for n in range(drills.NEW)]
    assert rows["2026-12-07-tries"] == {"second_hand_low": 3 * drills.NEW}
    assert asyncio.run(idle.drills_pass(accounts, pause=0, now=NOW)) == 0 and len(calls) == 3 * drills.NEW
    assert idle.waiting.get(idle.DRILLS) is None
