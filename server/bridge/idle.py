"""Work for the server's spare time: extras for the review that take too long to work out while anyone waits.

- Unfinished reviews: a restart just after a board cuts off its review's odds and second table, which are then worked
  out here (`finish`).
- Second table replays: each board's second table is played again until there are RUNS in all, and the review and
  My stats use their average IMPs (game/second.py `average`), since one replay can swing on one lucky lead.
- Real play for costly calls (game/realplay.py): each call off the system that cost on average is played out by
  level 10 on 30 deals like the one at the table.
- New deals for the weekly note (weekly.py, drills.py): when a player's note this week is a rule of thumb, new deals
  where breaking it is a Mistake, for its practice.

Newest boards first, so a board played in the evening usually has them by morning.

It runs whenever the server has nothing more urgent to do, not at a set hour: before each step it waits until the
solver has nothing else waiting or running (`solver.busy`), and its solver calls go at the lowest urgency
(`solver.IDLE`), in small pieces, so a bot's card or a hint never waits behind more than one piece. Each piece also
waits until nothing more urgent has used the solver for a moment (`solver.QUIET`), so its own thinking between pieces
doesn't slow a table, and the speed check pauses it altogether (`solver.hold`). A step done is
saved with the board, so a restart carries on where it stopped. The Load tab on the Admin page shows when it ran
(`timings.working`) and how much is still waiting (`waiting`). BRIDGE_IDLE_WORK=0 turns it off.
"""
from __future__ import annotations

import asyncio
import logging
import os
import random
import time

import datetime as dt

from . import backfill, drills, solver
from .bidpath import costly
from .bidding.conventions import make_engine
from .bidding.partscore import Score
from .core.auction import Contract
from .core.cards import SEATS, Hand
from .game.realplay import VERSION as REAL_VERSION
from .game.realplay import real_play
from .game.review import solve_undone
from .game.room import review_odds
from .game.second import RUNS, add_split, average, fill_split, run_of
from .load import timings
from .weekly import note

log = logging.getLogger("bridge.idle")
UNFINISHED = "Unfinished reviews"
REAL = "Real play for costly calls"
REPLAYS = "Second table replays"
DRILLS = "New deals for this week"
CHECK = 5.0  # seconds between looks while the server is busy
REST = 1800.0  # seconds before looking for new work once everything is done
PAUSE = 2.0  # seconds between steps
CUT_OFF = 3600.0  # a review still not finished this many seconds after its board won't be by its table

waiting: dict[str, int] = {}  # job: steps still to do, for the Load tab


def costly_calls(rec: dict) -> list[dict]:
    """The board's calls off the system that the review lists as costly (bidpath.costly) and haven't been played
    out yet."""
    review = rec.get("review")
    if not (isinstance(review, dict) and "error" not in review and len(rec.get("hands") or {}) == 4
            and rec.get("calls") and not rec.get("tutorial") and rec.get("seat") in SEATS):
        return []
    out = []
    for b in review.get("bidding") or []:
        o = b.get("outcome")
        if not (o and o.get("avg") and "index" in b and b.get("seat") in SEATS and "system_auction" in o):
            continue
        if (o.get("real") or {}).get("v") == REAL_VERSION or o.get("real") == {}:
            continue
        if costly(o, b["seat"]):
            out.append(b)
    return out


def play_call(rec: dict, b: dict) -> dict | None:
    """Real play for one costly call of a saved board, at the solver's lowest urgency (in a worker thread)."""
    engine = make_engine(set(rec["conventions"]) if "conventions" in rec else None)
    hands = {s: Hand.from_pbn(h) for s, h in rec["hands"].items()}
    o = b["outcome"]
    below = rec.get("below_before") if rec.get("scoring") == "rubber" else None
    rng = random.Random(f"real-{rec.get('finished_at')}-{rec.get('room')}-{rec.get('board')}-{b['index']}")
    with solver.job(solver.Job(solver.IDLE)):
        return real_play(engine, hands, rec.get("dealer") or "N", list(rec["calls"]), b["index"],
                         o["system_auction"], o.get("system_contract"), rec.get("vulnerability") or "None", below,
                         rec.get("signals"), rec.get("leads", True), rng)


def when(rec: dict) -> float:
    at = rec.get("finished_at")
    return at if isinstance(at, (int, float)) else 0


async def until_idle() -> None:
    while solver.busy():
        await asyncio.sleep(CHECK)


async def real_play_pass(accounts, pause: float = PAUSE) -> int:
    """Play out every costly call not yet played out, newest boards first. Returns how many calls it did. The same
    board saved for two players at one table is played once and saved for both."""
    todo = []
    for user in await asyncio.to_thread(accounts.all_users):
        for rec in await asyncio.to_thread(accounts.boards, user["id"]):
            for b in backfill.looked_at(costly_calls, rec, []):
                todo.append((when(rec), user["id"], rec["key"], b["index"]))
    todo.sort(key=lambda t: -t[0])
    waiting[REAL] = len(todo)
    if not todo:
        waiting.pop(REAL, None)
        return 0
    loop = asyncio.get_running_loop()
    done: dict[tuple, dict] = {}  # (table, board, call): the answer, for a board two players both saved
    count = 0
    try:
        for _, uid, key, index in todo:
            await until_idle()
            rec = await asyncio.to_thread(accounts.board, uid, key)
            b = next((x for x in costly_calls(rec or {}) if x["index"] == index), None) if rec else None
            if b is not None:
                same = (rec.get("room"), rec.get("board"), rec.get("finished_at"), index)
                if same not in done:
                    with timings.working(REAL):
                        try:
                            done[same] = await loop.run_in_executor(None, play_call, rec, b) or {}
                        except Exception as exc:  # not again: an empty one says it was tried
                            log.warning("could not play out call %s of %s %s: %s", index, uid, key, exc)
                            done[same] = {}
                    count += 1
                # read again before saving, so nothing else saved in the meantime is lost
                rec = await asyncio.to_thread(accounts.board, uid, key)
                b = next((x for x in costly_calls(rec or {}) if x["index"] == index), None) if rec else None
                if b is not None:
                    b["outcome"]["real"] = done[same]
                    await asyncio.to_thread(accounts.update_board, uid, key, rec)
            waiting[REAL] -= 1
            await asyncio.sleep(pause)
    finally:
        waiting.pop(REAL, None)
    return count


def unfinished(rec: dict, now: float | None = None) -> bool:
    """Whether the board's review was cut off: still waiting for its odds or second table long after the board."""
    review = rec.get("review")
    return (isinstance(review, dict) and "error" not in review and len(rec.get("hands") or {}) == 4
            and bool(review.get("odds_pending") or review.get("second_pending"))
            and (time.time() if now is None else now) - when(rec) > CUT_OFF)


def finish(rec: dict) -> None:
    """Works out what a cut-off review still lacks, as its table would have (Room._fill_odds), at the solver's lowest
    urgency (in a worker thread). What can't be worked out is left out, as there."""
    review = rec["review"]
    vul = rec.get("vulnerability") or "None"
    below = rec.get("below_before") if rec.get("scoring") == "rubber" else None
    hands = {s: Hand.from_pbn(h) for s, h in rec["hands"].items()}
    c = rec.get("contract")
    contract = Contract(c["level"], c["strain"], c["declarer"], int(c.get("doubled") or 0)) if c else None
    seed = random.Random(f"odds-{rec.get('finished_at')}-{rec.get('room')}-{rec.get('board')}").random()
    with solver.job(solver.Job(solver.IDLE)):
        if review.get("odds_pending"):
            review_odds(review, make_engine(set(rec["conventions"]) if "conventions" in rec else None), hands,
                        rec.get("dealer") or "N", vul, list(rec.get("calls") or []), contract,
                        [tuple(x) for x in rec.get("play") or []], set(SEATS) - set(rec.get("bots") or []),
                        Score.from_rubber(below, vul) if below is not None else None, below, {}, None, seed)
            if rec.get("undone"):
                solve_undone(hands, rec["undone"])
        if review.get("second_pending") and not review.get("second") and rec.get("seat") in SEATS:
            review["second"] = {rec["seat"]: backfill.replay(rec)}
            fill_split(rec)


async def unfinished_pass(accounts, pause: float = PAUSE) -> int:
    """Finish every review a restart cut off, newest boards first. Returns how many boards it did."""
    todo = []
    for user in await asyncio.to_thread(accounts.all_users):
        for rec in await asyncio.to_thread(accounts.boards, user["id"]):
            if backfill.looked_at(unfinished, rec, False):
                todo.append((when(rec), user["id"], rec["key"]))
    todo.sort(key=lambda t: -t[0])
    if not todo:
        return 0
    waiting[UNFINISHED] = len(todo)
    loop = asyncio.get_running_loop()
    count = 0
    try:
        for _, uid, key in todo:
            await until_idle()
            rec = await asyncio.to_thread(accounts.board, uid, key)
            if rec and unfinished(rec):
                with timings.working(UNFINISHED):
                    try:
                        await loop.run_in_executor(None, finish, rec)
                    except Exception as exc:  # not again: the review stays as far as it got
                        log.warning("could not finish the review for %s %s: %s", uid, key, exc)
                rec["review"]["odds_pending"] = rec["review"]["second_pending"] = False
                # unless the board was removed, or its own table finished it, meanwhile
                there = await asyncio.to_thread(accounts.board, uid, key)
                if there and unfinished(there):
                    await asyncio.to_thread(accounts.update_board, uid, key, rec)
                    count += 1
            waiting[UNFINISHED] -= 1
            await asyncio.sleep(pause)
    finally:
        waiting.pop(UNFINISHED, None)
    return count


def needs_replays(rec: dict) -> bool:
    """Whether the board's second table, for the player who saved it, has fewer than RUNS replays and can have more."""
    review = rec.get("review")
    if not (isinstance(review, dict) and "error" not in review and len(rec.get("hands") or {}) == 4
            and not rec.get("tutorial") and rec.get("seat") in SEATS):
        return False
    s = (review.get("second") or {}).get(rec["seat"]) if isinstance(review.get("second"), dict) else None
    return (isinstance(s, dict) and s.get("imps") is not None and "side" in s and not s.get("runs_tried")
            and len(s.get("runs") or [s]) < RUNS)


def play_replay(rec: dict, run: int) -> dict:
    """The second table played once more (in a worker thread, at the solver's lowest urgency), with its split."""
    with solver.job(solver.Job(solver.IDLE)):
        out = backfill.replay(rec, run)
    c = rec.get("contract")
    contract = Contract(c["level"], c["strain"], c["declarer"], int(c.get("doubled") or 0)) if c else None
    below = rec.get("below_before") if rec.get("scoring") == "rubber" else None
    return add_split(out, contract, rec.get("dd"), rec.get("vulnerability") or "None", below)


async def replays_pass(accounts, pause: float = PAUSE) -> int:
    """Play every board's second table again until it has RUNS replays, newest boards first. Returns how many boards
    it did. Partners at one table share a second table, so a board both saved is played once and saved for both."""
    todo = []
    for user in await asyncio.to_thread(accounts.all_users):
        for rec in await asyncio.to_thread(accounts.boards, user["id"]):
            if backfill.looked_at(needs_replays, rec, False):
                todo.append((when(rec), user["id"], rec["key"]))
    todo.sort(key=lambda t: -t[0])
    if not todo:
        return 0
    waiting[REPLAYS] = len(todo)
    loop = asyncio.get_running_loop()
    done: dict[tuple, tuple[list, bool]] = {}  # (table, board, side): the replays, and whether one failed
    count = 0
    try:
        for _, uid, key in todo:
            rec = await asyncio.to_thread(accounts.board, uid, key)
            if rec and needs_replays(rec):
                second = rec["review"]["second"][rec["seat"]]
                same = (rec.get("room"), rec.get("board"), rec.get("finished_at"), rec["seat"] in "NS")
                if same not in done:
                    runs, failed = list(second.get("runs") or [run_of(second)]), False
                    with timings.working(REPLAYS):
                        while len(runs) < RUNS:
                            await until_idle()
                            try:
                                runs.append(run_of(await loop.run_in_executor(None, play_replay, rec, len(runs))))
                            except Exception as exc:  # not again: keep what there is
                                log.warning("could not replay the second table for %s %s: %s", uid, key, exc)
                                failed = True
                                break
                    done[same] = (runs, failed)
                    count += 1
                runs, failed = done[same]
                # read again before saving, so nothing else saved in the meantime is lost
                rec = await asyncio.to_thread(accounts.board, uid, key)
                if rec and needs_replays(rec):
                    second = rec["review"]["second"][rec["seat"]]
                    second["runs"] = runs
                    if len(runs) > 1:
                        second["average"] = average(runs)
                    if failed:
                        second["runs_tried"] = 1
                    await asyncio.to_thread(accounts.update_board, uid, key, rec)
            waiting[REPLAYS] -= 1
            await asyncio.sleep(pause)
    finally:
        waiting.pop(REPLAYS, None)
    return count


def find_drill(rule: str, seed: str) -> dict | None:
    """One new deal tried for `rule` (drills.find), at the solver's lowest urgency (in a worker thread)."""
    with solver.job(solver.Job(solver.IDLE)):
        return drills.find(rule, random.Random(seed))


async def drills_pass(accounts, pause: float = PAUSE, now: float | None = None) -> int:
    """Make each player's new deals for this week's note, when it is a rule of thumb, until there are drills.NEW
    (or drills.TRIES deals were tried for it), and drop the drills of weeks before last. Returns how many it made."""
    store = accounts.store
    todo = []
    for user in await asyncio.to_thread(accounts.all_users):
        uid = user["id"]
        n = note(await asyncio.to_thread(accounts.facts, uid), now)
        have = await asyncio.to_thread(store.query, "drills", uid)
        if n:
            keep = (dt.date.fromisoformat(n["week"]) - dt.timedelta(days=7)).isoformat()
            for rk, _ in have:
                if rk[:10] < keep:
                    await asyncio.to_thread(store.delete, "drills", uid, rk)
        if not (n and n.get("rule")):
            continue
        tried = await asyncio.to_thread(store.get, "drills", uid, n["week"] + "-tries") or {}
        made = sum(1 for rk, rec in have if rk.startswith(n["week"] + "-") and rec.get("drill") == n["rule"])
        if made < drills.NEW and tried.get(n["rule"], 0) < drills.TRIES:
            todo.append((uid, n, made, tried))
    waiting[DRILLS] = sum(drills.NEW - made for _, _, made, _ in todo)
    if not todo:
        waiting.pop(DRILLS, None)
        return 0
    loop = asyncio.get_running_loop()
    count = 0
    try:
        for uid, n, made, tried in todo:
            rule, week = n["rule"], n["week"]
            while made < drills.NEW and tried.get(rule, 0) < drills.TRIES:
                await until_idle()
                k = tried.get(rule, 0)
                with timings.working(DRILLS):
                    try:
                        rec = await loop.run_in_executor(None, find_drill, rule, f"{uid}-{week}-{rule}-{k}")
                    except Exception as exc:  # noqa: BLE001  that deal is skipped
                        log.warning("could not make a new deal for %s: %s", rule, exc)
                        rec = None
                tried[rule] = k + 1
                if rec:
                    await asyncio.to_thread(store.put, "drills", uid, f"{week}-{rule}-{made}", rec)
                    made += 1
                    count += 1
                    waiting[DRILLS] -= 1
                if rec or tried[rule] % 20 == 0:  # so a restart carries on where it stopped
                    await asyncio.to_thread(store.put, "drills", uid, week + "-tries", tried)
                await asyncio.sleep(pause / 10)
            await asyncio.to_thread(store.put, "drills", uid, week + "-tries", tried)
    finally:
        waiting.pop(DRILLS, None)
    return count


async def run(accounts) -> None:
    """Forever: do what's waiting, then look again later."""
    if os.environ.get("BRIDGE_IDLE_WORK", "1") == "0":
        return
    while True:
        try:
            did = await unfinished_pass(accounts)
            if did:
                log.info("%d reviews cut off by a restart finished", did)
            did = await replays_pass(accounts)
            if did:
                log.info("second tables replayed for %d boards", did)
            did = await real_play_pass(accounts)
            if did:
                log.info("real play worked out for %d costly calls", did)
            did = await drills_pass(accounts)
            if did:
                log.info("%d new deals made for this week's notes", did)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001  spare-time work must never stop the server
            log.exception("spare-time work stopped; trying again later")
        await asyncio.sleep(REST)
