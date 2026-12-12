"""A player's own thinking, done on their own phone or tablet at a table on the server.

At a table with other people the server plays the bots, since they hold cards the players can't see. But a player's
hint, the layouts behind the review's odds for their cards, and their second table use only what that player can see
(or, for the second table, a board that is over and open), so a device that thinks about as fast as the server or
faster (its monthly speed check, web/src/offline.ts) does that work itself, in the same engine it plays offline with.
That leaves the server's solver for the bots.

The server hands the device a job: a function named in JOBS and its arguments, pickled (the server is the one
sending it, and the engine goes as the conventions it plays). The device runs it (`run`) and answers in JSON, never a
pickle, and the server checks the answer (`check_*`) before using it. A device that doesn't answer in time, or answers
nonsense, changes nothing: the server does that piece itself, as it always has.
"""
from __future__ import annotations

import base64
import copyreg
import io
import json
import pickle
import random
from functools import lru_cache

from ..bidding.conventions import make_engine
from ..bidding.engine import BiddingEngine
from ..bots.view import BotView
from ..core.cards import RANKS, SUITS

HINT_WAIT = 20.0  # seconds a device has to answer a hint, before the server works it out itself
TRICKS_WAIT = 30.0  # ... the layouts for one card's odds
SECOND_WAIT = 60.0  # ... a second table


@lru_cache(maxsize=8)
def engine_for(enabled: frozenset) -> BiddingEngine:
    return make_engine(set(enabled))


class _Pickler(pickle.Pickler):
    dispatch_table = copyreg.dispatch_table.copy()
    dispatch_table[BiddingEngine] = lambda e: (engine_for, (frozenset(e.enabled),))


def pack(name: str, *args) -> str:
    """A job for a device: JOBS[name](*args), as text for a WebSocket message."""
    buf = io.BytesIO()
    _Pickler(buf, protocol=pickle.HIGHEST_PROTOCOL).dump((name, args))
    return base64.b64encode(buf.getvalue()).decode()


# --- on the device --------------------------------------------------------------------------------------------------
def _hint(view: BotView, engine: BiddingEngine, seed: int) -> dict:
    """The hint as the server works it out (Room._work_hint): the first answer, and a close call's firmed-up one."""
    from .table import card_hint_first, card_hint_more
    rng = random.Random(seed)
    first, close = card_hint_first(view, engine, rng)
    final = card_hint_more(view, engine, close, random.Random(rng.random())) if close is not None else first
    return {"first": first, "final": final}


def _tricks(view: BotView, engine: BiddingEngine, seed: int, n: int) -> dict:
    """Each legal card's tricks on `n` layouts dealt from what the player could see (odds.layout_tricks)."""
    from .odds import layout_tricks
    return layout_tricks(view, engine, random.Random(seed), n)


def _second(*args) -> dict:
    from .second import second_table
    *rest, seed = args
    return second_table(*rest, random.Random(seed))


JOBS = {"hint": _hint, "tricks": _tricks, "second": _second}


def run(job: str) -> str:
    """On the device: do one job from `pack`, and give the answer as JSON."""
    try:
        name, args = pickle.loads(base64.b64decode(job))
        return json.dumps({"ok": JOBS[name](*args)})
    except Exception as exc:  # noqa: BLE001 - the server does it instead
        return json.dumps({"error": str(exc)[:200]})


# --- back on the server: is the answer sound? ----------------------------------------------------------------------
CARDS = {s + r for s in SUITS for r in RANKS}


def _short(x, n: int = 300) -> bool:
    return isinstance(x, str) and len(x) <= n


def _card(x) -> bool:
    return isinstance(x, str) and x in CARDS


def _pct(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 100


def check_hint(h, view: BotView, decision: str) -> dict | None:
    """A card hint from a device, if it's the shape the server would send and names a card the player can play."""
    if not isinstance(h, dict) or h.get("type") != "hint" or h.get("card") not in view.legal or h.get("seat") != view.seat:
        return None
    if not all(c in view.legal for c in h.get("equal") or []) or not isinstance(h.get("equal", []), list):
        return None
    for o in h.get("odds") or []:
        if not (isinstance(o, dict) and o.get("card") in view.legal and _pct(o.get("pct"))):
            return None
    keep = {k: h[k] for k in ("type", "phase", "seat", "card", "equal", "samples", "odds", "goal", "firming") if k in h}
    if not isinstance(keep.get("samples", 0), int) or keep.get("goal") not in (None, "make", "beat"):
        return None
    for k in ("why", "signal", "extra"):  # words and the odds behind them: shown to this player only
        if k in h and len(json.dumps(h[k])) <= 2000:
            keep[k] = h[k]
    keep["decision"] = decision
    return keep


def check_tricks(d, view: BotView, n: int) -> dict[str, list[int]] | None:
    """Each legal card's tricks on the same layouts, at most `n` of them, each 0 to 13."""
    if not isinstance(d, dict) or set(d) != set(view.legal):
        return None
    sizes = {len(v) if isinstance(v, list) else -1 for v in d.values()}
    if len(sizes) != 1 or not 0 < next(iter(sizes)) <= n:
        return None
    if not all(isinstance(t, int) and not isinstance(t, bool) and 0 <= t <= 13 for v in d.values() for t in v):
        return None
    return d


def check_second(out, seat: str) -> dict | None:
    """A second table's result from a device, if it's the right shape. Its scores and IMPs are worked out again on the
    server from the contract and tricks (Room._second_tables), so only the play itself comes from the device."""
    from .second import SIDE
    if not isinstance(out, dict) or out.get("seat") != seat or out.get("side") != SIDE:
        return None  # wrong seat, or an app still running an older engine (level 10 only in the player's seat)
    c = out.get("contract")
    if c is not None and not (isinstance(c, dict) and isinstance(c.get("level"), int) and 1 <= c["level"] <= 7
                              and c.get("strain") in ("C", "D", "H", "S", "N") and c.get("declarer") in ("N", "E", "S", "W")):
        return None
    t = out.get("tricks")
    if not (isinstance(t, int) and 0 <= t <= 13):
        return None
    play = out.get("play")
    if not (isinstance(play, list) and len(play) <= 52 and all(
            isinstance(p, list) and len(p) == 2 and p[0] in ("N", "E", "S", "W") and _card(p[1]) for p in play)):
        return None
    if not isinstance(out.get("auction"), list) or len(json.dumps(out["auction"])) > 20000:
        return None
    return out
