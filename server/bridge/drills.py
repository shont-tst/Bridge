"""New practice deals for a rule of thumb: the weekly note's fresh puzzles (weekly.py).

A player's own mistakes make only a few puzzles a week. For a habit that is a rule of thumb (game/rules.py), the
server finds more in its spare time (idle.py): it deals new hands, the system bids them, and LEVEL bots play them
out. At each card played, it looks for a card the player in that seat could have played that breaks the rule (the
bot's own card first, since weak bots make the mistakes a player makes), and the review's own checks keep it only
if it would be a Mistake: it costs a trick with all cards seen, the rule's card was the better bet on the odds by the review's Mistake line
(game/verdict.py), and the better card didn't need a later guess. That spot becomes a puzzle exactly like one from
the player's own board, in the seat of whoever made the mistake.

Most deals have no such card, so `find` tries one deal at a time and the caller keeps going until it has NEW or
has tried TRIES deals. Drills are kept in the `drills` table (partition: the user), under "<week>-<n>", and only
for the latest two weeks.
"""
from __future__ import annotations

import random

from endplay.types import Deal

from .bidding.conventions import make_engine
from .bots.player import BotPlayer
from .core.auction import Auction
from .bots.card_play import _card_str
from .core.cards import SEATS, deal_random, partner, rank_value, same_side
from .game.odds import SAMPLES, _judge, card_odds
from .game.review import _DENOM, _PLAYER
from .game.rules import rule_for
from .game.second import _controller, play_out
from .game.verdict import is_mistake
from .solver import solve_all_boards

LEVEL = 1  # the bots that play the new deals: they break rules of thumb most often
NEW = 4  # new deals a week
TRIES = 400  # deals tried for one week's drills, at most
ODDS_PER_DEAL = 4  # spots a deal whose odds are worked out, at most (each takes a second or two)
PREFIX = "wk:"  # a drill's board key, in its puzzle ids (puzzles.py)
VULS = ("None", "NS", "EW", "Both")


def _per_card(hands, contract, played: list[tuple[str, str]]) -> list[dict[str, int]]:
    """For each card played, the tricks each legal card there takes for the side to play, all cards seen."""
    deal = Deal.from_pbn("N:" + " ".join(hands[s].to_pbn() for s in SEATS))
    deal.trump = _DENOM[contract.strain]
    deal.first = _PLAYER[SEATS[(SEATS.index(contract.declarer) + 1) % 4]]
    positions = []
    for _, card in played:
        positions.append(deal.copy())
        deal.play(card)
    return [{_card_str(c): t for c, t in r} for r in solve_all_boards(positions)] if positions else []


def find(rule: str, rng: random.Random, engine=None) -> dict | None:
    """Deal and play one new hand; a board record (as puzzles.spec reads one) with one card that breaks `rule` and is
    a Mistake there, or None. The card is the one the bot played when it broke the rule, else another card it could
    have played that breaks it (a tempting card the puzzle sets against the right one)."""
    engine = engine or make_engine(None)
    hands = deal_random(rng)
    dealer, vul = rng.choice(SEATS), rng.choice(VULS)
    bots = {s: BotPlayer(engine, LEVEL, seed=rng.randrange(2 ** 31)) for s in SEATS}
    auction = Auction(dealer)
    while not auction.is_complete():
        s = auction.next_to_call
        auction.add(bots[s].bid(hands[s], auction, None, vul).call)
    contract = auction.contract()
    if not contract:
        return None
    calls = list(auction.calls)
    play, _ = play_out(hands, auction, contract, vul, lambda s: bots[_controller(s, contract, set())], None, True)
    played = [tuple(x) for x in play.played_cards()]
    pbn = {s: hands[s].to_pbn() for s in SEATS}
    dummy = partner(contract.declarer)
    tried = 0
    for i, per in enumerate(_per_card(hands, contract, played)):
        if i < 1 or not per or tried >= ODDS_PER_DEAL:
            continue
        seat, actual = played[i]
        best = max(per.values())
        best_cards = sorted((c for c, t in per.items() if t == best), key=lambda c: ("SHDC".index(c[0]), -rank_value(c)))
        worse = sorted((c for c, t in per.items() if t < best), key=lambda c: c != actual)  # the bot's own card first
        for card in worse:
            alt = played[:i] + [(seat, card)]
            if rule_for(pbn, contract.declarer, contract.strain, alt, i, best_cards[0]) != rule:
                continue  # with all cards seen, the rule's card isn't the better one: no point working out odds
            tried += 1
            c = {"trick": i // 4 + 1, "seat": seat, "by": contract.declarer if seat in (contract.declarer, dummy) else seat,
                 "card": card, "lost": best - per[card], "reach": best, "best": best_cards,
                 "role": "declarer" if same_side(seat, contract.declarer) else "defence"}
            odds = card_odds(engine, hands, dealer, vul, calls, contract, alt, i, rng, SAMPLES, best, best_cards)
            if odds:
                c["odds"] = odds
                _judge(c, i, engine, hands, dealer, vul, calls, contract, alt, rng, lambda fn, *a: fn(*a))
                if is_mistake(c) and c.get("rule") == rule:
                    before = [{"trick": j // 4 + 1, "seat": s, "by": contract.declarer if s in (contract.declarer, dummy)
                               else s, "card": x, "lost": 0} for j, (s, x) in enumerate(played[:i])]
                    return {"board": 1, "dealer": dealer, "vulnerability": vul, "hands": pbn, "calls": calls,
                            "play": [list(x) for x in alt], "seat": c["by"], "contract": contract.to_dict(),
                            "difficulty": 10, "drill": rule, "review": {"play": {"cards": before + [c]}}}
            break  # one card a spot
    return None
