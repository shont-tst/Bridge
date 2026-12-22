"""What the review adds for boards saved before it existed, worked out once in the background: the second table
(game/second.py), and the Why lines, Needs a guess and rules of thumb on costly cards (`fill_reviews`).

After a start, every saved board without a second table, or with one played before level 10 sat in the partner's seat
too (no `side`), gets one, oldest player first, a board at a time at the
solver's lowest urgency with a pause between boards, so tables in play aren't held up. A board done is saved with it
(`review.second`), so a restart carries on where it stopped, and once every board has one, a config row
(`second_backfill`) skips the scan. A board that can't be replayed is saved with an empty one, so it isn't tried again.
Old boards are replayed with today's bots, at the strength the table had then.
"""
from __future__ import annotations

import asyncio
import logging
import os
import random

from .bidding.conventions import make_engine
from .bidding.partscore import Score
from .bots.reasons import review_reason
from .core.auction import Contract
from .core.cards import SEATS, Hand, partner
from .game.odds import _judge
from .game.second import fill_split, second_table
from .load import timings
from .stats import board_facts, rebuild_part_scores

log = logging.getLogger("bridge.backfill")
DONE = ("config", "cfg", "second_backfill_side")  # a new name, so boards played with the old yardstick are replayed
FILLED = ("config", "cfg", "review_fill")
PAUSE = 2.0  # seconds between boards


def looked_at(check, rec, no):
    """check(rec), or `no` for a record it can't read: one bad board must never stop the others being done."""
    try:
        return check(rec)
    except Exception as exc:  # noqa: BLE001
        log.warning("skipped saved boards that can't be read: %s", exc)
        return no


def needs(rec: dict) -> bool:
    review = rec.get("review")
    if not (isinstance(review, dict) and "error" not in review and bool(rec.get("hands")) and not rec.get("tutorial")
            and rec.get("seat") in SEATS):
        return False
    if "second" not in review:
        return True
    mine = review["second"].get(rec["seat"]) if isinstance(review["second"], dict) else None
    return isinstance(mine, dict) and bool(mine) and "side" not in mine  # an empty one was tried and couldn't be


def replay(rec: dict, run: int = 0) -> dict:
    """The second table for one saved board, from what the record kept. `run` above 0 plays it again with other
    random choices for the bots (idle.py)."""
    seat = rec["seat"]
    engine = make_engine(set(rec["conventions"]) if "conventions" in rec else None)
    hands = {s: Hand.from_pbn(h) for s, h in rec["hands"].items()}
    vul = rec.get("vulnerability") or "None"
    below = rec.get("below_before") if rec.get("scoring") == "rubber" else None
    score = Score.from_rubber(below, vul) if below is not None else None
    c = rec.get("contract")
    contract = Contract(c["level"], c["strain"], c["declarer"], int(c.get("doubled") or 0)) if c else None
    people = set(SEATS) - set(rec.get("bots") or [])
    return second_table(engine, hands, rec.get("dealer") or "N", vul, score, seat, people | {seat},
                        int(rec.get("difficulty") or 6), rec.get("signals"), rec.get("leads", True), below, contract,
                        int(rec.get("declarer_tricks") or 0),
                        random.Random(f"{rec.get('finished_at')}-{rec.get('room')}-{rec.get('board')}-{seat}"
                                      + (f"-{run}" if run else "")))


async def run(accounts, pause: float = PAUSE) -> int:
    """Fill in every saved board's second table. Returns how many boards it did."""
    store = accounts.store
    if await asyncio.to_thread(store.get, *DONE):
        return 0
    with timings.working("Second tables for saved boards"):  # for the Admin page's Load tab
        loop = asyncio.get_running_loop()
        done = 0
        for user in await asyncio.to_thread(accounts.all_users):
            uid = user["id"]
            records = await asyncio.to_thread(accounts.boards, uid)
            looked_at(rebuild_part_scores, records, None)  # boards saved before 1.93 didn't keep the rubber's part score
            for rec in reversed(records):  # oldest first
                if not looked_at(needs, rec, False):
                    continue
                key = rec.pop("key")
                try:
                    out = await loop.run_in_executor(None, replay, rec)
                    rec["review"]["second"] = {rec["seat"]: out}
                    fill_split(rec)
                except Exception as exc:  # not again: an empty one says it was tried
                    log.warning("could not play the second table for %s %s: %s", uid, key, exc)
                    rec["review"]["second"] = {}
                await asyncio.to_thread(accounts.update_board, uid, key, rec)
                done += 1
                await asyncio.sleep(pause)
        await asyncio.to_thread(store.put, *DONE, {"boards": done})
        log.info("second tables worked out for %d saved boards", done)
        return done


def needs_fill(rec: dict) -> bool:
    review = rec.get("review")
    cards = ((review or {}).get("play") or {}).get("cards") if isinstance(review, dict) else None
    return (bool(cards) and "filled" not in review and bool(rec.get("hands")) and bool(rec.get("contract"))
            and bool(rec.get("play")) and not rec.get("tutorial"))


def fill(rec: dict) -> int:
    """Give a saved board's costly cards what later reviews work out when the board ends: the Why line (a winner an
    opponent ruffed, bots/reasons.py) and, for a person's Mistake, whether the better card needed a later guess and
    else the rule of thumb it broke (odds._judge). Cards that already have them are left alone. Returns how many
    cards gained something."""
    k = rec["contract"]
    contract = Contract(k["level"], k["strain"], k["declarer"], int(k.get("doubled") or 0))
    hands = {s: Hand.from_pbn(h) for s, h in rec["hands"].items()}
    play = [tuple(x) for x in rec["play"]]
    people = set(SEATS) - set(rec.get("bots") or [])
    engine = make_engine(set(rec["conventions"]) if "conventions" in rec else None)
    rng = random.Random(f"fill-{rec.get('finished_at')}-{rec.get('room')}-{rec.get('board')}")
    cards = rec["review"]["play"]["cards"]
    added = 0
    for i, c in enumerate(cards[:len(play)]):
        before = ("why" in c, "rule" in c, "guess_pct" in (c.get("odds") or {}))
        if c.get("lost", 0) > 0 and "why" not in c:
            try:
                if why := review_reason(hands, play, i, contract.strain, partner(contract.declarer)):
                    c["why"] = why
            except Exception:  # noqa: BLE001  extra: never let it stop the pass
                pass
        o = c.get("odds")
        if o and c.get("by") in people and "guess_pct" not in o and "guess" not in o and "rule" not in c:
            _judge(c, i, engine, hands, rec.get("dealer") or "N", rec.get("vulnerability") or "None",
                   list(rec.get("calls") or []), contract, play, rng, lambda fn, *args: fn(*args))
        if before != ("why" in c, "rule" in c, "guess_pct" in (c.get("odds") or {})):
            added += 1
    rec["review"]["filled"] = 1
    return added


async def fill_reviews(accounts, pause: float = PAUSE) -> int:
    """Fill in Why lines, Needs a guess and rules of thumb on every saved board reviewed before they existed, once,
    a board at a time at the solver's lowest urgency. A board done is marked (`review.filled`), so a restart carries
    on, and a config row (`review_fill`) skips the scan once all are done. Returns how many boards it did."""
    store = accounts.store
    if await asyncio.to_thread(store.get, *FILLED):
        return 0
    with timings.working("Review details for saved boards"):  # for the Admin page's Load tab
        loop = asyncio.get_running_loop()
        done = cards = 0
        for user in await asyncio.to_thread(accounts.all_users):
            uid = user["id"]
            for rec in reversed(await asyncio.to_thread(accounts.boards, uid)):
                if not looked_at(needs_fill, rec, False):
                    continue
                key = rec.pop("key")
                try:
                    cards += await loop.run_in_executor(None, fill, rec)
                except Exception as exc:  # not again: marked as tried
                    log.warning("could not fill in the review for %s %s: %s", uid, key, exc)
                    rec["review"]["filled"] = 1
                await asyncio.to_thread(accounts.update_board, uid, key, rec)
                done += 1
                await asyncio.sleep(pause)
        await asyncio.to_thread(store.put, *FILLED, {"boards": done, "cards": cards})
        log.info("review details filled in for %d saved boards (%d cards)", done, cards)
        return done


async def run_all(accounts) -> None:
    """The second tables first, then the review details: one after the other, so they don't share the solver."""
    if os.environ.get("BRIDGE_SECOND_BACKFILL", "1") != "0":
        await run(accounts)
    if os.environ.get("BRIDGE_REVIEW_FILL", "1") != "0":
        await fill_reviews(accounts)
