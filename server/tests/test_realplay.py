"""Real play for costly calls (game/realplay.py), worked out in the server's spare time (idle.py)."""
import asyncio
import random

from bridge import idle, solver
from bridge.bidding.conventions import make_engine
from bridge.bidpath import outcome
from bridge.core.auction import Auction
from bridge.core.cards import Hand, full_deck
from bridge.game.analysis import dd_summary
from bridge.game.realplay import real_play

ENGINE = make_engine(None)


def _deal(seed: int) -> dict:
    r = random.Random(seed)
    d = full_deck()
    r.shuffle(d)
    return {s: Hand.of(d[i * 13:(i + 1) * 13]) for i, s in enumerate("NESW")}


def test_both_contracts_are_played_out(monkeypatch):
    monkeypatch.setenv("BRIDGE_SOLVER_IN_PROCESS", "1")
    hands = _deal(0)  # the system bids 1♠ P 2♠ X 3♠ P 4♠; North stops in 3♠ instead
    calls = ["1S", "P", "2S", "X", "3S", "P", "P", "P"]
    o = outcome(ENGINE, hands, "N", calls, 6, "4S", dd_summary(hands, "None", "N"), "None")
    assert o["system_contract"]["level"] == 4
    out = real_play(ENGINE, hands, "N", calls, 6, o["system_auction"], o["system_contract"], "None", None, None, True,
                    random.Random(1), n=2)
    assert out["v"] == 1 and out["deals"] == 2
    assert out["mine"]["contract"] == {"level": 3, "strain": "S", "declarer": "N", "doubled": 0}
    assert out["system"]["contract"]["level"] == 4
    for side in ("mine", "system"):
        assert 0 <= out[side]["made"] <= 2 and isinstance(out[side]["points"], int)


def _rec(points_ns: int, real=None, seat="N") -> dict:
    o = {"system_auction": ["4S", "P", "P", "P"], "system_contract": {"level": 4, "strain": "S", "declarer": "N",
                                                                         "doubled": 0},
         "system_dd_ns": 420, "actual_dd_ns": 170, "avg": {"points_ns": points_ns, "deals": 30, "helped": 0, "hurt": 9}}
    if real is not None:
        o["real"] = real
    return {"seat": "S", "hands": {s: "x" for s in "NESW"}, "calls": ["1S"], "finished_at": 5, "room": "AB",
            "board": 3, "review": {"bidding": [{"index": 6, "seat": seat, "call": "P", "system_call": "4S",
                                                "outcome": o}]}}


def test_only_costly_calls_not_yet_played_out_are_picked():
    assert len(idle.costly_calls(_rec(-200))) == 1
    assert idle.costly_calls(_rec(200, seat="E")) and not idle.costly_calls(_rec(-200, seat="E"))  # from East's side
    assert not idle.costly_calls(_rec(200))  # helped
    assert not idle.costly_calls(_rec(-10))  # no difference
    assert not idle.costly_calls(_rec(-200, real={"v": 1, "deals": 30}))  # done
    assert not idle.costly_calls(_rec(-200, real={}))  # tried and couldn't be
    assert idle.costly_calls(_rec(-200, real={"v": 0, "deals": 30}))  # worked out by an older version
    assert not idle.costly_calls({**_rec(-200), "tutorial": True})


class FakeAccounts:
    def __init__(self, boards: dict):
        self.data = boards  # uid -> key -> record

    def all_users(self):
        return [{"id": u} for u in self.data]

    def boards(self, uid):
        return [{**r, "key": k} for k, r in self.data[uid].items()]

    def board(self, uid, key):
        import copy
        return copy.deepcopy(self.data[uid][key])

    def update_board(self, uid, key, rec):
        self.data[uid][key] = rec


def test_a_pass_plays_each_call_once_and_saves_it_for_every_player(monkeypatch):
    calls = []

    def fake(rec, b):
        calls.append(rec["board"])
        assert idle.waiting[idle.REAL] >= 1
        return {"v": 1, "deals": 30, "mine": {}, "system": {}}

    monkeypatch.setattr(idle, "play_call", fake)
    old = {**_rec(-200), "board": 1, "finished_at": 1}
    accounts = FakeAccounts({"a": {"k1": _rec(-200), "k2": old, "k3": _rec(300)}, "b": {"k1": _rec(-200)}})
    assert asyncio.run(idle.real_play_pass(accounts, pause=0)) == 2
    assert calls == [3, 1]  # newest first; the board both players saved, once
    for uid, key in (("a", "k1"), ("a", "k2"), ("b", "k1")):
        assert accounts.data[uid][key]["review"]["bidding"][0]["outcome"]["real"]["deals"] == 30
    assert "real" not in accounts.data["a"]["k3"]["review"]["bidding"][0]["outcome"]
    assert idle.REAL not in idle.waiting
    assert asyncio.run(idle.real_play_pass(accounts, pause=0)) == 0  # nothing left


def test_a_failed_call_is_marked_tried(monkeypatch):
    def boom(rec, b):
        raise RuntimeError("no")

    monkeypatch.setattr(idle, "play_call", boom)
    accounts = FakeAccounts({"a": {"k": _rec(-200)}})
    assert asyncio.run(idle.real_play_pass(accounts, pause=0)) == 1
    assert accounts.data["a"]["k"]["review"]["bidding"][0]["outcome"]["real"] == {}


def test_spare_time_work_waits_for_anything_more_urgent():
    assert not solver.busy()
    with solver._lock:
        solver._running.append(solver.REVIEW)
    try:
        assert solver.busy() and not solver.busy(than=solver.REVIEW)
    finally:
        with solver._lock:
            solver._running.remove(solver.REVIEW)
    assert not solver.busy()


# --- second table replays -----------------------------------------------------------------------------------------
from bridge.game.second import RUNS, average, imps_of  # noqa: E402


def _second_rec(room="AB", seat="S", runs=None) -> dict:
    s = {"seat": seat, "level": 10, "side": 1, "contract": {"level": 4, "strain": "S", "declarer": "S", "doubled": 0},
         "tricks": 10, "score": 420, "table_score": -50, "imps": -10, "bidding_imps": 0, "play_imps": -10,
         "auction": [], "play": []}
    if runs is not None:
        s["runs"] = runs
    return {"seat": seat, "room": room, "board": 2, "finished_at": 9, "hands": {x: "x" for x in "NESW"},
            "review": {"bidding": [], "second": {seat: s}}}


def test_replays_are_averaged_and_shared_by_partners(monkeypatch):
    imps = iter([0, -10, 2, -6])

    def fake(rec, run):
        assert run >= 1
        n = next(imps)
        return {"contract": None, "tricks": 0, "score": 0, "imps": n, "bidding_imps": 0, "play_imps": n,
                "auction": [], "play": []}

    monkeypatch.setattr(idle, "play_replay", fake)
    accounts = FakeAccounts({"a": {"k": _second_rec()}, "b": {"k": _second_rec(seat="N")}, "c": {"k": _second_rec(seat="E")}})
    accounts.data["c"]["k"]["review"]["second"]["E"]["runs_tried"] = 1  # tried before and failed: left alone
    assert asyncio.run(idle.replays_pass(accounts, pause=0)) == 1
    for uid in ("a", "b"):
        s = accounts.data[uid]["k"]["review"]["second"]["S" if uid == "a" else "N"]
        assert [r["imps"] for r in s["runs"]] == [-10, 0, -10, 2, -6] and len(s["runs"]) == RUNS
        assert s["average"] == {"runs": 5, "imps": -5, "bidding_imps": 0, "play_imps": -5}
        assert imps_of(s) == (-5, 0, -5)
    assert idle.REPLAYS not in idle.waiting
    assert asyncio.run(idle.replays_pass(accounts, pause=0)) == 0


def test_a_failed_replay_keeps_what_there_is(monkeypatch):
    calls = []

    def fake(rec, run):
        calls.append(run)
        if run == 2:
            raise RuntimeError("no")
        return {"imps": 4, "bidding_imps": 1, "play_imps": 3}

    monkeypatch.setattr(idle, "play_replay", fake)
    accounts = FakeAccounts({"a": {"k": _second_rec()}})
    asyncio.run(idle.replays_pass(accounts, pause=0))
    s = accounts.data["a"]["k"]["review"]["second"]["S"]
    assert calls == [1, 2] and len(s["runs"]) == 2 and s["runs_tried"] == 1
    assert s["average"] == {"runs": 2, "imps": -3, "bidding_imps": 0, "play_imps": -3}
    assert not idle.needs_replays(accounts.data["a"]["k"])


def test_average_rounds_and_keeps_the_split_adding_up():
    a = average([{"imps": 3, "bidding_imps": 2}, {"imps": -2, "bidding_imps": 1}, {"imps": 0, "bidding_imps": 1}])
    assert a == {"runs": 3, "imps": 0, "bidding_imps": 1, "play_imps": -1}
    assert "bidding_imps" not in average([{"imps": 3}, {"imps": 1, "bidding_imps": 0}])
    assert imps_of({"imps": 7, "bidding_imps": 2, "play_imps": 5}) == (7, 2, 5)


def test_one_real_replay_plays_the_deal_again(monkeypatch):
    monkeypatch.setenv("BRIDGE_SOLVER_IN_PROCESS", "1")
    from bridge.game.second import second_table
    from bridge.core.auction import Contract
    hands = _deal(3)
    mine = Contract(1, "N", "S")
    out = second_table(ENGINE, hands, "N", "None", None, "S", {"S"}, 4, None, True, None, mine, 7, random.Random(1))
    rec = {"seat": "S", "room": "T", "board": 1, "finished_at": 1, "dealer": "N", "vulnerability": "None",
           "hands": {s: hands[s].to_pbn() for s in "NESW"}, "contract": mine.to_dict(), "declarer_tricks": 7,
           "difficulty": 4, "bots": ["N", "E", "W"], "review": {"bidding": [], "second": {"S": out}},
           "dd": dd_summary(hands, "None", "N")}
    again = idle.play_replay(rec, 1)
    assert again["imps"] is not None and "bidding_imps" in again and again["seat"] == "S"
