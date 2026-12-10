"""Odds for the review: how often a card would have worked, judged only on what the player could see.

The double-dummy review knows where every card is. Here, at the moment a card was played, we deal many layouts of the
hidden cards that fit the auction and the play so far (the same sampler the bots use), solve each one, and count how
often each legal card still lets the player's side reach its target: the tricks it could have taken with all cards
seen (or, without that, making or beating the contract).
"""
from __future__ import annotations

import random

from endplay.types import Deal

from ..solver import solve_all_boards

from ..bidding.engine import BiddingEngine
from ..bots.card_play import _card_str, _need, _to_deal
from ..bots.sampler import Sampler
from ..bots.view import view_for
from ..core.auction import Auction, Contract
from ..core.cards import SEATS, Hand, partner, rank_value, same_side, side
from ..core.play import Play
from .rules import rule_for
from .verdict import CLEAR, MARGIN, gap

SAMPLES = 100
MORE = 200  # extra layouts when it's a close call: the best card within CLEAR + MARGIN of the one played
MAX_CARDS = 16  # cards worked out per board, people's first, so the review comes back in a few seconds


def _tricks(per: dict[str, int], card: str) -> int:
    if card in per:
        return per[card]
    same = [x for x in per if x[0] == card[0]]  # DDS may leave out an equivalent card
    return per[min(same, key=lambda x: abs(rank_value(x) - rank_value(card)))] if same else 0


def best_card(pct: dict[str, int], played: str) -> tuple[str, bool]:
    """The best card on the odds, and whether it was clearly better than the one played."""
    best = max(pct, key=lambda c: (pct[c], c == played, -rank_value(c)))
    return best, best != played and pct[best] >= pct[played] + MARGIN


def layout_tricks(view, engine: BiddingEngine | None, rng: random.Random, n: int) -> dict[str, list[int]]:
    """Each legal card's tricks for the player's side on `n` layouts of the hidden cards that fit what the player
    could see (fewer when not that many fit), in the same order for every card. Only the player's view is needed,
    so the player's own device can do this at a table on the server (game/offload.py)."""
    deals = Sampler(view, engine, rng).sample(n)
    out: dict[str, list[int]] = {c: [] for c in view.legal}
    for solved in solve_all_boards([_to_deal(view, d) for d in deals]) if deals else []:
        per = {_card_str(card): t for card, t in solved}
        for c in view.legal:
            out[c].append(_tricks(per, c))
    return out


def card_odds(engine: BiddingEngine | None, hands: dict[str, Hand], dealer: str, vulnerability: str,
              calls: list[str], contract: Contract, play: list[tuple[str, str]], index: int,
              rng: random.Random, samples: int = SAMPLES, reach: int | None = None,
              hindsight: str | list[str] | None = None, tricks_for=None) -> dict | None:
    """For the card play[index]: how often the card played, and the best card on the odds, reach the target.

    The target is `reach` more tricks for the player's side: the review passes the most the side could still take with
    all cards seen, so the odds are for the trick the card lost. Without it, the target is the side's goal: making
    the contract for declarer's side, beating it for the defense. `hindsight` is the card, or cards, that were best with
    all cards seen; the one of them with the best odds comes back with its odds, so when the better bet would also
    have worked this time, the review names that card and doesn't set it against another.
    `tricks_for(view, n)` deals and solves the layouts (`layout_tricks`): the player's own device can, at a table on
    the server (Room._odds_ahead)."""
    p = Play.start(contract.declarer, contract.strain, hands)
    for _, card in play[:index]:
        p.play(card)
    seat, played = play[index]
    view = view_for(p, Auction(dealer, list(calls)), contract, vulnerability, seat, leads=False)  # the lead isn't read
    tricks_for = tricks_for or (lambda v, k: layout_tricks(v, engine, rng, k))
    if len(view.legal) < 2:
        return None
    need = _need(view) if reach is None else reach
    made = {c: 0 for c in view.legal}
    n = 0

    def count(more: int) -> int:
        per = tricks_for(view, more)
        for c in view.legal:
            made[c] += sum(t >= need for t in per[c])
        return len(per[view.legal[0]])

    n += count(samples)
    if not n:
        return None
    pct = {c: round(100 * k / n) for c, k in made.items()}
    if 0 < max(pct.values()) - pct[played] < CLEAR + MARGIN:  # near the lines for Close call and Mistake: look again
        n += count(MORE)
        pct = {c: round(100 * k / n) for c, k in made.items()}
    best, better = best_card(pct, played)
    worked = [c for c in ([hindsight] if isinstance(hindsight, str) else hindsight or []) if c in pct]
    hindsight = max(worked, key=lambda c: (pct[c], c == best)) if worked else None
    return {"goal": "make" if same_side(seat, contract.declarer) else "beat", "samples": n,
            "tricks": p.tricks_won(side(seat)) + need if reach is not None else None,
            "played": pct[played], "best": best, "best_pct": pct[best], "better": better,
            "hindsight": hindsight, "hindsight_pct": pct[hindsight] if hindsight else None,
            "all": pct}  # every legal card's %, so Your mistakes can judge any card played there (puzzles.py)


GUESS_STEPS = 8  # cards played on from the better card, at most, looking for the side's next real decision


def later_guess(engine: BiddingEngine | None, hands: dict[str, Hand], dealer: str, vulnerability: str,
                calls: list[str], contract: Contract, play: list[tuple[str, str]], index: int, best: str, need: int,
                rng: random.Random, samples: int = SAMPLES) -> dict | None:
    """Whether the better card's edge rests on a guess the player still had to make: on layouts that fit what they
    could see, play the better card, let the other side (and partner, who sees their own hand) play their best with
    all cards seen, and stop at the player's next real decision, a card whose choice changes whether the side reaches
    `need` tricks (counted from before the card, as in card_odds). The cards played on the way are all the player
    would see then, so layouts that look alike there are grouped, and in each group only one card can be chosen: the
    one that works on most of them. Returns {"pct": how often the better card works when that later choice can't see
    the hidden cards, "seen": how often it works with that choice made seeing every card, "played": how often the
    card played works, all on the same layouts}, or None with no layouts."""
    p = Play.start(contract.declarer, contract.strain, hands)
    for _, card in play[:index]:
        p.play(card)
    seat, played = play[index]
    view = view_for(p, Auction(dealer, list(calls)), contract, vulnerability, seat, leads=False)
    if best not in view.legal:
        return None
    deals = Sampler(view, engine, rng).sample(samples)
    if not deals:
        return None
    ours = side(seat)
    mine = {seat} | ({contract.declarer, partner(contract.declarer)} if same_side(seat, contract.declarer) else set())
    start = [_to_deal(view, d) for d in deals]
    first = solve_all_boards(start)
    n = len(start)
    works_played = 0
    live = []  # [deal, cards played since, our completed tricks since]
    for deal, solved in zip(start, first):
        per = {_card_str(card): t for card, t in solved}
        works_played += _tricks(per, played) >= need
        if _tricks(per, best) >= need:
            live.append([deal, (), 0])
    start_live = list(live)
    fine = 0  # layouts where the better card keeps working with no real decision to make
    groups: dict[tuple, dict[str, int]] = {}  # what the player sees at the decision -> layouts each card works on
    for d in live:
        _step(d, best, ours)
    for _ in range(GUESS_STEPS):
        over = [d for d in live if len(d[0].curhand) == 0]  # the hand is over
        fine += len(over)
        live = [d for d in live if len(d[0].curhand) > 0]
        if not live:
            break
        solved = solve_all_boards([d[0] for d in live])
        nxt = []
        for d, sb in zip(live, solved):
            deal, seen, won = d
            per = {_card_str(card): t for card, t in sb}
            mover = _seat_of(deal)
            left = need - won  # tricks still needed from here, when it's our side's turn
            if mover in mine:
                ok = {c: t >= left for c, t in per.items()}
                if len(set(ok.values())) > 1:  # a real decision: the player can't see which card works
                    g = groups.setdefault(seen, {})
                    for c, w in ok.items():
                        g[c] = g.get(c, 0) + w
                    continue
            # nothing to choose (or not the player's turn): the best card for whoever plays, all cards seen
            top = max(per.values())
            card = min((c for c, t in per.items() if t == top), key=lambda c: ("SHDC".index(c[0]), rank_value(c)))
            d[1] = seen + (card,)
            _step(d, card, ours)
            nxt.append(d)
        live = nxt
    fine += len(live)  # still no real decision several cards on
    guessed = sum(max(g.values()) for g in groups.values())
    return {"pct": round(100 * (fine + guessed) / n), "played": round(100 * works_played / n),
            "seen": round(100 * len(start_live) / n)}


def _seat_of(deal: Deal) -> str:
    return str(deal.curplayer.name)[0].upper()


def _step(d: list, card: str, ours: str) -> None:
    """Play `card` on the layout d = [deal, seen, our tricks won], counting the trick if it ends."""
    deal = d[0]
    ends = len(deal.curtrick) == 3
    deal.play(card)
    if ends and side(_seat_of(deal)) == ours:  # the winner leads next
        d[2] += 1


def odds_ahead(engine: BiddingEngine | None, hands: dict[str, Hand], dealer: str, vulnerability: str,
               calls: list[str], contract: Contract, play: list[tuple[str, str]], rng: random.Random,
               tricks_for=None) -> dict:
    """The review's odds for the last card in `play`, worked out while the board is still going, so the review has
    them when the board ends (odds should be ready, not worked out after). The position before the
    card is solved double dummy, just as the review does; only a card that cost a trick gets odds, the same ones
    `add_odds` would work out. Returns {"lost": tricks it cost, "odds": card_odds or None}."""
    from .review import _DENOM, _PLAYER, _tricks_for
    deal = Deal.from_pbn("N:" + " ".join(hands[s].to_pbn() for s in SEATS))
    deal.trump = _DENOM[contract.strain]
    deal.first = _PLAYER[SEATS[(SEATS.index(contract.declarer) + 1) % 4]]
    for _, card in play[:-1]:
        deal.play(card)
    solved = solve_all_boards([deal])
    per = {_card_str(c): t for c, t in solved[0]} if solved else {}
    best = max(per.values()) if per else 0
    lost = best - _tricks_for(per, play[-1][1])
    if lost <= 0:
        return {"lost": lost, "odds": None}
    best_cards = sorted((c for c, t in per.items() if t == best), key=lambda c: ("SHDC".index(c[0]), -rank_value(c)))
    return {"lost": lost, "odds": card_odds(engine, hands, dealer, vulnerability, calls, contract, play,
                                            len(play) - 1, rng, SAMPLES, best, best_cards, tricks_for)}


def add_odds(review: dict, engine: BiddingEngine | None, hands: dict[str, Hand], dealer: str,
             vulnerability: str, calls: list[str], contract: Contract, play: list[tuple[str, str]],
             people: set[str], rng: random.Random, run=lambda fn, *args: fn(*args), ready: dict | None = None) -> None:
    """Fill in `odds` on the cards that cost a trick double dummy, people's first and then the bots': how often each
    card would have taken the tricks the side could have had. The review lists a card only when its odds show a
    better choice: losing a trick to an unlucky layout is not a mistake.
    `ready` holds odds already worked out during the board (`odds_ahead`), by the card's place in the play; only the
    rest are worked out now. Each card goes through `run` on its own, so other work can use the solver between cards."""
    cards = (review.get("play") or {}).get("cards") or []
    costly = [i for i, c in enumerate(cards) if c["lost"] > 0]
    todo = sorted(costly, key=lambda i: cards[i]["by"] not in people)[:MAX_CARDS]
    ready = ready or {}
    for i in todo:
        if i in ready and ready[i]["lost"] == cards[i]["lost"]:
            odds = ready[i]["odds"]
        else:
            odds = run(card_odds, engine, hands, dealer, vulnerability, calls, contract, play, i, rng, SAMPLES,
                       cards[i].get("reach"), cards[i].get("best"))
        if odds:
            cards[i]["odds"] = odds
            if cards[i]["by"] in people:
                _judge(cards[i], i, engine, hands, dealer, vulnerability, calls, contract, play, rng, run)


def _judge(c: dict, i: int, engine, hands, dealer, vulnerability, calls, contract, play, rng, run) -> None:
    """For a person's card the odds call a mistake: whether the better card only works if the player guesses right
    later (`guess` on its odds, see later_guess), and else the rule of thumb it broke, if one fits (game/rules.py).
    Both are extra: never let them stop the review."""
    if gap(c) < CLEAR:
        return
    o = c["odds"]
    try:
        need = c.get("reach")
        if need is not None:
            g = run(later_guess, engine, hands, dealer, vulnerability, calls, contract, play, i, o["best"], need, rng)
            if g:
                o["guess_pct"] = g["pct"]
                # the later guess costs the better card real odds, enough that it is no longer clearly better
                o["guess"] = g["seen"] - g["pct"] >= MARGIN and g["pct"] - g["played"] < CLEAR
    except Exception:  # noqa: BLE001
        pass
    if o.get("guess"):
        return
    try:
        rule = rule_for({s: hands[s].to_pbn() for s in SEATS}, contract.declarer, contract.strain,
                        [tuple(x) for x in play], i, o["best"])
    except Exception:  # noqa: BLE001
        rule = None
    if rule:
        c["rule"] = rule
