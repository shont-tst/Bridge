"""What the review calls a costly card: Mistake only when another card was clearly the better bet, Close call for a
smaller gap, Needs a guess when the better card relies on a later guess, and the rule of thumb a Mistake broke."""
import random

from fastapi.testclient import TestClient

from bridge.bidding.conventions import ALL_CONVENTIONS, make_engine
from bridge.core.auction import Contract
from bridge.core.cards import Hand, deal_random
from bridge.core.play import Play
from bridge.game.odds import later_guess
from bridge.game.rules import RULES, page, rule_for, rule_of
from bridge.game.verdict import verdict

ENGINE = make_engine({c.id for c in ALL_CONVENTIONS if c.default_on})


def card(played, best_pct, best="SA", card_="S2", **more):
    return {"card": card_, "odds": {"played": played, "best": best, "best_pct": best_pct, **more}}


def test_mistake_needs_a_clear_gap_and_smaller_ones_are_close_calls():
    assert verdict(card(40, 65)) == "mistake"  # 25 points
    assert verdict(card(40, 64)) == "close"
    assert verdict(card(40, 50)) == "close"  # 10 points
    assert verdict(card(40, 49)) == "unlucky"
    assert verdict(card(40, 90, best="S2")) == "unlucky"  # the card played was the best bet
    assert verdict(card(40, 90, guess=True)) == "guess"
    assert verdict({"card": "S2"}) is None
    # boards saved with the old 10-point flag are judged by their percentages
    assert verdict(card(40, 55, better=True)) == "close"


HANDS = {"N": "K63.AKQ.AKQ2.432", "E": "JT97.J32.J43.765", "S": "Q52.T98.T98.AKQJ", "W": "A84.7654.765.T98"}


def test_second_hand_low_and_cover_an_honor():
    # South declares 3NT; West defends after declarer leads a low spade toward dummy's king
    play = [("W", "C8"), ("N", "C2"), ("E", "C5"), ("S", "CJ"), ("S", "S2")]
    assert rule_for(HANDS, "S", "N", play + [("W", "SA")], 5, "S4") == "second_hand_low"
    assert rule_for(HANDS, "S", "N", play + [("W", "SA")], 5, "D7") is None  # the better card isn't the rule's
    assert rule_for(HANDS, "S", "N", play + [("W", "S4")], 5, "SA") is None  # playing high isn't this rule
    honor = [("W", "C8"), ("N", "C2"), ("E", "C5"), ("S", "CJ"), ("S", "SQ")]
    assert rule_for(HANDS, "S", "N", honor + [("W", "S4")], 5, "SA") == "cover_honor"


def test_third_hand_high_and_partners_winner():
    hands = {"N": "A2.AKQ2.AKQ2.432", "E": "K9643.J3.J43.765", "S": "QJ5.T98.T98.AKQJ", "W": "T87.7654.765.T98"}
    play = [("W", "S7"), ("N", "S2"), ("E", "S3")]
    assert rule_for(hands, "S", "N", play, 2, "SK") == "third_hand_high"
    assert rule_for(hands, "S", "N", play, 2, "S4") is None
    # in hearts, East trumps the diamond partner is already winning, where following was the better card
    play = [("W", "D7"), ("N", "D2"), ("E", "H3")]
    assert rule_for(hands, "S", "H", play, 2, "D3") == "partners_winner"
    assert rule_for(hands, "S", "H", play, 2, "HJ") is None


def test_draw_trumps_and_stop_when_they_are_gone():
    hands = {"S": "AKQT5.42.AKQ2.53", "N": "J83.AK3.743.8642", "E": "976.QJT9.JT9.KQJ", "W": "42.8765.865.AT97"}
    play = [("W", "CA"), ("N", "C2"), ("E", "CJ"), ("S", "C3"), ("W", "C7"), ("N", "C4"), ("E", "CQ"), ("S", "C5"),
            ("E", "HQ"), ("S", "H2"), ("W", "H5"), ("N", "HA")]
    assert rule_for(hands, "S", "S", play + [("N", "D3")], 12, "S3") == "draw_trumps"
    gone = play + [("N", "S3"), ("E", "S6"), ("S", "SA"), ("W", "S2"), ("S", "SK"), ("W", "S4"), ("N", "S8"),
                   ("E", "S7"), ("S", "SQ"), ("W", "H6"), ("N", "SJ"), ("E", "S9")]
    assert rule_for(hands, "S", "S", gone + [("S", "ST")], 24, "DA") == "trumps_gone"


def test_keep_your_winners_and_length_with_dummy():
    hands = {"N": "KQ76.AK2.AK2.AK2", "E": "JT98.QJ3.QJ3.QJ3", "S": "A3.T9876.T98.T98", "W": "542.54.7654.7654"}
    # West, out of hearts, throws dummy-length spades... East holds four spades with dummy's four
    play = [("S", "H6"), ("W", "H4"), ("N", "HA"), ("E", "H3"), ("N", "HK"), ("E", "HJ"), ("S", "H7"),
            ("W", "H5"), ("N", "H2"), ("E", "HQ"), ("S", "H8"), ("W", "C4")]
    # the heart ten, nine are declarer's; the next heart lead: East has none and discards
    more = play + [("S", "H9"), ("W", "C5")]
    assert rule_for(hands, "S", "N", more + [("N", "C2"), ("E", "S8")], 15, "D3") == "keep_length"
    assert RULES["keep_length"]["title"] == "Keep length with dummy"


def test_rule_pages_have_an_example_and_saved_boards_work_theirs_out():
    for rid in RULES:
        p = page(rid)
        assert p["title"] and p["explainer"] and p["situations"][0]["hand"] and p["situations"][0]["play"]
    assert page("nonsense") is None
    rec = {"contract": {"declarer": "S", "strain": "N"}, "hands": HANDS,
           "play": [["W", "C8"], ["N", "C2"], ["E", "C5"], ["S", "CJ"], ["S", "S2"], ["W", "SA"]]}
    assert rule_of(rec, 5, {"card": "SA", "odds": {"best": "S4"}}) == "second_hand_low"
    assert rule_of(rec, 5, {"card": "SA", "rule": None, "odds": {"best": "S4"}}) is None  # what the review stored


def test_later_guess_is_a_share_of_the_layouts():
    hands = deal_random(random.Random(5))
    contract = Contract(3, "N", "S")
    p = Play.start("S", "N", hands)
    while len(p.played_cards()) < 6:
        p.play(p.legal_cards()[0])
    play = p.played_cards() + [(p.next_to_play, p.legal_cards()[0])]
    legal = p.legal_cards()
    out = later_guess(ENGINE, hands, "S", "None", ["1N", "P", "3N", "P", "P", "P"], contract, play, len(play) - 1,
                      legal[-1], 2, random.Random(1), samples=12)
    assert out is not None and 0 <= out["pct"] <= out["seen"] <= 100 and 0 <= out["played"] <= 100


def test_rules_api(tmp_path, monkeypatch):
    from bridge.app import app
    c = TestClient(app)
    rules = c.get("/api/rules").json()
    assert [r["id"] for r in rules] == list(RULES) and all(r["title"] and r["description"] for r in rules)
    assert c.get("/api/rules/second_hand_low").json()["title"] == "Second hand low"
    assert c.get("/api/rules/nope").status_code == 404


def test_hands_are_pbn():
    assert Hand.from_pbn(HANDS["N"]).to_pbn() == HANDS["N"]


def test_your_mistakes_can_be_practiced_by_rule():
    from bridge.puzzles import Puzzles
    from bridge.store import SqliteStore

    class Accounts:
        def facts(self, user):
            return [{"key": "b1", "at": 2, "seat": "S", "contract": {"declarer": "E", "strain": "S"},
                     "puzzles": [{"kind": "card", "index": 5, "rule": "second_hand_low"}, {"kind": "card", "index": 9}]},
                    {"key": "b2", "at": 1, "seat": "S", "contract": {"declarer": "E", "strain": "S"},
                     "puzzles": [{"kind": "card", "index": 2, "rule": "second_hand_low"}]}]

    p = Puzzles(SqliteStore(":memory:"), Accounts())
    assert p.queue("u", rule="second_hand_low") == ["b1~c5", "b2~c2"]
    assert len(p.queue("u")) == 3
    assert p.summary("u")["rules"] == {"second_hand_low": 2}


def test_saved_boards_get_rules_and_guesses_once(tmp_path):
    """Boards reviewed before rules of thumb and later guesses existed get them in the background, once."""
    import asyncio

    from bridge import backfill
    from bridge.accounts import Accounts
    from bridge.store import SqliteStore

    accounts = Accounts(SqliteStore(tmp_path / "s.db"))
    accounts.store.put("users", "u", "u1", {"name": "Ann"})
    play = [["W", "C8"], ["N", "C2"], ["E", "C5"], ["S", "CJ"], ["S", "S2"], ["W", "SA"]]
    cards = [{"seat": s, "by": s, "card": c, "lost": 0} for s, c in play]
    cards[5] = {"seat": "W", "by": "W", "card": "SA", "lost": 1,
                "odds": {"played": 10, "best": "S4", "best_pct": 80, "tricks": 4}}
    rec = {"room": "OLDR", "board": 1, "seat": "W", "finished_at": 1000.0, "dealer": "N", "vulnerability": "None",
           "hands": HANDS, "calls": ["P", "P", "1N", "P", "3N", "P", "P", "P"], "play": play,
           "contract": {"level": 3, "strain": "N", "declarer": "S", "doubled": 0}, "bots": ["N", "E", "S"],
           "review": {"bidding": [], "play": {"cards": cards}}}
    accounts.save_board("u1", rec)
    accounts.save_board("u1", {**rec, "board": 2, "finished_at": 2000.0, "tutorial": 6})  # Learn to play: none
    assert asyncio.run(backfill.fill_reviews(accounts, pause=0)) == 1
    saved = {r["board"]: r for r in accounts.boards("u1")}
    c = saved[1]["review"]["play"]["cards"][5]
    assert saved[1]["review"]["filled"] == 1 and (c.get("rule") == "second_hand_low" or c["odds"].get("guess"))
    assert "filled" not in saved[2]["review"]
    assert asyncio.run(backfill.fill_reviews(accounts, pause=0)) == 0  # done once: not scanned again


def test_no_length_tag_when_dummy_is_longer():
    # East, out of spades, holds two diamonds against dummy's four: keeping them guards nothing
    hands = {"N": "432.432.AKQJ.432", "E": ".JT987.43.JT9876", "S": "AKQJ.AKQ.65.AKQ5", "W": "T98765.65.T987.2"}
    assert rule_for(hands, "S", "N", [("W", "ST"), ("N", "S2"), ("E", "D3")], 2, "H7") is None


def test_second_hand_low_needs_an_honor_played():
    hands = {"N": "A32.432.AKQ2.432", "E": "K95.JT98.43.JT98", "S": "QJT.AKQ.65.AKQ65", "W": "8764.765.JT987.7"}
    assert rule_for(hands, "S", "N", [("N", "S2"), ("E", "S9")], 1, "S5") is None
    assert rule_for(hands, "S", "N", [("N", "S2"), ("E", "SK")], 1, "S5") == "second_hand_low"
