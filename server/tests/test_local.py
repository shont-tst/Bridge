"""The table in the app (bridge/local.py): the same game the server runs, spoken to as a WebSocket would be."""
import asyncio
import json

import pytest

from bridge.game import room as room_mod
from bridge.local import HelperExecutor, InlineExecutor, LocalHost, helper_run


@pytest.fixture(autouse=True)
def _quick_bots(monkeypatch):
    monkeypatch.setattr(room_mod, "BOT_DELAY", 0)


class Phone:
    """What the app sees on one connection."""

    def __init__(self):
        self.got: list[dict] = []

    def last(self, kind: str) -> dict | None:
        return next((m for m in reversed(self.got) if m.get("type") == kind), None)


def _host(helper=False, **kw):
    phones: dict[int, Phone] = {}
    saved: list[dict] = []
    jobs: list[str] = []
    host = None

    def to_helper(n: int, call: bytes) -> None:
        """The helper is another engine in another worker: here, the same process a moment later."""
        import pickle
        fn, args = pickle.loads(call)
        jobs.append((args[1] if len(args) > 1 and callable(args[1]) else fn).__name__)
        asyncio.get_running_loop().call_soon(lambda: host.helper_done(n, helper_run(call)))

    def post(conn: int, text: str) -> None:
        msg = json.loads(text)
        if conn == 0:
            saved.append(msg)
        else:
            phones.setdefault(conn, Phone()).got.append(msg)

    host = LocalHost(post, helper=to_helper if helper else None, **kw)
    if helper:
        return host, phones, saved, jobs
    return host, phones, saved


async def _settle(host: LocalHost) -> None:
    """Let the bots finish whatever they're doing."""
    for _ in range(400):
        task = host.room._bot_task
        if not (task and not task.done()) and not (host.room._odds_task and not host.room._odds_task.done()):
            return
        await asyncio.sleep(0)
    await asyncio.sleep(0.01)


def test_inline_executor_runs_at_once():
    f = InlineExecutor().submit(lambda a, b: a + b, 2, 3)
    assert f.done() and f.result() == 5
    bad = InlineExecutor().submit(lambda: 1 / 0)
    assert isinstance(bad.exception(), ZeroDivisionError)


def test_a_solo_board_is_played_and_handed_back_for_the_account():
    async def go():
        host, phones, saved = _host(settings={"difficulty": 3, "scoring": "duplicate"})
        await host.receive(1, json.dumps({"type": "join", "name": "Avery", "solo": True,
                                          "user": {"id": "u1", "name": "Avery"}}))
        me = phones[1]
        assert me.last("joined")["seat"] == "S"
        room = host.room
        assert room.settings.solo and room.players["S"].user == "u1"
        assert room.ahead is False  # nothing worked out before it's asked for
        for _ in range(200):
            await _settle(host)
            t = room.table
            if t.phase == "done":
                break
            seat = t.controller_to_act()
            if t.phase == "bidding":
                await host.receive(1, json.dumps({"type": "call", "call": t.hint(seat)["call"]}))
            else:
                await host.receive(1, json.dumps({"type": "play", "card": t.play.legal_cards()[0]}))
        await _settle(host)
        assert room.table.phase == "done"
        state = me.last("state")
        assert state["table"]["board"] == 1 and state["you"] == "S"
        boards = [b for m in saved for b in m.get("boards", [])]
        assert boards and boards[0]["user"] == "u1" and boards[0]["rec"]["board"] == 1
        assert saved[-1]["snap"]["code"] == room.code  # the table to keep on the phone

    asyncio.run(go())


def test_the_table_carries_on_from_a_snapshot():
    async def go():
        host, phones, saved = _host()
        await host.receive(1, json.dumps({"type": "join", "name": "Pat", "solo": True}))
        token = phones[1].last("joined")["token"]
        await _settle(host)
        t = host.room.table
        while t.phase == "bidding" and not t.is_bot_turn():
            await host.receive(1, json.dumps({"type": "call", "call": t.hint(t.controller_to_act())["call"]}))
            await _settle(host)
        snap = json.loads(host.snapshot())
        again, phones2, _ = _host(snapshot=snap)
        await again.receive(7, json.dumps({"type": "join", "name": "Pat", "token": token}))
        assert phones2[7].last("joined")["seat"] == "S"
        assert again.room.table.actions == host.room.table.actions
        assert again.room.ahead is False

    asyncio.run(go())


def test_a_partner_joins_and_errors_go_to_the_phone_that_asked():
    async def go():
        host, phones, _ = _host()
        await host.receive(1, json.dumps({"type": "join", "name": "Avery"}))
        await host.receive(2, json.dumps({"type": "join", "name": "Casey", "seat": "N"}))
        assert phones[2].last("joined")["seat"] == "N"
        assert set(host.room.players) == {"S", "N"}
        await host.receive(2, json.dumps({"type": "play", "card": "SA"}))
        assert phones[2].last("error") and not phones[1].last("error")
        await host.receive(1, json.dumps({"type": "ping"}))
        assert phones[1].last("pong")["rev"] == host.room.rev
        await host.close(2)
        assert not host.room.players["N"].connections

    asyncio.run(go())


def _like_the_browser(loop: asyncio.AbstractEventLoop) -> None:
    """Pyodide's event loop: executors are ignored, and run_in_executor runs the call at once, in place."""
    def run_in_executor(executor, fn, *args):
        f = loop.create_future()
        try:
            f.set_result(fn(*args))
        except BaseException as exc:
            f.set_exception(exc)
        return f
    loop.run_in_executor = run_in_executor
    loop.set_default_executor = lambda executor: None


@pytest.mark.parametrize("browser", [False, True])
def test_the_helper_works_out_hints_and_odds_ahead_without_holding_up_the_game(browser):
    async def go():
        if browser:
            _like_the_browser(asyncio.get_running_loop())
        host, phones, saved, jobs = _host(helper=True, settings={"difficulty": 3, "scoring": "duplicate"})
        assert isinstance(host.executor, HelperExecutor) and host.room.ahead
        await host.receive(1, json.dumps({"type": "join", "name": "Pat", "solo": True}))
        room = host.room
        asked = False
        for _ in range(300):
            await _settle(host)
            for _ in range(50):  # let the helper's answers come back
                await asyncio.sleep(0)
            t = room.table
            if t.phase == "done":
                break
            seat = t.controller_to_act()
            if t.phase == "bidding":
                await host.receive(1, json.dumps({"type": "call", "call": t.hint(seat)["call"]}))
            elif not asked:
                asked = True
                await host.receive(1, json.dumps({"type": "ping"}))  # the table answers while the hint thinks
                await host.receive(1, json.dumps({"type": "hint"}))
                await host.receive(1, json.dumps({"type": "ping"}))
                assert phones[1].last("pong")
                for _ in range(200):
                    await asyncio.sleep(0)
                    if phones[1].last("hint"):
                        break
                assert phones[1].last("hint")["card"]
            else:
                await host.receive(1, json.dumps({"type": "play", "card": t.play.legal_cards()[0]}))
        for _ in range(200):
            await _settle(host)
            await asyncio.sleep(0)
        assert room.table.phase == "done"
        assert "card_hint_first" in jobs and "odds_ahead" in jobs and "second_table" in jobs
        assert not room.table.result.review.get("odds_pending")
        assert room.table.result.review["second"]["S"]["level"] == 10  # the second table, played in the helper

    asyncio.run(go())


def test_a_hint_for_a_card_already_played_is_dropped_before_it_starts():
    sent = []
    ex = HelperExecutor(lambda n, call: sent.append(n))
    from bridge.game.room import at
    from bridge.game.table import card_hint_first as card_hint
    from bridge.solver import HINT, WARM, Job
    stale, tapped = Job(WARM), Job(WARM)
    first = ex.submit(at, Job(WARM), card_hint, None, None, None)
    a = ex.submit(at, stale, card_hint, None, None, None)
    b = ex.submit(at, tapped, card_hint, None, None, None)
    assert sent == [1] and not first.done()
    stale.cancel()
    tapped.priority = HINT
    import pickle
    ex.done(1, pickle.dumps((True, "first")))
    assert first.result() == "first" and a.exception() is not None and sent == [1, 3]
    ex.done(3, pickle.dumps((True, "tapped")))
    assert b.result() == "tapped"


def test_feedback_from_the_table_gets_its_report_from_the_phone():
    async def go():
        host, phones, _ = _host(settings={"difficulty": 3})
        await host.receive(1, json.dumps({"type": "join", "name": "Avery", "solo": True}))
        board = host.room.table.board
        rep = json.loads(host.report(json.dumps({"board": {"room": "HOME", "board": board}})))
        assert rep["about"]["board"] == board and len(rep["about"]["hands"]) == 4
        assert "error" in json.loads(host.report(json.dumps({"board": {"board": 999}})))
    asyncio.run(go())


def test_the_reviews_odds_go_to_the_helper():
    from bridge.game.room import review_odds
    from bridge.local import AHEAD
    assert review_odds in AHEAD  # seconds of work after a board that the next board's calls mustn't wait for


def test_a_helper_that_stops_answering_leaves_the_work_to_the_game(monkeypatch):
    """A browser can stop the helper's worker without a word (an iPad short of memory): a tapped hint mustn't wait for
    it forever."""
    import bridge.local as local
    monkeypatch.setattr(local, "HELPER_WAIT", 0.05)

    async def go():
        sent = []
        ex = HelperExecutor(lambda n, call: sent.append(n))  # a helper that never answers
        from bridge.game.room import at
        from bridge.solver import WARM, Job
        a = ex.submit(at, Job(WARM), local.averages_ahead, None)  # odd arguments: it fails, but it does come back
        b = ex.submit(at, Job(WARM), local.card_hint_first, None, None, None)
        assert sent == [1] and not a.done() and not b.done()
        await asyncio.sleep(0.1)
        assert a.done() and b.done() and ex.gone and ex.busy is None and not ex.waiting
        c = ex.submit(at, Job(WARM), local.card_hint_first, None, None, None)  # from now on, done here at once
        assert c.done() and sent == [1]
        ex.done(1, b"late")  # the helper waking up later changes nothing

    asyncio.run(go())


def test_feedback_from_the_table_says_what_the_background_engine_is_doing():
    async def go():
        host, phones, saved, jobs = _host(helper=True, settings={"difficulty": 3})
        await host.receive(1, json.dumps({"type": "join", "name": "Pat", "solo": True}))
        about = json.loads(host.report(json.dumps({"board": {"board": host.room.table.board}})))["about"]
        assert "helper" in about
        from bridge.feedback import about_details, clean_report
        assert "**Background engine:**" in about_details(clean_report(about))

    asyncio.run(go())


def test_a_helper_whose_engine_fails_hands_its_work_back_at_once():
    """The helper's Python itself failed (say DDS ran out of memory in the browser): the game takes over straight away,
    rather than waiting for an answer that will never come."""
    import bridge.local as local

    async def go():
        sent = []
        ex = HelperExecutor(lambda n, call: sent.append(n))
        from bridge.game.room import at
        from bridge.solver import WARM, Job
        a = ex.submit(at, Job(WARM), local.card_hint_first, None, None, None)
        b = ex.submit(at, Job(WARM), local.card_hint_first, None, None, None)
        ex.failed(sent[0], "RuntimeError: memory access out of bounds")
        assert a.done() and b.done() and ex.gone and "out of bounds" in ex.why

    asyncio.run(go())


def test_work_that_cant_be_handed_to_the_helper_is_done_here():
    """Handing a job to the helper failed (the page's bridge to it broke): the game does the work, rather than
    leaving a hint waiting for good."""
    import bridge.local as local

    async def go():
        def broken(n, call):
            raise TypeError("call.toJs is not a function")
        ex = HelperExecutor(broken)
        from bridge.game.room import at
        from bridge.solver import WARM, Job
        local.AHEAD.add(len)  # any job the helper would do
        try:
            f = ex.submit(at, Job(WARM), len, "abc")
            assert f.done() and f.result() == 3 and ex.gone and "toJs" in ex.why
        finally:
            local.AHEAD.discard(len)

    asyncio.run(go())


@pytest.mark.parametrize("browser", [False, True])
def test_the_self_check_says_whether_helper_work_runs_in_the_helper(browser):
    import bridge.local as local

    async def go():
        loop = asyncio.get_running_loop()
        if browser:
            _like_the_browser(loop)
        host = None

        def to_helper(n, call):
            def run():
                local.ROLE = "helper"  # as in the helper's own worker
                try:
                    answer = helper_run(call)
                finally:
                    local.ROLE = "game"
                host.helper_done(n, answer)
            loop.call_soon(run)

        host = LocalHost(lambda conn, text: None, helper=to_helper, settings={"difficulty": 3})
        out = json.loads(await host.self_check())
        assert out["ok"] and out["where"] == "helper"
        bare = LocalHost(lambda conn, text: None, settings={"difficulty": 3})
        assert json.loads(await bare.self_check()) == {**json.loads(await bare.self_check()), "ok": False, "why": "no helper on this device"}

    asyncio.run(go())


def test_the_self_check_fails_when_helper_work_runs_in_place():
    """What the check exists to catch: on a loop like the browser's, without LocalHost sending the work on itself."""
    import bridge.local as local

    async def go():
        loop = asyncio.get_running_loop()
        host = LocalHost(lambda conn, text: None, helper=lambda n, call: None, settings={"difficulty": 3})
        _like_the_browser(loop)  # put back what LocalHost replaced: work runs in place again
        out = json.loads(await host.self_check())
        assert not out["ok"] and out["where"] == "game" and "game's own engine" in out["why"]

    asyncio.run(go())
