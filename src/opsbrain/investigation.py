"""What the bot does on its own when an investigation completes.

An alert becomes an incident, an investigation agent works on it (its own
integration, not ours) and emits a "completed" event. This module is the whole
automatic path from that event to four lines in the right thread:

1. ignore spaces we do not know about
2. claim the task id, so a duplicated event posts once
3. drop noise: linked sub-tasks, housekeeping with no incident, "no impact" health events
4. build four lines from the agent's own summary, no extra model call
5. find the incident thread (latest message that mentions the incident id,
   searched in a bounded lookback), else the channel root
6. post live, or in shadow mode to a test channel with a link to where it would go

Reading and relaying are automatic. Acting (paging, reports, cards) is not here
on purpose.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from .claims import ClaimStore

LOOKBACK_HOURS = 72
LINE_MAX = 170


@dataclass(frozen=True)
class Task:
    id: str
    title: str = ""
    severity: str = ""
    incident_ref: str | None = None      # None: the agent's own housekeeping
    primary_task_id: str | None = None   # set: a linked sub-task
    kind: str = "incident"               # "incident" | "health"
    verdict: str | None = None           # health events: IMPACT | NO_IMPACT | INCONCLUSIVE
    cause: str = ""
    impact: str = ""
    action: str = ""


def should_post(task: Task) -> tuple[bool, str]:
    if task.primary_task_id:
        return False, "linked_task"
    if not task.incident_ref:
        return False, "housekeeping"
    if task.kind == "health" and task.verdict == "NO_IMPACT":
        return False, "no_impact"  # silence is the useful answer
    return True, "ok"


def clean(sentence: str, limit: int = LINE_MAX) -> str:
    """One plain sentence: no label, parentheses or dashes, cut at a clause boundary."""
    s = re.sub(r"^\s*(cause|impact|action)\s*:\s*", "", sentence, flags=re.IGNORECASE)
    s = re.sub(r"\([^)]*\)", "", s)
    s = re.sub(r"\s+[-–—]{1,2}\s+", ", ", s)
    s = re.sub(r"\s+", " ", s).strip(" ,;")
    if len(s) > limit:
        cut = max(s.rfind(", ", 0, limit), s.rfind("; ", 0, limit))
        s = s[:cut] if cut > limit // 2 else s[: s.rfind(" ", 0, limit)]
    return s.rstrip(" ,;.") + "."


def summary(task: Task) -> str:
    head = f"*Investigation complete* · {task.title} · {task.severity}".rstrip(" ·")
    return "\n".join([
        head,
        f"*Cause:* {clean(task.cause)}",
        f"*Impact:* {clean(task.impact)}",
        f"*Action:* {clean(task.action)}",
    ])


def find_thread(messages: list[dict], incident_ref: str, now: datetime,
                lookback_hours: int = LOOKBACK_HOURS) -> str | None:
    """Latest channel message mentioning the incident id inside the lookback."""
    oldest = (now - timedelta(hours=lookback_hours)).timestamp()
    best = None
    for m in messages:
        ts = float(m["ts"])
        if ts >= oldest and incident_ref in m.get("text", ""):
            if best is None or ts > float(best["ts"]):
                best = m
    return best["ts"] if best else None


def handle_completed(event: dict, *, spaces: dict[str, str], claims: ClaimStore,
                     fetch_task: Callable[[str], Task],
                     history: Callable[[str], list[dict]],
                     post: Callable[[str, str, str | None], None],
                     now: datetime, mode: str = "live", test_channel: str | None = None) -> dict:
    """``spaces`` maps a known space id to its channel."""
    detail = event.get("detail", {})
    channel = spaces.get(detail.get("space_id", ""))
    if channel is None:
        return {"skipped": "unknown_space"}

    task_id = detail["task_id"]
    key = f"investigation/{task_id}"
    if not claims.claim(key):
        return {"skipped": "duplicate"}

    try:
        task = fetch_task(task_id)
        ok, reason = should_post(task)
        if not ok:
            return {"skipped": reason}

        text = summary(task)
        thread = find_thread(history(channel), task.incident_ref or "", now)

        if mode == "shadow" and test_channel:
            where = f"{channel} thread {thread}" if thread else f"{channel} root"
            post(test_channel, f"(shadow) would post in {where}:\n{text}", None)
        else:
            post(channel, text, thread)
        return {"posted": True, "thread": thread}
    except Exception:
        claims.release(key)  # a failed post must not block the retry
        raise
