"""Reasons on hints and the review (bots/reasons.py): a short "why" from facts the player can see, only when a check
fits and the odds back it."""
import random

from bridge.bidding.conventions import ALL_CONVENTIONS, make_engine
from bridge.bots.player import BotPlayer
from bridge.bots.reasons import bid_reason, review_reason
from bridge.coach import hint_sheet
from bridge.core.auction import Auction
from bridge.core.cards import Hand
from bridge.game.table import Table

ENGINE = make_engine({c.id for c in ALL_CONVENTIONS if c.default_on})

# South in 4♠. West cashes ♦A and ♦K (East shows out on the second), then switches to ♥K, won by South's ♥A. East
# has no diamonds and still holds trumps, so cashing ♦Q now gets it ruffed: draw trumps first.
RUFF_HANDS = {"S": "AKJT9.A4.Q54.AK7", "W": "Q2.KQJT.AKJ98.T9", "E": "763.98762.6.J532", "N": "854.53.T732.Q864"}
RUFF_CALLS = ["1S", "2D", "2S", "P", "4S", "P", "P", "P"]
RUFF_PLAY = ["DA", "D2", "D6", "D4", "DK", "D3", "H2", "D5", "HK", "H3", "H6", "HA"]


def _table(hands, dealer, calls, play, bots=("N", "E", "W")) -> Table:
    t = Table(ENGINE, 1, set(bots), BotPlayer(ENGINE), hands={s: Hand.from_pbn(h) for s, h in hands.items()},
              dealer=dealer, vulnerability="None")
    for c in calls:
        t.make_call(t.auction.next_to_call, c)
    for c in play:
        t.play_card(t.controller_to_act(), c)
    return t


def test_card_hint_warns_of_a_ruff_and_says_draw_trumps():
    t = _table(RUFF_HANDS, "S", RUFF_CALLS, RUFF_PLAY)
    h = t.hint("S", random.Random(3))
    assert h["card"][0] == "S"  # a trump
    assert h["why"] == {"text": "Draw trumps first. {seat} is out of ♦ and would ruff your ♦Q.", "seat": "E"}
    assert hint_sheet(h)["why"] == "Draw trumps first. East is out of ♦ and would ruff your ♦Q."


def test_no_reason_before_anyone_has_shown_out():
    t = _table(RUFF_HANDS, "S", RUFF_CALLS, RUFF_PLAY[:4], bots=("N", "E"))  # East followed to the first diamond
    h = t.hint("W", random.Random(3))
    assert "why" not in h


def test_bidding_hint_says_why_not_the_nearby_call():
    hands = {"N": "QJ94.J963.AKJ8.Q", "E": "T6.A82.QT4.JT986", "S": "A83.T54.9632.AK5", "W": "K752.KQ7.75.7432"}
    t = _table(hands, "W", ["P", "1D", "P"], [])
    h = t.hint("S")
    assert h["call"] == "3D"
    assert h["why"]["text"] == "Not 2♦: that shows 6–10 HCP, and you have 11."


def test_a_pass_only_names_a_bid_the_hand_falls_just_short_of():
    hand = Hand.from_pbn("A83.T54.9632.K75")  # 7 HCP: no opening, and far from 2♣ (19+), so nothing to say about it
    dec = ENGINE.choose(hand, Auction("S"))
    assert dec.call == "P"
    why = bid_reason(ENGINE, hand, Auction("S"), dec.call, dec.rule)
    assert why is None or "19" not in why["text"]


def test_review_names_a_ruffed_winner():
    hands = {s: Hand.from_pbn(h) for s, h in RUFF_HANDS.items()}
    play = [("W", "DA"), ("N", "D2"), ("E", "D6"), ("S", "D4"), ("W", "DK"), ("N", "D3"), ("E", "H2"), ("S", "D5"),
            ("W", "HK"), ("N", "H3"), ("E", "H6"), ("S", "HA"), ("S", "DQ"), ("W", "D8"), ("N", "D7"), ("E", "S3")]
    why = review_reason(hands, play, 12, "S", "N")
    assert why == {"text": "{seat} had shown out of ♦ and still had trumps, so ♦Q was ruffed.", "seat": "E"}
    assert review_reason(hands, play, 0, "S", "N") is None  # ♦A won the trick


def test_a_double_as_the_hint_gets_no_reason_and_no_error():
    assert bid_reason(ENGINE, Hand.from_pbn("AKJ4.KQ73.5.AJ84"), Auction("W", ["1D"]), "X", ENGINE.rules[0]) is None


FIN_HANDS = {"S": "432.AK32.A32.A32", "N": "AQ5.654.K654.K65", "W": "KJT9.QJT9.QJ.QJT", "E": "876.87.T987.9874"}


def _choice(view, works: list[bool], deals: list[dict]):
    """A hint's run over these layouts: the low spade makes the contract where `works` says, other cards never."""
    from bridge.bots.card_play import CardChoice, _need
    need = _need(view)
    layouts = {c: [need + 1.0 if (w and c == "S2") else need - 1.0 for w in works] for c in view.legal}
    made = {c: sum(v > need for v in layouts[c]) for c in view.legal}
    return CardChoice("S2", {c: sum(v) / len(works) for c, v in layouts.items()}, len(works), "best average", made,
                      layouts, deals=deals)


def test_finesse_reason_when_the_honor_decides_it():
    from bridge.bots.reasons import card_reason
    t = _table(FIN_HANDS, "S", ["1N", "P", "2N", "P", "P", "P"], ["HQ", "H4", "H7", "HA"])
    view = t.hint_start("S")
    deals = [{"W": ["SK"], "E": []}] * 6 + [{"W": [], "E": ["SK"]}] * 4  # West holds the ♠K on 6 of 10 layouts
    why = card_reason(view, _choice(view, [True] * 6 + [False] * 4, deals), "S2", ENGINE)
    assert why == {"text": "Lead toward dummy's ♠Q: it scores when {seat} holds the ♠K, as on 60% of the layouts.",
                   "seat": "W"}
    # makes either way: where the ♠K lies doesn't decide it, so no finesse talk
    assert card_reason(view, _choice(view, [True] * 10, deals), "S2", ENGINE) is None


def test_defense_reasons():
    from dataclasses import replace

    from bridge.bots.reasons import _cut_ruffs, _return_lead
    t = _table(RUFF_HANDS, "S", RUFF_CALLS, RUFF_PLAY)
    east = replace(t.hint_start("S"), seat="E", controller="E")  # as if East were on lead after West's ♦A lead
    assert _return_lead(east, "D6", {"D6": 80, "C2": 60}) == {"text": "Return partner's ♦ lead.", "seat": None}
    assert _return_lead(east, "D6", {"D6": 65, "C2": 60}) is None  # not clearly better than another suit
    short = replace(east, dummy_hand=("S8", "S5", "S4", "DT", "D7", "CQ", "C8", "C6", "C4"))  # dummy has no ♥
    assert _cut_ruffs(short, "S3", {"S3": 70, "C2": 50}) == {
        "text": "Lead trumps: dummy is short in ♥ and could ruff it.", "seat": None}
