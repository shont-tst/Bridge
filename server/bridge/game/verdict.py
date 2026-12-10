"""What the review calls a card that cost a trick, from its odds (game/odds.py): the one place every part of the app
(the review, Your mistakes, the AI coach, feedback) reads it from.

- "mistake": another card was the better bet by at least CLEAR points, so a careful player could have seen it.
- "close": another card was better by MARGIN to CLEAR points: a close call, not counted as a mistake.
- "guess": a mistake on the odds, but the better card works that often only if the player also guesses right at
  their next real decision (odds["guess"], worked out after the board): not counted as a mistake either.
- "unlucky": the card played was as good a bet or better; the cards lay badly.

Boards saved before this was written carry a `better` flag set at the old 10-point line, so the gap is worked out
from the percentages here instead.
"""
from __future__ import annotations

MARGIN = 10  # percentage points: a smaller gap between two cards may be sampling noise
CLEAR = 25  # percentage points: a gap at least this big is a Mistake

COUNTED = ("mistake",)  # verdicts that count as the player's mistakes (Your mistakes, the AI coach's tallies)


def gap(c: dict) -> int:
    """How many points better the best card on the odds was than the card played (0 when it was the card played)."""
    o = c.get("odds") or {}
    if not o or o.get("best") == c.get("card"):
        return 0
    return max(0, (o.get("best_pct") or 0) - (o.get("played") or 0))


def verdict(c: dict) -> str | None:
    """"mistake", "close", "guess" or "unlucky" for a costly card with odds; None without odds."""
    if not c.get("odds"):
        return None
    g = gap(c)
    if g >= CLEAR:
        return "guess" if c["odds"].get("guess") else "mistake"
    return "close" if g >= MARGIN else "unlucky"


def is_mistake(c: dict) -> bool:
    return verdict(c) == "mistake"
