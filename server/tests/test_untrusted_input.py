"""What a phone, a browser or an AI app sends is checked before it is kept: boards, carried tables, tokens, request
sizes and app registrations. One bad record never stops the work on the others."""
import asyncio
import copy
import json
import random

import pytest
from fastapi.testclient import TestClient
from test_accounts import auth, client, sign_up  # noqa: F401  (client is a fixture)
from test_connector import ai, connect  # noqa: F401
from test_realplay import FakeAccounts, _second_rec

from bridge import app as server
from bridge import backfill, idle
from bridge.accounts import Accounts
from bridge.backups import load
from bridge.connector import UNUSED_LIFE
from bridge.game.room import Room, Rooms
from bridge.game.saved import check_board
from bridge.game.table import DONE
from bridge.limits import MAX_BODY, MAX_MISSES
from bridge.store import SqliteStore


def played(seed: int, scoring: str = "duplicate") -> dict:
    """A board as a phone keeps it: the system's calls, any legal cards, and a claim when the bots see one."""
    room = Room("HOME", seed=seed)
    room.join("Pat", None, None, "u1")
    room.update_settings(solo=True, scoring=scoring)
    room.new_board()
    t, rng = room.table, random.Random(seed)
    while t.phase != DONE:
        who = t.controller_to_act()
        if t.phase == "bidding":
            t.make_call(t.seat_to_act(), t.engine.choose(t.hands[t.seat_to_act()], t.auction, t.score,
                                                         t.vulnerability).call)
        elif t.can_claim(who):
            t.claim(who, at_once=True)
        else:
            t.play_card(who, rng.choice(t.play.legal_cards()))
    room.record_result()
    return json.loads(json.dumps(room._to_save[0][1]))


@pytest.fixture(scope="module")
def board() -> dict:
    return next(rec for rec in map(played, range(1, 20)) if rec["contract"])


def test_boards_really_played_pass():
    for seed in range(1, 9):
        check_board(played(seed, "rubber" if seed % 2 else "duplicate"))


def _set(**kw):
    return lambda r: r.update(kw)


@pytest.mark.parametrize("spoil", [
    _set(seat=[]), _set(seat=""), _set(seat="NE"), _set(seat=None), _set(hands={}), _set(hands={s: "" for s in "NESW"}),
    lambda r: r["hands"].update(N=r["hands"]["S"]), _set(dealer="X"), _set(vulnerability="All"),
    _set(calls=["P"]), _set(calls=["1S", "1C", "P", "P", "P"]), _set(contract=None), _set(contract="4S"),
    lambda r: r["contract"].update(level=9), lambda r: r["play"].reverse(), lambda r: r["play"].append(["N", "SA"]),
    _set(play=[["N"]]), _set(play=None), _set(declarer_tricks=14), _set(declarer_tricks="9"), _set(score_ns=True),
    _set(board=0), _set(board=True), _set(finished_at=float("nan")), _set(finished_at="x"), _set(room=["a"]),
    _set(room="../x"), _set(review=[1])])
def test_boards_that_couldnt_be_played_are_refused(board, spoil):
    rec = copy.deepcopy(board)
    check_board(rec)
    spoil(rec)
    with pytest.raises((ValueError, KeyError)):
        check_board(rec)


def test_a_bad_board_isnt_saved(client, board):  # noqa: F811
    me, _ = sign_up(client, "Avery")
    for bad in ({"hands": {}}, {"seat": []}, {"review": {"play": {"cards": [1]}}}, {"below_before": 7}):
        r = client.post("/api/me/offline-boards", json={"boards": [{**board, **bad}]}, headers=auth(me["token"]))
        assert r.status_code == 400, bad
    r = client.post("/api/me/offline-boards", json={"drop": [{**board, "board": "1"}]}, headers=auth(me["token"]))
    assert r.status_code == 400
    assert server.accounts.boards(me["user"]["id"]) == []


def test_a_bad_board_saved_before_doesnt_stop_the_others(client, monkeypatch, board):  # noqa: F811
    bad = {"board": 1, "finished_at": "x", "seat": [], "hands": {s: "" for s in "NESW"}, "calls": ["1C"],
           "review": {"bidding": 5}}
    monkeypatch.setattr(idle, "play_replay", lambda rec, run: {"imps": 0, "bidding_imps": 0, "play_imps": 0})
    accounts = FakeAccounts({"a": {"bad": bad, "k": _second_rec()}})
    assert asyncio.run(idle.replays_pass(accounts, pause=0)) == 1
    assert asyncio.run(idle.real_play_pass(accounts, pause=0)) == 0
    assert backfill.looked_at(backfill.needs, bad, False) is False
    me, _ = sign_up(client, "Avery")  # and My stats still counts the good ones
    server.store.put("boards", me["user"]["id"], "bad", bad)
    server.store.put("boards", me["user"]["id"], "good", board)
    assert [f["key"] for f in server.accounts.facts(me["user"]["id"])] == ["good"]


def test_a_carried_table_needs_a_real_deal():
    rooms, room = Rooms(), Room("HOME")
    _, token = room.join("Pat", None, None)
    room.new_board()
    snap = room.snapshot()
    snap["table"]["hands"]["N"] = snap["table"]["hands"]["S"]
    with pytest.raises(ValueError):
        rooms.carry_back(snap, token, None)


def test_a_phones_copy_doesnt_replace_a_table_with_other_people():
    rooms = Rooms()
    room = rooms.create()
    _, token = room.join("Pat", None, None, "u1")
    room.new_board()
    snap = room.snapshot()
    room.join("Kim", None, None, "u2")  # sat down since, and nobody has it open just now
    with pytest.raises(ValueError):
        rooms.carry_back(snap, token, "u1")
    assert rooms.rooms[room.code] is room and len(room.players) == 2


def test_a_carried_table_is_saved_right_away(client, monkeypatch):  # noqa: F811
    saved = []
    monkeypatch.setattr(server.rooms, "_save_soon", lambda: _note(saved))
    room = Room("HOME")
    _, token = room.join("Pat", None, None)
    room.new_board()
    with client:
        r = client.post("/api/rooms/carry", json={"snap": room.snapshot(), "token": token})
        assert r.status_code == 200, r.text
        client.get("/api/config")
    assert saved


async def _note(saved):
    saved.append(1)


def test_a_save_that_started_before_signing_out_others_cant_undo_it(client):  # noqa: F811
    me, _ = sign_up(client, "Avery")
    old = me["token"]
    stale = server.accounts.user(me["user"]["id"])  # read by something still working
    new = client.post("/api/me/sign-out-others", headers=auth(old)).json()["token"]
    server.accounts.save_user(stale)
    assert client.get("/api/me", headers=auth(old)).status_code == 401
    assert client.get("/api/me", headers=auth(new)).status_code == 200


def test_the_number_on_accounts_from_before_still_counts(tmp_path):
    accounts = Accounts(SqliteStore(tmp_path / "a.db", durable=True))
    accounts.store.put("users", "u", "abc", {"name": "Avery", "gen": 3})
    assert accounts.user_for(accounts.make_token("abc", gen=3)) and not accounts.user_for(accounts.make_token("abc"))
    fresh = accounts.sign_out_others(accounts.user("abc"))
    assert accounts.user_for(fresh) and not accounts.user_for(accounts.make_token("abc", gen=3))
    # an older backup put back doesn't sign the other phones in again
    load(accounts.store, {"tables": {"users": [{"pk": "u", "rk": "abc", "data": {"name": "Avery", "gen": 3}},
                                               {"pk": "gen", "rk": "abc", "data": {"gen": 3}}]}})
    assert accounts.user_for(fresh) and not accounts.user_for(accounts.make_token("abc", gen=3))
    accounts.store.put("codes", "code", "X", {"user": "abc"})
    accounts.save_user({**accounts.user("abc"), "friend_code": "X"})
    accounts.remove_user("abc")
    assert accounts.store.query("users", "gen") == []


def test_signing_out_stops_this_phones_notifications(client):  # noqa: F811
    me, _ = sign_up(client, "Avery")
    here, there = "https://web.push.apple.com/here", "https://web.push.apple.com/there"

    def ends():
        return [s["endpoint"] for s in server.accounts.user(me["user"]["id"])["push"]]

    def on(token):
        for e in (here, there):
            client.post("/api/me/push", json={"subscription": {"endpoint": e, "keys": {}}}, headers=auth(token))

    on(me["token"])
    new = client.post("/api/me/sign-out-others", json={"endpoint": here}, headers=auth(me["token"])).json()["token"]
    assert ends() == [here]
    on(new)
    assert client.post("/api/me/push/stop", json={"endpoint": here}, headers=auth(new)).status_code == 200
    assert ends() == [there]
    assert client.post("/api/me/push/stop", json={"endpoint": there}).status_code == 401


def test_garbled_tokens_are_just_refused(client):  # noqa: F811
    for token in ("a.1.é", "a.1.\udcff", "a.x.0", "ai1.a.b.1.é", "..", "é"):
        assert server.accounts.user_for(token) is None
        assert server.connector.user_for(token) is None
    r = client.get("/api/me", headers={"Authorization": "Bearer a.1.é".encode("latin-1")})
    assert r.status_code == 401


def test_a_request_sent_in_pieces_is_counted():
    c = TestClient(server.app)
    pieces = lambda n: (b"x" * 1024 for _ in range(n))  # noqa: E731
    head = {"content-type": "application/json"}
    for path in ("/api/feedback", "/oauth/register"):
        r = c.post(path, content=pieces(MAX_BODY // 1024 + 5), headers=head)
        assert r.status_code == 413, path
    assert c.post("/api/feedback", content=pieces(5), headers=head).status_code != 413


def test_wrong_table_codes_in_invites_count_too(client, monkeypatch):  # noqa: F811
    me, _ = sign_up(client, "Avery")
    monkeypatch.setattr(server.limiter, "enabled", True)
    monkeypatch.setattr(server.limiter, "misses", {})
    monkeypatch.setattr(server.limiter, "hits", {})
    ask = lambda: client.post("/api/play/invite", json={"room": "ZZZZ", "friend": "x"}, headers=auth(me["token"]))  # noqa: E731
    assert [ask().status_code for _ in range(MAX_MISSES + 1)] == [404] * MAX_MISSES + [429]


def test_ai_apps_nobody_connected_are_forgotten(ai, monkeypatch):  # noqa: F811
    from bridge import connector as module
    me, _ = sign_up(ai, "Avery")
    kept = connect(ai, me["token"])["client_id"]
    store, c = server.store, server.connector

    def age(cid, **kw):
        row = store.get("aiclients", "c", cid)
        row["created"] -= 2 * UNUSED_LIFE
        row.pop("used", None)  # connected before that was noted
        store.put("aiclients", "c", cid, {**row, **kw})

    def register():
        return c.register({"redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]})["client_id"]

    def ids():
        return {k for k, _ in store.query("aiclients", "c")}

    abandoned = register()
    age(kept)
    age(abandoned)
    recent = register()
    assert ids() == {kept, recent} and store.get("aiclients", "c", kept)["used"]
    monkeypatch.setattr(module, "MAX_CLIENTS", 2)
    newest = register()  # full: the oldest nobody connected makes room
    assert ids() == {kept, newest}
    monkeypatch.setattr(module, "MAX_CLIENTS", 1)
    with pytest.raises(module.OAuthError):
        register()
    assert kept in ids()
