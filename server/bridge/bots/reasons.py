"""Why a hint's card or call is the better one, in one short sentence, from facts the player can see.

The odds say how often a card works; these say why, when a fixed check fits: an opponent who has shown out of a
suit and would ruff it, a partner or dummy who can ruff, trumps still to draw, or, for a call, what the call the player
might have made instead shows that their hand doesn't have. A check speaks only when the odds back it (the card it
warns about does clearly worse) and, where a hidden hand matters, only as often as the layouts the odds came from
agree ("would" on most of them, "could" on some). Nothing here knows a hidden card: the hint's layouts are the same
ones its odds come from. When no check fits, the hint shows the odds alone.

A reason is {"text": ..., "seat": ...}: "{seat}" in the text stands for that seat's name, which the app (or the AI
coach) fills in its own way ("Bot East", a player's name, "East").
"""
from __future__ import annotations

from ..bidding.context import Ctx
from ..bidding.evaluation import Eval
from ..bidding.shows import short_pts
from ..core.cards import SEATS, next_seat, partner, rank_value, same_side
from .card_play import _need
from .sampler import shown_voids

SYM = {"S": "♠", "H": "♥", "D": "♦", "C": "♣"}
GAP = 15  # percentage points the card a reason warns about must trail the hint by
LEADS_BY = 10  # points the hint must lead every card of another suit by, for a reason about the hint's own suit
SURE = 80  # % of the layouts for "would" (or "can"); fewer, down to MAYBE, says "could" (or "may")
MAYBE = 30
SWING = 20  # points more often a hint works with the finessed honor onside than off, to call it a finesse
NEAR_HCP = 2  # a call the hand misses by more HCP than this isn't worth a "Not ..." line


def label(card: str) -> str:
    return SYM[card[0]] + ("10" if card[1] == "T" else card[1])


def call_label(call: str) -> str:
    named = {"P": "Pass", "X": "Double", "XX": "Redouble"}
    if call in named:
        return named[call]
    return call[0] + ("NT" if call[1] == "N" else SYM[call[1]])


def _on_lead(view) -> bool:
    return not view.tricks or len(view.tricks[-1][1]) in (0, 4)


def _visible(view, seat: str) -> list[str] | None:
    """A hand the player sees: their own, and dummy once it's down."""
    if seat == view.controller:
        return list(view.own_hand)
    if seat == view.dummy and view.dummy_hand is not None:
        return list(view.dummy_hand)
    return None


def _void(view, voids: dict[str, set[str]], seat: str, suit: str) -> bool:
    """Whether the player can tell `seat` has no cards left in `suit`."""
    cards = _visible(view, seat)
    if cards is not None:
        return not any(c[0] == suit for c in cards)
    return suit in voids[seat]


def _trump_share(view, seat: str, deals: list[dict], idx: list[int]) -> int:
    """In what % of the layouts `idx` `seat` still holds a trump (100 or 0 for a hand the player sees)."""
    cards = _visible(view, seat)
    if cards is not None:
        return 100 if any(c[0] == view.trump for c in cards) else 0
    if not idx:
        return 0
    return round(100 * sum(any(c[0] == view.trump for c in deals[i].get(seat, ())) for i in idx) / len(idx))


def _name(view, seat: str) -> tuple[str, str | None]:
    """How a seat is named from the player's side: ("Dummy", None), ("Partner", None), ("Declarer", None),
    ("Your hand", None), or ("{seat}", seat) for the app to fill in."""
    if seat == view.dummy:
        return "Dummy", None
    if same_side(seat, view.controller):
        return ("Your hand", None) if seat == view.controller else ("Partner", None)
    if seat == view.declarer:
        return "Declarer", None
    return "{seat}", seat


def card_reason(view, choice, card: str, engine=None) -> dict | None:
    """Why `card` (the hint) beats the other choices, when a check fits; else None. `choice` is the hint's CardChoice
    (its layouts, odds and the dealt hands behind them); `engine` reads what partner's calls showed."""
    if not choice.samples or not choice.made or not _on_lead(view):
        return None
    n = choice.samples
    deals = choice.deals if len(choice.deals) == n and len(choice.layouts.get(card, ())) == n else []
    pct = {c: 100 * choice.made.get(c, 0) / n for c in choice.scores}
    declaring = same_side(view.seat, view.declarer)
    suited = view.trump != "N"
    return ((_ruff_danger(view, choice, card, pct, deals, declaring) if suited else None)
            or (_our_ruff(view, card, pct, deals) if suited else None)
            or _finesse(view, choice, card, deals)
            or (None if declaring else _return_lead(view, card, pct))
            or (None if declaring or engine is None else _partners_suit(view, card, pct, engine))
            or (None if declaring or not suited else _cut_ruffs(view, card, pct))
            or (_draw_trumps(view, card, pct) if declaring and suited else None))


def _ruff_danger(view, choice, card, pct, deals, declaring) -> dict | None:
    """Another suit's top card that an opponent who has shown out would ruff: "East is out of ♦ and would ruff your
    ♦Q." With a trump as the hint, declarer is told to draw trumps first."""
    voids = shown_voids(view)
    need = _need(view)
    found = None
    for suit in "SHDC":
        if suit in (view.trump, card[0]):
            continue
        mine = [c for c in choice.scores if c[0] == suit]
        if not mine:
            continue
        x = max(mine, key=rank_value)  # the card the player would be cashing
        gap = pct[card] - pct[x]
        if gap < GAP:
            continue
        fails = [i for i in range(len(deals)) if choice.layouts[x][i] <= need and choice.layouts[card][i] > need]
        for e in SEATS:
            if same_side(e, view.seat) or not _void(view, voids, e, suit):
                continue
            share = _trump_share(view, e, deals, fails or list(range(len(deals))))
            if share >= MAYBE and (found is None or gap > found[0]):
                found = (gap, x, e, share)
    if not found:
        return None
    _, x, e, share = found
    name, seat = _name(view, e)
    whose = "dummy's" if view.seat == view.dummy else "your"
    first = "Draw trumps first. " if card[0] == view.trump and declaring else ""
    verb = "would" if share >= SURE else "could"
    return {"text": f"{first}{name} is out of {SYM[x[0]]} and {verb} ruff {whose} {label(x)}.", "seat": seat}


def _our_ruff(view, card, pct, deals) -> dict | None:
    """The hint leads a suit partner (or dummy) has run out of, to ruff it: "Dummy is out of ♥ and can ruff it." """
    suit = card[0]
    if suit == view.trump:
        return None
    others = [p for c, p in pct.items() if c[0] != suit]
    if not others or pct[card] < max(others) + LEADS_BY:
        return None
    mate = partner(view.seat)
    if not _void(view, shown_voids(view), mate, suit):
        return None
    share = _trump_share(view, mate, deals, list(range(len(deals))))
    if share < 50:
        return None
    name, seat = _name(view, mate)
    verb = "can" if share >= SURE else "may"
    return {"text": f"{name} is out of {SYM[suit]} and {verb} ruff it.", "seat": seat}


def _leads_others(card, pct) -> bool:
    """The hint does clearly better than every card of another suit."""
    others = [p for c, p in pct.items() if c[0] != card[0]]
    return bool(others) and pct[card] >= max(others) + LEADS_BY


def _finesse(view, choice, card, deals) -> dict | None:
    """A low card led toward a tenace in the hand opposite, over the missing honor in between: "Lead toward dummy's
    ♠Q: it scores when West holds the ♠K, as on 52% of the layouts." Only for declarer, who sees both hands, only over
    a jack or higher, and only when where the honor lies decides the hint's success (by SWING points), so a contract
    that makes either way gets no finesse talk."""
    mate = partner(view.seat)
    if not same_side(view.seat, view.declarer) or not deals:
        return None
    theirs = _visible(view, mate)
    if theirs is None:
        return None
    suit = card[0]
    ours = set(view.own_hand) | set(view.dummy_hand or ()) | set(view.all_played())
    out = [suit + r for r in "AKQJT98765432" if suit + r not in ours]  # the cards in the suit still to be found
    for t in sorted((c for c in theirs if c[0] == suit), key=rank_value, reverse=True):
        above = [c for c in out if rank_value(c) > rank_value(t)]
        if len(above) != 1:
            continue
        honor = above[0]
        if not any(c[0] == suit and rank_value(c) > rank_value(honor) for c in theirs):
            return None  # nothing over the honor: no tenace
        if rank_value(card) > rank_value(t) or rank_value(honor) < rank_value(suit + "J"):
            return None  # not a low card led toward it, or only small cards at stake
        second = next_seat(view.seat)  # plays between the lead and the tenace
        onside = [honor in d.get(second, ()) for d in deals]
        share = round(100 * sum(onside) / len(deals))
        if share < MAYBE or share == 100:
            return None
        need = _need(view)
        works = [v > need for v in choice.layouts[card]]
        rate = lambda side: 100 * sum(w for w, o in zip(works, onside) if o == side) / max(1, onside.count(side))
        if rate(True) - rate(False) < SWING:
            return None
        name, seat = _name(view, second)
        whose = "dummy's" if mate == view.dummy else "your"
        return {"text": f"Lead toward {whose} {label(t)}: it scores when {name} holds the {label(honor)}, as on "
                        f"{share}% of the layouts.", "seat": seat}
    return None


def _return_lead(view, card, pct) -> dict | None:
    """A defender back in partner's opening-lead suit: "Return partner's ♥ lead." """
    if len(view.tricks) < 2 or not view.tricks[0][1]:
        return None
    leader, cards = view.tricks[0]
    if leader != partner(view.seat) or cards[0][1][0] != card[0] or card[0] == view.trump:
        return None
    if not _leads_others(card, pct):
        return None
    return {"text": f"Return partner's {SYM[card[0]]} lead.", "seat": None}


def _partners_suit(view, card, pct, engine) -> dict | None:
    """A defender leading the suit partner bid: "Partner showed 5+ ♥." """
    if card[0] == view.trump or not _leads_others(card, pct):
        return None
    low = engine.infer(view.auction(), partner(view.seat)).lengths[card[0]][0]
    if low < 5:
        return None
    return {"text": f"Partner showed {low}+ {SYM[card[0]]}.", "seat": None}


def _cut_ruffs(view, card, pct) -> dict | None:
    """A defender's trump lead while dummy is short in a side suit: "Lead trumps: dummy is short in ♣ and could ruff
    it." """
    if card[0] != view.trump or view.dummy_hand is None or not _leads_others(card, pct):
        return None
    dummy = list(view.dummy_hand)
    if not any(c[0] == view.trump for c in dummy):
        return None
    sides = [(sum(c[0] == s for c in dummy), s) for s in "SHDC" if s != view.trump]
    count, short = min(sides)
    if count > 1:
        return None
    return {"text": f"Lead trumps: dummy is short in {SYM[short]} and could ruff it.", "seat": None}


def _draw_trumps(view, card, pct) -> dict | None:
    """Declarer leads a trump while the opponents still hold some: "Draw trumps: 2 are still out." """
    if card[0] != view.trump:
        return None
    others = [p for c, p in pct.items() if c[0] != view.trump]
    if not others or pct[card] < max(others) + LEADS_BY:
        return None
    seen = list(view.own_hand) + list(view.dummy_hand or ()) + view.all_played()
    out = 13 - sum(c[0] == view.trump for c in set(seen))
    if out <= 0:
        return None
    return {"text": f"Draw trumps: {out} {'is' if out == 1 else 'are'} still out.", "seat": None}


# --- calls ------------------------------------------------------------------------------------------------------

def _range(lo: int, hi: int) -> str:
    return f"{lo}+ HCP" if hi >= 37 else f"{lo}–{hi} HCP"


def _misfit(shows, hand, short_only: bool = False, trump: str = "N") -> str | None:
    """What a call shows that this hand only just misses, in words, or None. Only a near miss is worth saying (2 HCP
    or one card): "not 2♣, you'd need 19 HCP" next to a pass on 5 tells the player nothing."""
    if shows.points:  # a raise counts short suits, so its HCP range doesn't say what the hand misses
        lo, hi = shows.points
        trump = max(shows.lengths, key=lambda s: shows.lengths[s][0], default=trump)  # a cue bid names another suit
        have = Eval(hand).support_points(trump)
        if not lo <= have <= hi:
            if have < lo - NEAR_HCP or have > hi + NEAR_HCP or short_only and have > hi:
                return None
            return f"{short_pts((lo, hi)).replace('-', '–')}, and you have {have}"
        lo, hi = 0, 37
    else:
        lo, hi = shows.hcp
    if not lo <= hand.hcp <= hi:
        if hand.hcp < lo - NEAR_HCP or hand.hcp > hi + NEAR_HCP or short_only and hand.hcp > hi:
            return None
        return f"{_range(lo, hi)}, and you have {hand.hcp}"
    lengths = hand.lengths()
    for suit in "SHDC":
        a, b = shows.length(suit)
        have = lengths[suit]
        if have == a - 1:
            return f"{a}+ {SYM[suit]}, and you have {have}"
        if have == b + 1 and not short_only:
            return f"at most {b} {SYM[suit]}, and you have {have}"
        if not a <= have <= b:
            return None
    return None


def bid_reason(engine, hand, before, call: str, rule) -> dict | None:
    """Why not the call the system tries before the hint's: "Not 2♦: that shows 6–10 HCP, and you have 11." Only a
    call the hand just misses (`_misfit`): with a bid as the hint, one in the same strain (a single raise next to a
    limit raise); with a pass, a bid the hand falls just short of. Doubles mean too many things to sum up so."""
    if rule is None or rule not in engine.rules or call in ("X", "XX"):
        return None
    ctx = Ctx(before, engine)
    tried, seen = [], {call, "P"}
    for r in engine.rules[:engine.rules.index(rule)]:
        try:
            if not r.when(ctx):
                continue
            calls = r.candidate_calls(ctx)
        except (IndexError, KeyError, TypeError, ValueError):
            continue
        for c in calls:
            if c in seen:
                continue
            seen.add(c)
            if c in ("X", "XX") or call != "P" and c[1] != call[1]:
                break
            try:
                miss = _misfit(r.meaning(ctx, c), hand, short_only=call == "P", trump=c[1:] or "N")
            except (IndexError, KeyError, TypeError, ValueError):
                miss = None
            if miss:
                tried.append((c, miss))
            break  # one call per rule, as the bot's Why pop-up lists them
    if not tried:
        return None
    c, miss = tried[0]
    return {"text": f"Not {call_label(c)}: that shows {miss}.", "seat": None}


# --- the review -------------------------------------------------------------------------------------------------

def review_reason(hands: dict, play: list[tuple[str, str]], i: int, trump: str, dummy: str) -> dict | None:
    """Why the lead play[i] cost a trick, when it was a winner an opponent ruffed: "{seat} had shown out of ♦ and still
    had trumps, so ♦Q was ruffed." (they'd shown out before), else "{seat} was out of ♦ and ruffed ♦Q." """
    if trump == "N" or i % 4:
        return None
    seat, x = play[i]
    suit = x[0]
    if suit == trump:
        return None
    trick = play[i:i + 4]
    ruffer = next((s for s, c in trick[1:] if c[0] == trump and not same_side(s, seat)), None)
    if ruffer is None:
        return None
    gone = {c for _, c in play[:i]}
    theirs = {c for s in SEATS if not same_side(s, seat) for c in hands[s].cards}
    if any(c[0] == suit and rank_value(c) > rank_value(x) and c not in gone for c in theirs):  # not a winner anyway
        return None
    shown = ruffer == dummy and i > 0 or any(
        cards[0][1][0] == suit and any(s == ruffer and c[0] != suit for s, c in cards[1:])
        for cards in (play[k:k + 4] for k in range(0, i, 4)))
    name = "Dummy" if ruffer == dummy else "{seat}"
    who = None if ruffer == dummy else ruffer
    if shown:
        return {"text": f"{name} had shown out of {SYM[suit]} and still had trumps, so {label(x)} was ruffed.",
                "seat": who}
    return {"text": f"{name} was out of {SYM[suit]} and ruffed {label(x)}.", "seat": who}
