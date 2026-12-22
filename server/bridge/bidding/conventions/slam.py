"""Blackwood 4NT (aces) with the 5NT king ask."""
from __future__ import annotations

from ...core.auction import is_bid
from ...core.cards import SUITS
from ..context import Ctx
from ..rules import Convention, Rule
from ..shows import shows
from .general import best_fit, my_value, partner_range
from .notrump import GERBER, quantitative_4nt, stayman_major

ACE_STEPS = ["C", "D", "H", "S"]  # 0/4, 1, 2, 3


def _rule_name_of_last_call_by(ctx: Ctx, seat: str) -> tuple[str | None, str | None]:
    for i in range(len(ctx.calls) - 1, -1, -1):
        s, c = ctx.calls[i]
        if s == seat:
            r = ctx.engine.explain_rule(ctx.auction, i)
            return c, (r.name if r else None)
    return None, None


def _suit_shown(ctx: Ctx) -> bool:
    """Someone on our side has shown a real suit (otherwise 4NT is quantitative)."""
    return any(ctx.partner_info.min_len(s) >= 4 or ctx.my_info.min_len(s) >= 5 for s in SUITS)


def _blackwood_situation(ctx: Ctx) -> bool:
    if "4N" not in ctx.legal or not ctx.partner_bids:
        return False
    if "4N" in ctx.my_bids or "4N" in ctx.partner_bids:
        return False
    return _suit_shown(ctx) and not quantitative_4nt(ctx)


def _blackwood_ok(ev, ctx, c):
    fit = best_fit(ev, ctx)
    if not fit:
        return False
    plo, phi = partner_range(ctx)
    void = min(ev.lengths.values()) == 0
    mine = my_value(ev, fit[0])
    if void:
        return False
    # slam sure on partner's minimum, or likely (middle of a limited range) with two aces of my own
    limited = ctx.partner_info.hcp[1] - plo <= 4
    return (mine + plo >= 33 and ev.aces >= 1) or (limited and mine + (plo + phi) / 2 >= 31 and ev.aces >= 2)


def _asked(name: str, call: str):
    def check(ctx: Ctx) -> bool:
        c, rule = _rule_name_of_last_call_by(ctx, ctx.partner)
        return rule == name and c == call and ctx.calls[-1][1] == "P"
    return check


def _response_calls(level: int):
    return [f"{level}{s}" for s in ACE_STEPS]


def _count_ok(attr: str, level: int):
    def ok(ev, ctx, c):
        n = getattr(ev, attr) % 4
        return c == f"{level}{ACE_STEPS[n]}"
    return ok


def _my_ask_answered(name: str):
    def check(ctx: Ctx) -> bool:
        call, rule = _rule_name_of_last_call_by(ctx, ctx.me)
        # a double of partner's answer (lead-directing) doesn't change it: I still place the contract
        if rule != name or ctx.calls[-1][1] not in ("P", "X"):
            return False
        pc, prule = _rule_name_of_last_call_by(ctx, ctx.partner)
        return prule is not None and prule.startswith("Blackwood response")
    return check


def _partner_count(ctx: Ctx, mine: int) -> int:
    pc, _ = _rule_name_of_last_call_by(ctx, ctx.partner)
    n = ACE_STEPS.index(pc[1])
    if n == 0 and mine == 0:
        return 4
    return n


def _trump(ev, ctx) -> str:
    fit = best_fit(ev, ctx)
    return fit[0] if fit else "N"


def _after_aces_ok(ev, ctx, c):
    trump = _trump(ev, ctx)
    total = ev.aces + _partner_count(ctx, ev.aces)
    plo, _ = partner_range(ctx)
    combined = my_value(ev, trump if trump != "N" else None) + plo
    legal = ctx.legal
    if total <= 2:
        want = f"5{trump}"
        if want not in legal and ctx.last_bid == want:
            return c == "P"  # partner's answer is our trump suit at the 5 level: stop there (Fable review)
        return c == (want if want in legal else f"6{trump}")
    if total == 4 and combined >= 35:
        return c == "5N"
    return c == f"6{trump}"


def _after_kings_ok(ev, ctx, c):
    trump = _trump(ev, ctx)
    kings = ev.kings + _partner_count(ctx, ev.kings)
    plo, _ = partner_range(ctx)
    combined = my_value(ev, trump if trump != "N" else None) + plo
    want = f"7{trump}" if kings == 4 and combined >= 35 else f"6{trump}"
    if want not in ctx.legal:
        want = "6N" if "6N" in ctx.legal else f"7{trump}"
    return c == want


BLACKWOOD = Convention(
    "blackwood", "Blackwood",
    "4NT asks for aces: 5♣=0/4, 5♦=1, 5♥=2, 5♠=3. 5NT then asks for kings.",
    [
        Rule("Blackwood 4NT", _blackwood_situation, "4N", _blackwood_ok,
             shows("Blackwood: how many aces?", artificial=True, forcing=True), priority=88),
        Rule("Blackwood response (aces)", _asked("Blackwood 4NT", "4N"), _response_calls(5),
             _count_ok("aces", 5),
             lambda ctx, c: shows({"C": "0 or 4 aces", "D": "1 ace", "H": "2 aces",
                                   "S": "3 aces"}[c[1]], artificial=True), priority=90),
        Rule("Blackwood: place the contract", _my_ask_answered("Blackwood 4NT"),
             lambda ctx: [c for c in ctx.legal if is_bid(c)] + ["P"], _after_aces_ok,
             lambda ctx, c: (shows("King ask: all aces held, grand slam interest",
                                   artificial=True, forcing=True) if c == "5N" else
                             shows("Sign-off: an ace too few for slam", signoff=True) if c == "P" else
                             shows("Sign-off", signoff=True)), priority=90),
        Rule("Blackwood response (kings)", _asked("Blackwood: place the contract", "5N"),
             _response_calls(6), _count_ok("kings", 6),
             lambda ctx, c: shows({"C": "0 or 4 kings", "D": "1 king", "H": "2 kings",
                                   "S": "3 kings"}[c[1]], artificial=True), priority=90),
        Rule("Blackwood: after kings", _my_ask_answered("Blackwood: place the contract"),
             lambda ctx: [c for c in ctx.legal if is_bid(c)], _after_kings_ok,
             lambda ctx, c: shows("Sign-off", signoff=True), priority=90),
    ])


# --- Gerber with a major suit -----------------------------------------------------------
# Once a major is agreed, 4C asks for aces and 5C for kings. The answers stay a level lower than Blackwood's, so
# the asker can still stop in five of the major after hearing about kings (after Blackwood, 5NT commits to slam).
# With a minor agreed 4C could be partner's trump suit, so 4NT stays Blackwood there.

def _agreed_major(ctx: Ctx) -> str | None:
    """The major both of us have shown (bid by one, supported by the other). Once there is one, 4C is never
    natural, even if clubs were bid on the way."""
    for s in "SH":
        mine = any(is_bid(c) and c[1] == s for c in ctx.my_bids)
        his = any(is_bid(c) and c[1] == s for c in ctx.partner_bids)
        if (mine and (his or ctx.partner_info.min_len(s) >= 3)) or (his and ctx.my_info.min_len(s) >= 3):
            return s
    return None


def _jump_to_4c_over_major(ctx: Ctx) -> str | None:
    """Partner has shown a five-card major, clubs are not one of our suits and 4C is a jump: it can't be natural,
    so it agrees partner's major and asks (as after 1S-2H-2S, where responder held the support all along)."""
    if not ctx.my_bids and ctx.opp_bids:  # my first bid, over their overcall: a natural jump in a long suit
        return None
    if "3C" not in ctx.legal or any(is_bid(c) and c[1] == "C" for c in ctx.my_bids + ctx.partner_bids):
        return None
    for s in "SH":
        if ctx.partner_info.min_len(s) >= 5 and any(is_bid(c) and c[1] == s for c in ctx.partner_bids):
            return s
    return None


def _gerber_major(ctx: Ctx) -> str | None:
    return stayman_major(ctx) or _agreed_major(ctx) or _jump_to_4c_over_major(ctx)


def _gerber_situation(ctx: Ctx) -> bool:
    if "4C" not in ctx.legal or not ctx.partner_bids:
        return False
    if {"4C", "4N"} & set(ctx.my_bids + ctx.partner_bids):
        return False
    return _gerber_major(ctx) is not None


def _gerber_ok(ev, ctx, c):
    m = _gerber_major(ctx)
    fit = best_fit(ev, ctx)
    # the same strength as for Blackwood, in the agreed major
    return bool(m and fit and fit[0] == m and _blackwood_ok(ev, ctx, "4N"))


def _gerber_trump(ev, ctx) -> str:
    """The major the asker agreed when asking: the best fit in a major they know of."""
    fit = best_fit(ev, ctx)
    if fit and fit[0] in "HS":
        return fit[0]
    return _agreed_major(ctx) or "S"


def _gerber_asked(name: str, call: str):
    def check(ctx: Ctx) -> bool:
        c, rule = _rule_name_of_last_call_by(ctx, ctx.partner)
        return rule == name and c == call and ctx.calls[-1][1] == "P"
    return check


def _gerber_answered(name: str):
    def check(ctx: Ctx) -> bool:
        call, rule = _rule_name_of_last_call_by(ctx, ctx.me)
        if rule != name or ctx.calls[-1][1] not in ("P", "X"):
            return False
        _, prule = _rule_name_of_last_call_by(ctx, ctx.partner)
        return prule is not None and prule.startswith("Trump Gerber response")
    return check


GERBER_STEPS = ["D", "H", "S", "N"]  # 0/4, 1, 2, 3


def _gerber_calls(level: int):
    return [f"{level}{s}" for s in GERBER_STEPS]


def _gerber_count_ok(attr: str, level: int):
    def ok(ev, ctx, c):
        return c == f"{level}{GERBER_STEPS[getattr(ev, attr) % 4]}"
    return ok


def _gerber_partner_count(ctx: Ctx, mine: int, others: int = 0) -> int:
    """How many partner showed. The 0-or-4 step is 4 only if I hold none and partner's range has room for four
    (12 HCP of kings on top of the `others` aces they showed: a limit raise with an ace can't hold all four kings)."""
    pc, _ = _rule_name_of_last_call_by(ctx, ctx.partner)
    n = GERBER_STEPS.index(pc[1])
    if n == 0 and mine == 0:
        return 4 if ctx.partner_info.hcp[1] >= 12 + 4 * others else 0
    return n


def _partner_aces_shown(ctx: Ctx, my_aces: int) -> int:
    """The aces partner showed earlier in this ask: whatever the four aces leave after mine (the king ask promises
    all four between us)."""
    return 4 - my_aces


def _stop_in(ctx: Ctx, m: str, level: int) -> str:
    """The cheapest call that plays in `m` at `level` or above: Pass when partner's answer already is that bid."""
    for lv in range(level, 8):
        if f"{lv}{m}" in ctx.legal:
            return f"{lv}{m}"
        if ctx.last_bid == f"{lv}{m}":
            return "P"
    return "P"


def _gerber_after_aces_ok(ev, ctx, c):
    m = _gerber_trump(ev, ctx)
    total = ev.aces + _gerber_partner_count(ctx, ev.aces)
    if total <= 2:
        return c == _stop_in(ctx, m, 4)
    if total == 4:
        return c == "5C"
    return c == f"6{m}"


def _gerber_after_kings_ok(ev, ctx, c):
    m = _gerber_trump(ev, ctx)
    kings = ev.kings + _gerber_partner_count(ctx, ev.kings, _partner_aces_shown(ctx, ev.aces))
    plo, _ = partner_range(ctx)
    combined = my_value(ev, m) + plo
    if kings == 4 and combined >= 35:
        want = f"7{m}"
    elif kings <= 2 and combined < 33:
        want = _stop_in(ctx, m, 5)  # all the aces, but two kings missing and no extras: five is enough
    else:
        want = f"6{m}"
    return c == want


def _gerber_place_shows(ctx: Ctx, c: str):
    if c == "5C":
        return shows("King ask: all aces held, how many kings?", artificial=True, forcing=True)
    if c == "P" or c[0] in "45":
        return shows("Sign-off: an ace or more missing", signoff=True)
    return shows("Sign-off", signoff=True)


def _gerber_final_shows(ctx: Ctx, c: str):
    if c == "P" or c[0] == "5":
        return shows("Sign-off: kings missing", signoff=True)
    return shows("Sign-off", signoff=True)


def _trump_gerber_rules(when) -> list[Rule]:
    """4♣ asking for aces with a major as trumps, where `when` says it does, and everything after it."""
    return [
        Rule("Trump Gerber 4♣", when, "4C", _gerber_ok,
             shows("Gerber: how many aces?", artificial=True, forcing=True), priority=89),
        Rule("Trump Gerber response (aces)", _gerber_asked("Trump Gerber 4♣", "4C"), _gerber_calls(4),
             _gerber_count_ok("aces", 4),
             lambda ctx, c: shows({"D": "0 or 4 aces", "H": "1 ace", "S": "2 aces", "N": "3 aces"}[c[1]],
                                  artificial=True), priority=90),
        Rule("Trump Gerber: place the contract", _gerber_answered("Trump Gerber 4♣"),
             lambda ctx: [c for c in ctx.legal if is_bid(c)] + ["P"], _gerber_after_aces_ok,
             _gerber_place_shows, priority=90),
        Rule("Trump Gerber response (kings)", _gerber_asked("Trump Gerber: place the contract", "5C"), _gerber_calls(5),
             _gerber_count_ok("kings", 5),
             lambda ctx, c: shows({"D": "0 or 4 kings", "H": "1 king", "S": "2 kings", "N": "3 kings"}[c[1]],
                                  artificial=True), priority=90),
        Rule("Trump Gerber: after kings", _gerber_answered("Trump Gerber: place the contract"),
             lambda ctx: [c for c in ctx.legal if is_bid(c)] + ["P"], _gerber_after_kings_ok,
             _gerber_final_shows, priority=90),
    ]


GERBER_CONV = Convention(
    "gerber", "Gerber",
    "4♣ over 1NT/2NT asks for aces: 4♦=0/4, 4♥=1, 4♠=2, 4NT=3. It asks after Stayman too, when opener shows your major.",
    GERBER + _trump_gerber_rules(lambda ctx: stayman_major(ctx) is not None and "4C" in ctx.legal))

GERBER_TRUMP = Convention(
    "gerber_trump", "Gerber with a major suit",
    "Majors only: once hearts or spades are agreed, 4♣ asks for aces (4♦=0/4, 4♥=1, 4♠=2, 4NT=3) and 5♣ for kings.",
    _trump_gerber_rules(_gerber_situation), default_on=False)
