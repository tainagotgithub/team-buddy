"""Supervise a coding agent through the agent you already trust.

The Brain holds no credentials for the coding agent. When an answer carries a
session link, it keeps asking the *same investigation agent chat* what the
coding agent did since the last check, for a bounded time.

Protocol (one word, case-insensitive, optionally followed by text):

* ``NO_UPDATE``  nothing new, post nothing, keep waiting
* ``WAITING``    the coding agent needs a human, post and stop
* ``DONE``       finished, post and stop
* anything else  a short progress report, post and keep waiting
"""
from __future__ import annotations

import time
from typing import Callable

QUESTION = (
    "What did the coding agent do since the last check? Answer with exactly one of "
    "NO_UPDATE, WAITING or DONE, optionally followed by a short report."
)


def supervise(ask: Callable[[str], str], post: Callable[[str], None], *,
              max_checks: int = 60, interval: float = 60.0,
              should_stop: Callable[[], bool] = lambda: False,
              sleep: Callable[[float], None] = time.sleep) -> str:
    """Returns ``done``, ``waiting``, ``stopped`` or ``timeout``."""
    for _ in range(max_checks):
        if should_stop():  # a per-thread "stop" mark, honored by every follow-up flow
            return "stopped"
        reply = ask(QUESTION).strip()
        head = (reply.split(None, 1) or [""])[0].rstrip(":").upper()

        if head != "NO_UPDATE" and reply:
            post(reply)
        if head == "DONE":
            return "done"
        if head == "WAITING":
            return "waiting"
        sleep(interval)
    return "timeout"
