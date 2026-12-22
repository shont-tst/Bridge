"""Rules of thumb for card play, and which one a costly card broke.

The review tags a Mistake (game/verdict.py) with one of these rules only when the cards show the rule applies at
that moment and the better card on the odds is the one the rule points to: an opponent led and you played a high
card second where the better bet was low, and so on. Most mistakes fit none of them (choosing which suit to lead,
say), and then the review shows the odds alone. Nothing here guesses at a hidden card: every check uses the cards
played so far, the player's own hand and dummy's.

Each rule has a short page in Learn & practice (served by /api/rules/<id>, shown by the app's ConventionPage) with
one example, and its Practice button opens Your mistakes with only that rule's hands (puzzles.py).
"""
from __future__ import annotations

from ..core.cards import SEATS, partner, rank_value, same_side

# id: title, the one-line blurb in Learn & practice, the page's explainer, and one example
RULES: dict[str, dict] = {
    "second_hand_low": {
        "title": "Second hand low",
        "blurb": "Play low when an opponent leads.",
        "explainer": [
            "When an opponent leads a low card and you play second, play low. Partner plays last and can do the "
            "work; a high card from you often wins nothing and turns declarer's cards into winners.",
            "Play high only to cover an honor, or to take a trick you need right away.",
        ],
        "example": {
            "title": "you're West",
            "hand": "North (dummy): ♠K 6 3\nWest (you): ♠A 8 4\nEast (partner): ♠J 10 9 7\nSouth (declarer): ♠Q 5 2",
            "play": "Declarer leads ♠2 toward dummy's king. Play low: dummy's ♠K wins, but your ♠A still beats "
                    "declarer's ♠Q later, so declarer takes one spade trick. Take your ace now and both the king and "
                    "the queen win.",
        },
    },
    "third_hand_high": {
        "title": "Third hand high",
        "blurb": "Play high when partner leads low.",
        "explainer": [
            "When partner leads a low card and dummy plays low, play your highest card (or the lower of touching "
            "high cards). Either it wins, or it makes declarer use a high card, and partner's cards move up.",
        ],
        "example": {
            "title": "you're East",
            "hand": "North (dummy): ♥8 6 2\nWest (partner): ♥Q 10 7 4\nEast (you): ♥K 9 3\nSouth (declarer): ♥A J 5",
            "play": "Partner leads ♥4 and dummy plays ♥2. Play ♥K: declarer must win with the ace, and partner's "
                    "♥Q 10 beat the jack later. Play ♥9 and declarer wins cheaply with the jack and still has the ace.",
        },
    },
    "cover_honor": {
        "title": "Cover an honor with an honor",
        "blurb": "Make declarer's honor cost two of theirs.",
        "explainer": [
            "When declarer leads an honor (the king, queen, jack or ten) and you hold a higher one, play it. Both "
            "honors fall together, and partner's smaller cards can become winners.",
            "When dummy leads the first of two touching honors (♣Q J), wait and cover the second one.",
        ],
        "example": {
            "title": "you're West",
            "hand": "North (dummy): ♣A 10 5 4\nWest (you): ♣K 7 6\nEast (partner): ♣J 9 8\nSouth (declarer): ♣Q 3 2",
            "play": "Declarer leads ♣Q. Cover with ♣K: dummy's ♣A wins, but now partner's ♣J beats dummy's ♣10, so "
                    "declarer takes two club tricks. Play low and the queen wins too: three.",
        },
    },
    "draw_trumps": {
        "title": "Draw trumps first",
        "blurb": "Before cashing side winners, as declarer.",
        "explainer": [
            "As declarer in a suit contract, lead trumps until the opponents have none left before you cash your "
            "winners in other suits. Otherwise an opponent who runs out of a suit ruffs your winner.",
            "Wait only when you need dummy's trumps to ruff your losers, or must get rid of a loser first.",
        ],
        "example": {
            "title": "you're South, in 4♠",
            "hand": "South (you): ♠A K Q 10 5 ♦A K Q 2\nNorth (dummy): ♠J 8 3 ♦7 4 3\nThe opponents hold 5 spades.",
            "play": "Play ♠A, ♠K and ♠Q first. Cash ♦A K Q before that, and an opponent with two diamonds ruffs "
                    "the third.",
        },
    },
    "trumps_gone": {
        "title": "Stop when trumps are gone",
        "blurb": "Count trumps; don't lead them once they're out.",
        "explainer": [
            "Count the opponents' trumps as they fall. Once they have none, stop leading trumps: each round now "
            "uses two of yours for nothing, and you may need them to ruff your losers.",
        ],
        "example": {
            "title": "you're South, in 4♠",
            "hand": "South (you): ♠A K Q 4 3\nNorth (dummy): ♠J 6 2\nThe opponents hold 5 spades.",
            "play": "On ♠A, ♠K and ♠Q, West follows three times and East twice: that's all 5. Stop there and keep "
                    "dummy's ♠J to ruff a loser.",
        },
    },
    "keep_length": {
        "title": "Keep length with dummy",
        "blurb": "Discard from a suit dummy can't run.",
        "explainer": [
            "On defense, when dummy has a long suit and you hold as many cards in it, keep them all. If you let "
            "one go, dummy's last small card wins a trick. Discard from a suit nobody needs instead.",
        ],
        "example": {
            "title": "you're East",
            "hand": "North (dummy): ♦K Q 7 6\nEast (you): ♦J 10 9 8\nSouth (declarer): ♦A 3",
            "play": "Declarer cashes winners in other suits and you must discard. Keep all four diamonds: dummy's ♦7 "
                    "wins only if you throw one.",
        },
    },
    "keep_winners": {
        "title": "Keep your winners",
        "blurb": "Don't discard a card that will win.",
        "explainer": [
            "Don't throw away a card that is sure to win a trick, such as the highest card left in its suit. When "
            "you have to let something go, throw a small card from a suit you can't win.",
        ],
        "example": {
            "title": "you're West",
            "hand": "West (you): ♥9 ♦7 4\nThe ♥A K Q J 10 have all been played.",
            "play": "Declarer leads a club and you have none. Throw the ♦4: your ♥9 is now the highest heart left "
                    "and wins a trick later.",
        },
    },
    "partners_winner": {
        "title": "Don't ruff partner's winner",
        "blurb": "Discard instead when partner is winning.",
        "explainer": [
            "When partner is already winning the trick, don't trump it. Discard a loser instead, and keep your "
            "trump for a trick your side would otherwise lose.",
        ],
        "example": {
            "title": "you're East, defending 4♥",
            "hand": "West (partner) leads ♠A. Dummy and declarer play low spades.\nEast (you): no spades, ♥8 2 ♣7 5 3",
            "play": "Throw the ♣3. Partner's ace wins the trick anyway, and your ♥8 may take a trick of its own later.",
        },
    },
}
ORDER = list(RULES)  # the order Learn & practice lists them in


def page(rule_id: str) -> dict | None:
    """A rule's page, in the shape the app's ConventionPage shows (a lesson with one example situation)."""
    r = RULES.get(rule_id)
    if not r:
        return None
    ex = r["example"]
    return {"id": rule_id, "title": r["title"], "description": r["blurb"], "core": True, "rule": True,
            "explainer": r["explainer"], "situations": [{"title": ex["title"], "hand": ex["hand"], "play": ex["play"]}]}


def listing() -> list[dict]:
    return [{"id": k, "title": r["title"], "description": r["blurb"]} for k, r in RULES.items()]


def _cards(pbn: str) -> set[str]:
    out = set()
    for suit, ranks in zip("SHDC", pbn.split(".") if pbn else []):
        out |= {suit + r for r in ranks}
    return out


def _winning(trick: list[tuple[str, str]], trump: str | None) -> str:
    led = trick[0][1][0]
    return max(trick, key=lambda sc: (sc[1][0] == trump, sc[1][0] == led, rank_value(sc[1])))[0]


def rule_for(hands: dict[str, str], declarer: str, strain: str, play: list, i: int, best: str | None) -> str | None:
    """The rule the card play[i] broke, if the cards show one applies and `best` (the better card on the odds) is the
    card it points to; else None. `hands` are the deal's hands as PBN (S.H.D.C), `play` [(seat, card), ...]."""
    if not best or i >= len(play):
        return None
    trump = None if strain == "N" else strain
    left = {s: _cards(hands.get(s) or "") for s in SEATS}
    for s, card in play[:i]:
        left[s].discard(card)
    seat, card = play[i]
    trick = [tuple(x) for x in play[i - i % 4:i]]
    declaring = same_side(seat, declarer)
    dummy = partner(declarer)
    suit = card[0]
    opps = [s for s in SEATS if not same_side(s, declarer)]
    if not trick:  # a lead
        if declaring and trump:
            trumps_out = any(x[0] == trump for s in opps for x in left[s])
            if suit != trump and best[0] == trump and trumps_out:
                return "draw_trumps"
            if suit == trump and best[0] != trump and not trumps_out:
                return "trumps_gone"
        return None
    led_seat, led = trick[0]
    if suit == led[0]:  # following suit
        if best[0] != suit or declaring:
            return None
        if len(trick) == 1:  # second to play, after an opponent's lead
            if led[1] in "KQJT" and rank_value(best) > rank_value(led) > rank_value(card):
                return "cover_honor"
            if led[1] not in "AKQJT" and card[1] in "AKQJT" and best[1] not in "AKQJT":
                return "second_hand_low"
        if len(trick) == 2 and led_seat == partner(seat):  # third, after partner's lead
            top = max(rank_value(x) for _, x in trick if x[0] == suit)
            if rank_value(best) > rank_value(card) and rank_value(best) > top and led[1] not in "AKQJ":
                return "third_hand_high"
        return None
    if trump and suit == trump:  # a ruff
        if len(trick) >= 2 and _winning(trick, trump) == partner(seat) and best[0] != trump:
            return "partners_winner"
        return None
    # a discard
    if best[0] == suit:
        return None
    def sure(c: str) -> bool:  # the highest card left in its suit
        return not any(x[0] == c[0] and rank_value(x) > rank_value(c) for s in SEATS if s != seat for x in left[s])
    if sure(card) and not sure(best):
        return "keep_winners"
    if not declaring and seat != dummy:
        mine = sum(1 for x in left[seat] if x[0] == suit)
        theirs = sum(1 for x in left[dummy] if x[0] == suit)
        if theirs and theirs == mine:  # longer than dummy: one can go. Shorter: dummy's length can't be guarded
            return "keep_length"
    return None


def rule_of(rec: dict, i: int, c: dict) -> str | None:
    """The rule a saved board's costly card broke (as rule_for), from the saved board: what the review stored, or for
    boards reviewed before rules were tagged, worked out now from the hands and the play."""
    if "rule" in c:
        return c["rule"]
    k = rec.get("contract") or {}
    o = c.get("odds") or {}
    if not k or not o.get("best"):
        return None
    try:
        return rule_for(rec.get("hands") or {}, k["declarer"], k["strain"], [tuple(x) for x in rec.get("play") or []],
                        i, o["best"])
    except Exception:  # noqa: BLE001  a tag is extra: never let it stop anything
        return None


def tag(rec: dict) -> None:
    """Give each Mistake on a saved board the rule of thumb it broke, where one fits and the review didn't store one
    (boards reviewed before rules were tagged), so the app's review shows the same Rule links."""
    from .verdict import is_mistake
    cards = ((rec.get("review") or {}).get("play") or {}).get("cards") or []
    for i, c in enumerate(cards):
        if "rule" not in c and is_mistake(c) and (r := rule_of(rec, i, c)):
            c["rule"] = r
