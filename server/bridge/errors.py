"""Errors the server hit since it started, for the Admin page's Load tab, and the owner's phone at most once a day.

Everything the server's code or uvicorn logs as an error is counted here by kind, as well as going to the log stream as
before. Kept in memory only: a restart starts afresh, and the log stream has the details.
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

KEEP = 20  # kinds of error listed; the ones seen longest ago go first
LOGGERS = ("bridge", "uvicorn.error", "asyncio")


class Errors(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.since = time.time()
        self.on_error: Callable[[], None] | None = None
        self._kinds: dict[str, dict] = {}
        self._rows = threading.Lock()
        self._out = logging.StreamHandler()

    def watch(self) -> None:
        for name in LOGGERS:
            logger = logging.getLogger(name)
            if self not in logger.handlers:
                logger.addHandler(self)

    def emit(self, record: logging.LogRecord) -> None:
        # Python prints a logger's warnings by itself only while it has no handler, so with this one it's done here
        if not any(h is not self for name in (record.name.split(".")[0], None)
                   for h in logging.getLogger(name).handlers):
            self._out.handle(record)
        if record.levelno < logging.ERROR:
            return
        try:
            self._note(record)
            if self.on_error:
                self.on_error()
        except Exception:  # noqa: BLE001  counting errors must never cause one
            self.handleError(record)

    def _note(self, record: logging.LogRecord) -> None:
        exc = record.exc_info[1] if record.exc_info else None
        # by the message before its details are filled in, so one problem at ten tables is one line
        kind = f"{record.msg}|{type(exc).__name__ if exc else ''}"[:300]
        what = record.getMessage().splitlines()[0][:200] if record.getMessage() else "Error"
        if exc is not None:
            what += f" ({type(exc).__name__}: {str(exc)[:120]})"
        what = what[:1].upper() + what[1:]
        with self._rows:
            seen = self._kinds.pop(kind, None)  # put back last, so the oldest is first to go
            self._kinds[kind] = {"what": what, "count": (seen["count"] if seen else 0) + 1, "last": time.time()}
            while len(self._kinds) > KEEP:
                del self._kinds[next(iter(self._kinds))]

    def summary(self) -> dict:
        """When counting began, and each kind of error: what it says, how often and when last, newest first."""
        with self._rows:
            return {"since": self.since, "rows": [dict(r) for r in reversed(self._kinds.values())]}


errors = Errors()
