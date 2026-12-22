"""Real play for a costly call: the review judges a call off the system on 30 deals like the one at the table, both
contracts scored with every card seen (bidpath.average_outcome). This plays them out instead. On deals that fit what
the caller could see, level 10 bots play all four hands of both contracts: the one the table reached and the one the
system's call would have reached on this deal. The review then says how often each made: "On 30 deals played out by
level 10, 5♦ made 28 times and 6NT 11 times."

It takes minutes of the solver's time for each call, so it's worked out in the server's spare time (idle.py), never
while a player waits. It doesn't change the Cost or Helped tag, which stays on the double-dummy average: real play
adds the defenders' and declarer's mistakes, which differ from one bot level to another.
"""
from __future__ import annotations

import random

from ..bidpath import _deal_others
from ..bots.player import BotPlayer
from ..core.auction import Auction, Contract
from ..core.cards import Hand, partner
from .second import YARDSTICK, play_out, side_score

DEALS = 30
VERSION = 1


def _contract(d: dict | None) -> Contract | None:
    return Contract(d["level"], d["strain"], d["declarer"], int(d.get("doubled") or 0)) if d else None


def real_play(engine, hands: dict[str, Hand], dealer: str, calls: list[str], index: int, system_calls: list[str],
              system_contract: dict | None, vulnerability: str, below: dict | None, signals: str | None, leads: bool,
              rng: random.Random, n: int = DEALS) -> dict | None:
    """Both contracts played out by level 10 on up to n deals that fit what the caller could see. `system_calls` are
    the calls from the system's call on (the outcome's system_auction). Returns {"v", "deals", "mine": {"contract",
    "made", "points"}, "system": {...}}: "made" counts the deals where the contract made (None for a passed-out
    auction) and "points" is the caller's side's average score. None if no deal could be played."""
    before = Auction(dealer, list(calls[:index]))
    seat = before.next_to_call
    infer = {s: engine.infer(before, s) for s in "NESW" if s != seat}
    table = Auction(dealer, list(calls))
    system = Auction(dealer, list(calls[:index]) + list(system_calls))
    sides = {"mine": (table.contract(), table), "system": (_contract(system_contract), system)}
    tally = {k: {"contract": c.to_dict() if c else None, "made": 0 if c else None, "points": 0} for k, (c, _) in sides.items()}
    played = 0
    for others in _deal_others(seat, hands[seat], infer, rng, n):
        deal = {seat: hands[seat], **others}
        done: dict[tuple, tuple[int, int]] = {}  # the same contract both ways is played once
        for k, (contract, auction) in sides.items():
            if contract is None:
                continue
            key = (contract.level, contract.strain, contract.declarer, contract.doubled)
            if key not in done:
                bots = {s: BotPlayer(engine, YARDSTICK, seed=rng.randrange(2 ** 31)) for s in "NESW"}
                # declarer plays dummy's cards, as at a table of bots
                play, _ = play_out(deal, auction, contract, vulnerability,
                                   lambda s: bots[contract.declarer if s == partner(contract.declarer) else s], signals, leads)
                tricks = play.declarer_tricks()
                done[key] = (tricks, side_score(contract, tricks, vulnerability, seat, below))
            tricks, points = done[key]
            tally[k]["made"] += tricks >= contract.level + 6
            tally[k]["points"] += points
        played += 1
    if not played:
        return None
    for t in tally.values():
        t["points"] = round(t["points"] / played)
    return {"v": VERSION, "deals": played, **tally}
