"""Convention registry. Order matters only for ties in rule priority."""
from ..engine import BiddingEngine
from ..rules import Convention
from .competitive import COMPETITIVE, NEGATIVE_DOUBLES
from .general import GENERAL
from .notrump import JACOBY_CONV, MINOR_T_CONV, NOTRUMP, STAYMAN_CONV
from .openings import OPENINGS, PREEMPTS, WEAK_TWOS
from .slam import BLACKWOOD, GERBER_CONV, GERBER_TRUMP
from .strong_and_weak import PREEMPT_RESP, STRONG_2C_CONV, WEAK_TWO_RESP
from .suits import JACOBY_2NT, OPENER_REBIDS, SUIT_RESPONSES

ALL_CONVENTIONS: list[Convention] = [
    OPENINGS, STRONG_2C_CONV, WEAK_TWOS, PREEMPTS,
    NOTRUMP, STAYMAN_CONV, JACOBY_CONV, MINOR_T_CONV, GERBER_CONV,
    SUIT_RESPONSES, JACOBY_2NT, OPENER_REBIDS, WEAK_TWO_RESP, PREEMPT_RESP,
    COMPETITIVE, NEGATIVE_DOUBLES, BLACKWOOD, GERBER_TRUMP, GENERAL,
]

BY_ID = {c.id: c for c in ALL_CONVENTIONS}


def make_engine(enabled: set[str] | None = None) -> BiddingEngine:
    return BiddingEngine(ALL_CONVENTIONS, enabled)


# The switchable conventions and the lessons on the base system, grouped by when they come up, in the order the
# app lists them (table menu and Learn & practice).
GROUPS: list[tuple[str, list[str]]] = [
    ("Openings", ["strong_2c", "weak_twos", "preempts"]),
    ("After 1NT or 2NT", ["stayman", "jacoby", "minor_transfer", "gerber"]),
    ("After 1♥ or 1♠", ["major_raises", "jacoby_2nt"]),
    ("When they bid", ["overcalls", "takeout_doubles", "negative_doubles"]),
    ("Slam", ["blackwood", "gerber_trump"]),
]
GROUP_OF = {i: g for g, ids in GROUPS for i in ids}
_ORDER = {i: n for n, i in enumerate(i for _, ids in GROUPS for i in ids)}


def in_group_order(items: list[dict]) -> list[dict]:
    """`items` (each with an id) tagged with their group and sorted into the app's order; the rest keep theirs, last."""
    tagged = [{**x, "group": GROUP_OF.get(x["id"], "")} for x in items]
    return sorted(tagged, key=lambda x: _ORDER.get(x["id"], len(_ORDER)))


def convention_list() -> list[dict]:
    from ..lessons import LESSONS
    return in_group_order([{**c.summary(), "lesson": c.id in LESSONS} for c in ALL_CONVENTIONS])


def requirements(conv: str) -> set[str]:
    """`conv` plus the conventions its rules need (e.g. minor transfers need Jacoby)."""
    out = {conv}
    for r in BY_ID[conv].rules:
        out.update(r.needs)
    return out


# Practicing a convention switches off the ones that would take its place: with Gerber with a major suit on,
# Blackwood never comes up once a major is agreed.
PRACTICE_OFF = {"blackwood": {"gerber_trump"}}


def practice_conventions(conv: str, on: set[str]) -> set[str]:
    """The conventions on while practicing `conv`, starting from `on`."""
    return (set(on) | requirements(conv)) - PRACTICE_OFF.get(conv, set())
