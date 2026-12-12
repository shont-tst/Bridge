"""A player's own hints, card odds and second table, worked out on their device at a table on the server."""
import asyncio
import json
import random
import time

from bridge.game import offload
from bridge.game.odds import card_odds, layout_tricks
from bridge.game.room import Room
from bridge.core.auction import Contract


def _to_south_card(room):
    t = room.table
    while t.auction.next_to_call != "S":
        t.make_call(t.auction.next_to_call, "P")
    t.make_call("S", "3N")
    for _ in range(3):
        t.make_call(t.auction.next_to_call, "P")
    while t.controller_to_act() != "S":
        t.play_card(t.controller_to_act(), t.play.legal_cards()[0])
    return t


def _room(seed=4):
    room = Room("OFFL", seed=seed)
    room.join("Ann")
    room.join("Bob")
    room.new_board()
    return room


class Device:
    """A connection whose device does the jobs it's handed (in this process, as the app's engine would)."""

    def __init__(self, room, answer=None):
        self.room, self.helper, self.jobs, self.answer, self.at = room, True, [], answer, {}

    async def __call__(self, msg):
        if msg.get("type") != "work":
            return
        name = offload.pickle.loads(offload.base64.b64decode(msg["job"]))[0]
        self.jobs.append(name)
        self.at.setdefault(name, time.monotonic())
        asyncio.get_running_loop().create_task(self._work(name, msg))  # sending returns at once, as over a socket

    async def _work(self, name, msg):
        # on its own device: here, a thread, so the server's loop carries on meanwhile
        text = await asyncio.to_thread(self.answer, name) if self.answer else await asyncio.to_thread(offload.run, msg["job"])
        if text is not None:
            self.room.device_done(self, {"id": msg["id"], "text": text})


def test_a_job_runs_on_the_device_and_answers_json():
    room = _room()
    t = _to_south_card(room)
    view = t.hint_start("S")
    out = json.loads(offload.run(offload.pack("tricks", view, t.engine, 7, 20)))["ok"]
    assert offload.check_tricks(out, view, 20) == out
    assert out == layout_tricks(view, t.engine, random.Random(7), 20)  # the same as the server works out
    assert json.loads(offload.run("not a job"))["error"]


def test_the_hint_comes_from_the_device():
    async def go():
        room = _room()
        t = _to_south_card(room)
        dev = Device(room)
        room.players["S"].connections.add(dev)
        room.kick_hint()
        hint = await room.hint("S")
        assert dev.jobs == ["hint"] and hint["card"] in t.play.legal_cards() and "decision" in hint

    asyncio.run(go())


def test_a_device_that_answers_nonsense_leaves_the_hint_to_the_server():
    async def go():
        room = _room()
        t = _to_south_card(room)
        bad = json.dumps({"ok": {"first": {"type": "hint", "seat": "S", "card": "SA" if "SA" not in t.play.legal_cards() else "C2"},
                                 "final": {}}})
        dev = Device(room, lambda name: bad)
        room.players["S"].connections.add(dev)
        hint = await room.hint("S")
        assert dev.jobs == ["hint"] and hint["card"] in t.play.legal_cards()

    asyncio.run(go())


def test_a_device_that_says_nothing_leaves_the_hint_to_the_server(monkeypatch):
    monkeypatch.setattr(offload, "HINT_WAIT", 0.05)

    async def go():
        room = _room()
        t = _to_south_card(room)
        dev = Device(room, lambda name: None)
        room.players["S"].connections.add(dev)
        hint = await room.hint("S")
        assert hint["card"] in t.play.legal_cards()

    asyncio.run(go())


def test_only_the_device_handed_a_job_can_answer_it():
    async def go():
        room = _room()
        fut = asyncio.get_running_loop().create_future()
        mine, other = object(), object()
        room._device_jobs[1] = (mine, fut)
        room.device_done(other, {"id": 1, "text": json.dumps({"ok": 5})})
        assert not fut.done()
        room.device_done(mine, {"id": 1, "text": json.dumps({"ok": 5})})
        assert fut.result() == 5

    asyncio.run(go())


def test_card_odds_from_the_devices_layouts_match_the_servers():
    room = _room(2)
    t = room.table
    hands = t.hands
    contract = Contract(3, "N", "S", 0)
    from bridge.core.play import Play
    p = Play.start("S", "N", hands)
    play = []
    for _ in range(6):
        seat, card = p.next_to_play, p.legal_cards()[-1]
        p.play(card)
        play.append((seat, card))
    args = (t.engine, hands, t.dealer, t.vulnerability, ["3N", "P", "P", "P"], contract, play, 4)
    here = card_odds(*args, random.Random(3), 40)
    same = random.Random(3)
    via = card_odds(*args, random.Random(0), 40, tricks_for=lambda v, n: layout_tricks(v, t.engine, same, n))
    assert here == via


def test_check_second_wants_a_sound_result():
    good = {"seat": "S", "contract": {"level": 4, "strain": "H", "declarer": "N", "doubled": 0}, "tricks": 10,
            "play": [["E", "SA"]], "auction": [], "side": 1}
    assert offload.check_second(good, "S") == good
    old = dict(good)
    del old["side"]
    assert offload.check_second(old, "S") is None  # an app on an older engine: the server plays it instead
    assert offload.check_second({**good, "seat": "N"}, "S") is None
    assert offload.check_second({**good, "tricks": 14}, "S") is None
    assert offload.check_second({**good, "play": [["E", "ZZ"]]}, "S") is None
    assert offload.check_second({**good, "contract": {"level": 9, "strain": "H", "declarer": "N"}}, "S") is None


def test_a_whole_board_hands_the_device_its_odds_and_second_table(monkeypatch):
    monkeypatch.setattr(Room, "_wait", lambda self: 0.01)  # the bots play at once

    async def go():
        room = Room("OFFB", seed=3)
        room.join("Ann")
        room.join("Bob")
        room.settings.hints = True
        room.new_board()
        devs = {seat: Device(room) for seat in room.players}
        for seat, dev in devs.items():
            room.players[seat].connections.add(dev)
        t = room.table
        end = time.monotonic() + 300  # by the clock, not a count of turns: a busy machine plays the bots more slowly
        while t.phase != "done":
            assert time.monotonic() < end, "the board didn't finish"
            if t.is_bot_turn():  # the room plays the bots itself, as at a real table
                room.kick_bots()
                await asyncio.sleep(0.05)
                continue
            await asyncio.sleep(0.3)  # the person thinks: their device works out the hint meanwhile
            if t.phase == "done" or t.is_bot_turn():
                continue
            who = t.controller_to_act()
            if t.phase == "bidding":
                msg = {"type": "call", "call": "3N" if not t.auction.calls else "P"}
            else:
                msg = {"type": "play", "card": t.play.legal_cards()[0]}
            await room.handle(who, msg)
        end = time.monotonic() + 300
        while True:  # the review's odds, then the second tables
            review = t.result.review
            if not review.get("odds_pending") and not review.get("second_pending"):
                break
            assert time.monotonic() < end, "the review didn't finish"
            await asyncio.sleep(0.05)
        jobs = {j for dev in devs.values() for j in dev.jobs}
        assert {"hint", "tricks", "second"} <= jobs
        assert set(t.result.review["second"]) == {"S", "N"}
        assert all(s["imps"] is not None for s in t.result.review["second"].values())
        # partners share one second table: one device plays it for both
        assert sum("second" in d.at for d in devs.values()) == 1
        n, s = t.result.review["second"]["N"], t.result.review["second"]["S"]
        assert {**n, "seat": "S"} == s

    asyncio.run(go())
