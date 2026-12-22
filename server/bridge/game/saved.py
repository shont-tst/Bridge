"""Is a board or a table that comes from a phone one that could really have been played?

A phone sends the boards it played with no internet, and the table it carried on with. Whatever it sends is checked
here before it is kept: the background jobs, My stats and the review all count on a saved board being whole.
"""
from __future__ import annotations

from ..core.auction import Auction
from ..core.cards import SEATS, Hand, full_deck
from ..core.play import Play

SEAT = tuple(SEATS)  # not the text itself: "" and "NE" are in that
VULNERABLE = ("None", "NS", "EW", "Both")


def deal(hands) -> dict[str, Hand]:
    """Four hands of 13 cards that make up one pack, from {seat: PBN text}. Raises ValueError for anything else."""
    if not isinstance(hands, dict) or set(hands) != set(SEATS) or not all(
            isinstance(h, str) and len(h) <= 40 and h.count(".") == 3 for h in hands.values()):
        raise ValueError("that isn't a deal")
    out = {s: Hand.from_pbn(h) for s, h in hands.items()}
    if any(len(h) != 13 for h in out.values()) or {c for h in out.values() for c in h.cards} != set(full_deck()):
        raise ValueError("that isn't one pack of cards")
    return out


def _whole(x, low: int, high: int) -> bool:
    return isinstance(x, int) and not isinstance(x, bool) and low <= x <= high


def _time(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and 0 < x < 1e11  # false for NaN too


def check_name(rec) -> None:
    """What a saved board is found by: when it ended, its table and its number."""
    if not (isinstance(rec, dict) and _whole(rec.get("board"), 1, 100_000) and _time(rec.get("finished_at"))):
        raise ValueError("that isn't a board")
    room = rec.get("room")
    if room is not None and not (isinstance(room, str) and len(room) <= 12 and (room.isalnum() or not room)):
        raise ValueError("that isn't a table's code")


def check_board(rec) -> None:
    """Raises ValueError unless `rec` is a finished board as a table saves it: a real deal, a player's seat, calls and
    cards that were legal in turn, and the contract and tricks they lead to."""
    check_name(rec)
    hands = deal(rec.get("hands"))
    if rec.get("seat") not in SEAT:
        raise ValueError("that isn't a seat")
    if rec.get("dealer") not in SEAT or rec.get("vulnerability") not in VULNERABLE:
        raise ValueError("that isn't a dealer or vulnerability")
    calls, play = rec.get("calls"), rec.get("play")
    if not isinstance(calls, list) or not all(isinstance(c, str) for c in calls) or not isinstance(play, list):
        raise ValueError("the calls or cards are missing")
    auction = Auction(rec["dealer"])
    for c in calls:
        auction.add(c)  # raises ValueError for a call out of turn or not allowed
    if not auction.is_complete():
        raise ValueError("the bidding didn't end")
    contract = auction.contract()
    if rec.get("contract") != (contract.to_dict() if contract else None):
        raise ValueError("that isn't the contract the bidding reached")
    if not _whole(rec.get("declarer_tricks"), 0, 13) or not _whole(rec.get("score_ns"), -10_000, 10_000):
        raise ValueError("that isn't a result")
    if contract:
        cards = Play.start(contract.declarer, contract.strain, hands)
        for p in play:
            if not (isinstance(p, (list, tuple)) and len(p) == 2 and p[0] == cards.next_to_play):
                raise ValueError("a card was played out of turn")
            cards.play(p[1])
        if cards.is_complete() and cards.declarer_tricks() != rec["declarer_tricks"]:
            raise ValueError("those aren't the tricks taken")
    elif play:
        raise ValueError("no cards are played when everyone passes")
    below = rec.get("below_before")  # the part score, at rubber
    if below is not None and not (isinstance(below, dict) and set(below) == {"NS", "EW"}
                                  and all(_whole(x, 0, 1000) for x in below.values())):
        raise ValueError("that isn't a part score")
    review = rec.get("review")
    if not (review is None or isinstance(review, dict)):
        raise ValueError("that isn't a review")
