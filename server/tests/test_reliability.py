"""What happens when storage, the solver or a restart lets the server down: nothing lost, nobody turned away."""
import asyncio
import copy
import logging
import time

import pytest
from fastapi.testclient import TestClient

from bridge import app as app_module
from bridge import backfill, idle, solver
from bridge.backups import load
from bridge.errors import Errors
from bridge.game import room as room_mod
from bridge.game.room import Room, Rooms, StorageDown
from bridge.store import SqliteStore


class Shaky(SqliteStore):
    """Storage that can be made to fail."""
    down = False

    def _check(self):
        if self.down:
            raise OSError("storage is down")

    def get(self, *a):
        self._check()
        return super().get(*a)

    def put(self, *a):
        self._check()
        return super().put(*a)

    def query(self, *a):
        self._check()
        return super().query(*a)


@pytest.fixture
def shaky(tmp_path):
    return Shaky(tmp_path / "s.db", durable=True)


def test_a_table_isnt_called_ended_while_storage_is_down(shaky):
    async def go():
        code = Rooms(shaky).create().code
        again = Rooms(shaky)  # after a restart: nothing in memory
        shaky.put("rooms", "r", code, {**Room(code).snapshot(), "rev": 1})
        shaky.down = True
        with pytest.raises(StorageDown):
            await again.find(code)
        shaky.down = False
        assert (await again.find(code)).code == code
        shaky.down = True
        assert (await again.find(code)).code == code  # in memory now, so storage isn't needed
        shaky.down = False
        assert await again.find("ZZZZ") is None  # really not there
    asyncio.run(go())


def test_a_phone_keeps_trying_while_storage_is_down(monkeypatch):
    async def down(_code):
        raise StorageDown()

    missed = []
    monkeypatch.setattr(app_module.rooms, "find", down)
    monkeypatch.setattr(app_module.limiter, "missed_code", missed.append)
    with TestClient(app_module.app).websocket_connect("/ws/ABCD") as ws:
        msg = ws.receive_json()
    assert msg["type"] == "error" and not msg.get("fatal") and not missed


def test_your_tables_looks_again_after_storage_failed(shaky):
    rooms = Rooms(shaky)
    shaky.put("rooms", "r", "ABCD", Room("ABCD").snapshot())
    shaky.down = True
    assert rooms._boot_saved() == []
    shaky.down = False
    assert rooms._boot_saved() == rooms._all_saved()
    assert rooms._boot is not None


def test_a_finished_board_is_saved_once_storage_is_back(shaky, monkeypatch):
    monkeypatch.setattr(Rooms, "RETRY", 0.2)
    saved = []

    def save_board(user, rec):
        shaky._check()
        saved.append((user, rec["board"]))

    async def go():
        rooms = Rooms(shaky, save_board=save_board)
        kept, closed = rooms.create(), rooms.create()
        shaky.down = True
        for r, n in ((kept, 1), (kept, 2), (closed, 3)):
            r.finished.append(("u", {"board": n, "finished_at": n}))
            rooms._changed(r)
        del rooms.rooms[closed.code]  # the table ends before its board is saved
        rooms._let_go(closed)
        await asyncio.sleep(1)
        assert saved == []
        shaky.down = False
        await asyncio.sleep(1.5)
        assert sorted(saved) == [("u", 1), ("u", 2), ("u", 3)]
        assert not rooms._gone and not kept.finished and rooms._again is None
        assert shaky.get("rooms", "r", kept.code)
    asyncio.run(go())


def test_a_board_that_can_never_be_saved_doesnt_hold_up_the_next(shaky):
    saved = []

    def save_board(_user, rec):
        if rec["board"] == 1:
            raise ValueError("record too large to store")
        saved.append(rec["board"])

    async def go():
        rooms = Rooms(shaky, save_board=save_board)
        r = rooms.create()
        r.finished += [("u", {"board": 1}), ("u", {"board": 2})]
        rooms._changed(r)
        await asyncio.sleep(0.8)
        assert saved == [2] and not r.finished and rooms._again is None
    asyncio.run(go())


def test_shutting_down_leaves_a_table_the_new_server_moved_on(shaky):
    async def go():
        rooms = Rooms(shaky)
        mine, theirs = rooms.create(), rooms.create()
        shaky.put("rooms", "r", theirs.code, {**theirs.snapshot(), "rev": theirs.rev + 5})
        rooms._dirty.clear()
        rooms.save_all()
        assert shaky.get("rooms", "r", mine.code)["rev"] == mine.rev
        assert shaky.get("rooms", "r", theirs.code)["rev"] == theirs.rev + 5
    asyncio.run(go())


def test_a_bots_turn_is_tried_again(monkeypatch):
    monkeypatch.setattr(room_mod, "BOT_DELAY", 0)
    monkeypatch.setattr(Room, "BOT_RETRIES", (0, 0))

    async def go(fail):
        room = Room("BOTS", seed=1)
        room.new_board()  # four bots
        step, tries = room.table.bot_step, []

        def bad():
            tries.append(1)
            if len(tries) <= fail:
                raise RuntimeError("the solver stopped twice")
            return step()

        room.table.bot_step = bad
        task = asyncio.create_task(room._run_bots())
        await asyncio.wait([task], timeout=1.0)
        n, done = len(room.table.actions), task.done()
        task.cancel()
        return n, done, len(tries)

    n, done, _ = asyncio.run(go(2))
    assert n > 0
    n, done, tries = asyncio.run(go(99))
    assert n == 0 and done and tries == 3  # given up until someone comes back


def _hang(_x):
    time.sleep(60)


def test_a_stuck_worker_is_stopped_and_started_again(monkeypatch):
    solver._call(abs, -1)  # started
    monkeypatch.setattr(solver, "STUCK", 1.0)
    workers = list(solver._get_pool()._processes.values())
    with pytest.raises(TimeoutError):
        solver._call(_hang, 1)
    monkeypatch.setattr(solver, "STUCK", 60.0)
    assert not workers[0].is_alive()
    assert solver._call(abs, -2) == 2


def test_the_stuck_limit_is_far_beyond_a_slow_piece():
    assert solver.STUCK >= 300


class Accounts:
    def __init__(self, recs):
        self.recs = recs

    def all_users(self):
        return [{"id": "u"}]

    def boards(self, _uid):
        return [{**r, "key": k} for k, r in self.recs.items()]

    def board(self, _uid, key):
        return copy.deepcopy(self.recs.get(key))

    def update_board(self, _uid, key, rec):
        self.recs[key] = rec


def _board(at, **review):
    hands = {s: "AKQJ.T98.765.432" for s in "NESW"}
    return {"finished_at": at, "room": "R", "board": 1, "seat": "S", "hands": hands, "calls": ["P"] * 4,
            "contract": None, "play": [], "review": {"bidding": [], **review}}


def test_reviews_cut_off_by_a_restart_are_finished(monkeypatch):
    now = time.time()
    monkeypatch.setattr(backfill, "replay", lambda rec: {"seat": "S", "imps": 1, "score": 0, "side": 1})
    monkeypatch.setattr(idle, "fill_split", lambda rec: rec)
    odds = []
    monkeypatch.setattr(idle, "review_odds", lambda review, *a: odds.append(1))
    acc = Accounts({"old": _board(now - 9999, odds_pending=True, second_pending=True),
                    "half": _board(now - 9999, odds_pending=False, second_pending=True),
                    "now": _board(now - 60, odds_pending=True, second_pending=True),  # its table is still at it
                    "fine": _board(now - 9999, odds_pending=False, second_pending=False)})
    assert asyncio.run(idle.unfinished_pass(acc, 0)) == 2
    assert len(odds) == 1
    for k in ("old", "half"):
        rv = acc.recs[k]["review"]
        assert not rv["odds_pending"] and not rv["second_pending"] and rv["second"]["S"]["imps"] == 1
    assert acc.recs["now"]["review"]["odds_pending"] and "second" not in acc.recs["fine"]["review"]
    assert asyncio.run(idle.unfinished_pass(acc, 0)) == 0


def test_a_review_that_cant_be_finished_isnt_tried_forever(monkeypatch):
    def bad(_rec):
        raise ValueError("no")
    monkeypatch.setattr(idle, "finish", bad)
    acc = Accounts({"old": _board(1.0, odds_pending=True)})
    asyncio.run(idle.unfinished_pass(acc, 0))
    assert asyncio.run(idle.unfinished_pass(acc, 0)) == 0


def test_a_restore_leaves_out_the_load_history(shaky):
    doc = {"tables": {"users": [{"pk": "u", "rk": "a", "data": {"name": "Avery"}}],
                      "load": [{"pk": "d", "rk": "1", "data": {"at": 1}}]}}
    assert load(shaky, doc) == 1
    assert shaky.query("load", "d") == []


def test_errors_are_counted_by_kind(monkeypatch):
    e = Errors()
    told = []
    e.on_error = lambda: told.append(1)
    log = logging.Logger("bridge.sample")
    log.addHandler(e)
    log.warning("not an error")
    for code in ("AAAA", "BBBB"):
        try:
            raise ValueError("bad")
        except ValueError:
            log.exception("table %s: failed", code)
    log.error("something else")
    rows = e.summary()["rows"]
    assert [(r["what"], r["count"]) for r in rows] == [("Something else", 1), ("Table BBBB: failed (ValueError: bad)", 2)]
    assert len(told) == 3


def test_an_error_tells_the_owner_once_a_day(monkeypatch):
    sent = []
    monkeypatch.setattr(app_module, "alert_owner", lambda text, url, kind: sent.append(kind))
    monkeypatch.setattr(app_module, "_error_day", "")
    monkeypatch.setattr(app_module.store, "durable", True, raising=False)
    app_module.error_alert()
    app_module.error_alert()
    time.sleep(0.2)
    assert sent == ["error_alert"]
