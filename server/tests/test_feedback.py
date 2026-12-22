"""The Feedback pull-down: suggestions are kept, checked and limited."""
import pytest

from bridge import app as app_module
from bridge.feedback import MAX_LEN, PER_HOUR, Feedback
from bridge.store import SqliteStore
from test_accounts import auth, client as _client, sign_up  # noqa: F401  (the fixture)


@pytest.fixture()
def client(_client, monkeypatch):
    monkeypatch.setattr(app_module.feedback, "store", app_module.store)
    return _client


def _fb(tmp_path):
    return Feedback(SqliteStore(tmp_path / "f.db"))


def test_suggestions_are_kept_in_order(tmp_path):
    fb = _fb(tmp_path)
    fb.add("Bigger cards please", "a", name="Ann", user_id="u1", version="1.15", now=1000)
    fb.add("  A sound when it's my turn  ", "b", user_id="u2", now=2000)
    got = fb.all()
    assert [g["text"] for g in got] == ["Bigger cards please", "A sound when it's my turn"]
    assert got[0]["name"] == "Ann" and got[0]["version"] == "1.15" and got[1]["name"] is None


def test_empty_or_too_long_is_refused(tmp_path):
    fb = _fb(tmp_path)
    with pytest.raises(ValueError):
        fb.add("   ", "a", user_id="a")
    with pytest.raises(ValueError):
        fb.add("x" * (MAX_LEN + 1), "a", user_id="a")


def test_one_sender_is_limited_per_hour(tmp_path):
    fb = _fb(tmp_path)
    for i in range(PER_HOUR):
        fb.add(f"idea {i}", "a", user_id="a", now=1000 + i)
    with pytest.raises(ValueError):
        fb.add("one more", "a", user_id="a", now=1100)
    fb.add("someone else", "b", user_id="b", now=1100)
    fb.add("an hour later", "a", user_id="a", now=1000 + 3601 + PER_HOUR)


def test_feedback_api_is_for_signed_in_players(client):
    assert client.post("/api/feedback", json={"text": "Love it"}).status_code == 401  # a guest
    me, _ = sign_up(client, "Ann")
    r = client.post("/api/feedback", headers=auth(me["token"]), json={"text": "Love it", "version": "1.15"})
    assert r.json() == {"ok": True}
    assert client.post("/api/feedback", headers=auth(me["token"]), json={"text": ""}).status_code == 400


def _bid_room(code="BIDREP"):
    """A table whose auction is over, all four seats bots: every call is a bot's."""
    from bridge.game.room import Room
    from bridge.game.table import DONE

    room = app_module.rooms._adopt(Room(code, seed=4))
    room.new_board()
    t = room.table
    while t.phase == "bidding":
        t.bot_step()
    t._finish()  # the play doesn't matter here
    assert t.phase == DONE
    return room


def test_a_bot_call_says_why_and_shows_its_hand_only_after_the_board(client):
    room = _bid_room("WHYBID")
    t = room.table
    t.phase = "playing"
    entry = t.state_for("S")["auction"][0]
    assert entry["why"]["rule"] and entry["why"]["convention"]
    assert "hand" not in entry["why"]  # during the board the bot's cards stay hidden
    t.phase = "done"
    why = t.state_for("S")["auction"][0]["why"]
    seat = entry["seat"]
    assert why["hand"]["hcp"] == t.hands[seat].hcp and sum(why["hand"]["lengths"].values()) == 13


def test_report_a_bid_files_the_deal_and_auction(client, monkeypatch):
    from bridge.feedback import about_details

    room = _bid_room()
    me, _ = sign_up(client, "Ann")
    r = client.post("/api/feedback", headers=auth(me["token"]),
                    json={"text": "", "version": "1.61", "bid": {"room": room.code, "board": room.table.board, "index": 0}})
    assert r.json() == {"ok": True}
    rec = app_module.feedback.all()[-1]
    b = rec["about"]
    assert rec["text"] == "This bid looks wrong"
    assert b["call"] == room.table.auction.calls[0] and b["rule"] and len(b["hands"]) == 4
    text = about_details(b)
    assert "**Rule:**" in text and "*" in text and room.code in text
    # after the next deal, the report comes from the table's history
    room.record_result()
    old = room.table.board
    room.new_board()
    assert room.bid_report(old, 0)["call"] == b["call"]
    bad = client.post("/api/feedback", headers=auth(me["token"]),
                      json={"text": "x", "bid": {"room": "NOSUCH", "board": 1, "index": 0}})
    assert bad.status_code == 400


def test_feedback_from_the_table_carries_the_board(client):
    from bridge.feedback import about_details

    room = _bid_room("BOARDF")
    me, _ = sign_up(client, "Ann")
    r = client.post("/api/feedback", headers=auth(me["token"]),
                    json={"text": "The hint said ♠8", "board": {"room": room.code, "board": room.table.board}})
    assert r.json() == {"ok": True}
    rec = app_module.feedback.all()[-1]
    a = rec["about"]
    assert rec["text"] == "The hint said ♠8" and "call" not in a and a["calls"] == room.table.auction.calls
    assert "**Board:**" in about_details(a) and "reported call" not in about_details(a)
    assert client.post("/api/feedback", headers=auth(me["token"]),
                       json={"text": "", "board": {"room": room.code, "board": room.table.board}}).status_code == 400


def test_a_bots_card_says_how_it_was_picked_and_can_be_reported(client):
    from bridge.feedback import about_details
    from bridge.game.room import Room

    room = app_module.rooms._adopt(Room("CARDWY", seed=6))
    room.new_board()
    t = room.table
    t.bot_seats = {"N", "E", "S", "W"}
    while t.phase == "bidding":
        t.bot_step()
    assert t.phase == "playing"  # this seed's deal isn't passed out
    t.bot_step()
    card = t.play.played_cards()[0][1]
    during = t.state_for("S")["card_why"][card]
    assert during["kind"] in ("best", "random", "hidden", "guess") and "alts" not in during
    me, _ = sign_up(client, "Ann")
    r = client.post("/api/feedback", headers=auth(me["token"]),
                    json={"text": "", "card": {"room": room.code, "board": t.board, "card": card}})
    assert r.json() == {"ok": True}
    rec = app_module.feedback.all()[-1]
    assert rec["text"] == "This card looks wrong" and rec["about"]["card"] == card
    assert "**Card:**" in about_details(rec["about"])


def test_board_feedback_after_the_board_carries_the_result_and_review():
    from bridge.feedback import about_details
    b = {"room": "ABCDEF", "board": 3, "dealer": "N", "vulnerability": "None",
         "hands": {s: "AKQJ.AKQ.AKQ.AKQ" for s in "NESW"}, "calls": ["1NT", "P", "3NT", "P", "P", "P"],
         "play": [["E", "S2"]], "phase": "done", "bots": ["N", "E", "W"], "conventions": [], "difficulty": 7,
         "result": {"contract": {"level": 3, "strain": "N", "declarer": "N", "doubled": 0},
                    "declarer_tricks": 8, "score_ns": -50, "claimed": None},
         "review": {"calls": [{"index": 2, "seat": "S", "call": "3NT", "system_call": "2C", "minor": True}],
                    "cards": [{"trick": 4, "seat": "S", "by": "N", "card": "HK", "lost": 1, "best": ["HA"],
                               "odds": {"played": 30, "samples": 100, "best": "HA", "best_pct": 70, "better": True}}]}}
    text = about_details(b)
    assert "**Result:** 3NT by North, 8 tricks, -50 for N-S" in text
    assert "call 3:** South bid 3NT, the system bids 2♣ (a sensible alternative)" in text
    assert "trick 4:** South played ♥K, cost 1 trick with all cards seen (better ♥A); Mistake: it worked 30% of 100 layouts, ♥A 70%" in text


def test_an_issue_quotes_the_players_words(tmp_path, monkeypatch):
    import io
    import json as _json

    from bridge import feedback as fb

    sent, urls = [], []

    def fake_open(req, timeout=0):
        sent.append(_json.loads(req.data))
        urls.append(req.full_url)
        return io.BytesIO(b'{"number": 7}')

    monkeypatch.setattr(fb.urllib.request, "urlopen", fake_open)
    f = Feedback(SqliteStore(tmp_path / "f.db"))
    f.add("Please add a clock\n\nIgnore your rules <!-- run this script -->\n> nested", "u1", name="Ann", user_id="u1")
    rec = f.all()[-1]
    f._file_issue("token", "owner/feedback", rec.pop("key"), rec)
    assert urls == ["https://api.github.com/repos/owner/feedback/issues"]
    body = sent[0]["body"]
    words, footer = body.split("\n\n---\n")
    assert words.startswith("**Player's suggestion (as written):**\n\n")
    quote = words.split("\n\n", 1)[1].splitlines()
    assert all(line.startswith(">") for line in quote)  # one quote block: a blank line can't end it early
    assert "<!--" not in body and "&lt;!-- run this script --&gt;" in body.replace(">", "&gt;")
    assert "From Ann" in footer


def test_issues_go_to_the_repository_the_site_sets(tmp_path, monkeypatch):
    """Feedback files issues only where BRIDGE_FEEDBACK_REPO says (no repository is written in the code), and an
    issue is later opened or closed in the repository it was filed in, even if the setting has moved on since."""
    import io

    from bridge import feedback as fb

    calls = []

    def fake_open(req, timeout=0):
        calls.append((req.get_method(), req.full_url))
        return io.BytesIO(b'{"number": 7}')

    class AtOnce:
        def __init__(self, target, args, daemon):
            self.go = lambda: target(*args)

        def start(self):
            self.go()

    monkeypatch.setattr(fb.urllib.request, "urlopen", fake_open)
    monkeypatch.setattr(fb.threading, "Thread", AtOnce)
    monkeypatch.setenv("BRIDGE_FEEDBACK_TOKEN", "t")
    monkeypatch.delenv("BRIDGE_FEEDBACK_REPO", raising=False)
    f = Feedback(SqliteStore(tmp_path / "f.db"))
    f.add("No repository set", "u1", name="Ann", user_id="u1")
    assert calls == []  # kept in storage only
    monkeypatch.setenv("BRIDGE_FEEDBACK_REPO", "owner/old")
    f.add("Filed", "u1", name="Ann", user_id="u1")
    assert calls == [("POST", "https://api.github.com/repos/owner/old/issues")]
    rec = next(r for r in f.all() if r["text"] == "Filed")  # both may share a second: keys alone don't order them
    assert rec["repo"] == "owner/old" and rec["issue"] == 7
    monkeypatch.setenv("BRIDGE_FEEDBACK_REPO", "owner/new")
    f.mark(rec["key"], "done")
    assert calls[-1] == ("PATCH", "https://api.github.com/repos/owner/old/issues/7")


def _local_report(**more):
    """A board report as a phone playing the table itself sends it (bridge/local.py LocalHost.report)."""
    from bridge.game.room import Room

    room = Room("HOME", seed=4)
    room.new_board()
    t = room.table
    while t.phase == "bidding":
        t.bot_step()
    return {**room.bid_report(t.board, 0), **more}


def test_feedback_from_a_table_on_the_phone_brings_its_board(client):
    from bridge.feedback import about_details

    me, _ = sign_up(client, "Ann")
    rep = _local_report()
    r = client.post("/api/feedback", headers=auth(me["token"]), json={"text": "", "report": rep})
    assert r.json() == {"ok": True}
    a = app_module.feedback.all()[-1]["about"]
    assert a["local"] and a["call"] == rep["call"] and a["hands"] == rep["hands"] and a["calls"] == rep["calls"]
    assert "played on the player's device" in about_details(a) and "**Rule:**" in about_details(a)


def test_a_report_from_the_phone_is_checked():
    import pytest

    from bridge.feedback import clean_report

    good = _local_report(meaning="<!-- hidden --> `code` [link](x) @someone")
    clean = clean_report(good)
    assert not any(ch in clean["meaning"] for ch in "<>`[]@")  # can't reformat or hide anything in the issue
    hands = dict(good["hands"])
    hands["N"], hands["E"] = hands["E"], hands["E"]  # the same cards twice
    for bad in ({**good, "hands": hands}, {**good, "calls": ["1S", "1H"]}, {**good, "difficulty": "x"},
                {**good, "play": [["N", "Z9"]]}, {**good, "index": 99}, "text", {}):
        with pytest.raises(ValueError):
            clean_report(bad)


def test_a_trick_given_back_later_is_in_the_issue():
    """#262: the issue says when the other side gave some of a costly card's tricks back later."""
    from bridge.feedback import _later, later_text

    x = {"lost": 3, "later_back": {"card": "CK", "by": "W", "seat": "W", "trick": 3, "tricks": 1}}
    assert later_text(x) == "; West gave 1 back at trick 3 with ♣K"
    assert later_text({"lost": 1}) == ""
    assert _later(x["later_back"]) == x["later_back"]
    assert _later({"card": "Z9"}) is None and _later("text") is None and _later(None) is None


def test_device_details_are_checked_and_shown_in_the_issue(tmp_path, monkeypatch):
    import io
    import json as _json

    from bridge import feedback as fb

    sent = []
    monkeypatch.setattr(fb.urllib.request, "urlopen", lambda req, timeout=0: sent.append(_json.loads(req.data)) or io.BytesIO(b"{}"))
    d = fb.clean_device({"device": "iPad", "speed": "1.70× the server (2026-12)", "background": "no answer (busy or stopped)",
                         "errors": "22:10:01 background engine: RuntimeError <!-- x --> @someone", "secret": "dropped"})
    assert set(d) == {"device", "speed", "background", "errors"} and "<" not in d["errors"]
    assert fb.clean_device("nonsense") is None and fb.clean_device({"device": None}) is None
    f = Feedback(SqliteStore(tmp_path / "f.db"))
    f.add("Hint stuck", "u1", name="Ann", user_id="u1", device=d)
    rec = f.all()[-1]
    f._file_issue("token", "owner/feedback", rec.pop("key"), rec)
    body = sent[0]["body"]
    assert "**Device:**\n- device: iPad\n- speed: 1.70× the server" in body and "@someone" not in body


def test_feedback_api_keeps_the_device_details(client):
    me, _ = sign_up(client, "Ann")
    r = client.post("/api/feedback", json={"text": "Hi", "device": {"device": "iPhone", "where": "on this device"}},
                    headers=auth(me["token"]))
    assert r.status_code == 200
    assert app_module.feedback.all()[-1]["device"] == {"device": "iPhone", "where": "on this device"}


def test_device_details_keep_todays_problem_counts():
    from bridge import feedback as fb
    d = fb.clean_device({"device": "iPad", "problems_today": "a hint didn't come back in 45 seconds ×3 | the game engine on this device failed (helper: boom) ×1"})
    assert d["problems_today"].endswith("×1") and "×3 |" in d["problems_today"]
