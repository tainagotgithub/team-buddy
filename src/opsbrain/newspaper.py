"""Daily digest built from collector state, with no LLM in the base path.

State files are markdown; each item is a bullet ``- key | level | text``.
The digest is deterministic: repeat-suppression decides what is worth showing,
claims guarantee it is posted once per day, and an optional ``summarize``
hook can turn the result into prose. The LLM never talks to a source.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from . import vault
from .claims import ClaimStore, post_once
from .repeat import Item, classify

GREETINGS = ["Good morning, team", "Here is what slipped by", "Quick read before standup"]
MONDAY_GREETINGS = ["Weekend recap"]


def window(today: date) -> tuple[date, date]:
    """Each edition covers everything since the previous one.

    Monday reaches back to Friday so the weekend is not lost.
    """
    start = today - timedelta(days=3 if today.weekday() == 0 else 1)
    return start, today


def greeting(today: date) -> str:
    pool = MONDAY_GREETINGS if today.weekday() == 0 else GREETINGS
    return pool[today.toordinal() % len(pool)]  # deterministic by date


def read_items(state_dir: Path) -> list[Item]:
    items = []
    for note in vault.load(state_dir):
        for line in note.body.splitlines():
            if line.startswith("- ") and line.count("|") >= 2:
                key, level, text = (p.strip() for p in line[2:].split("|", 2))
                items.append(Item(key, level, text))
    return items


def render(today: date, shown, collapsed) -> str:
    start, end = window(today)
    lines = [f"{greeting(today)} ({start} -> {end})", ""]
    for item, reason in shown:
        tag = "" if reason == "new" else f" [{reason}]"
        lines.append(f"- {item.text}{tag}")
    if collapsed:
        lines.append(f"- still pending: {len(collapsed)}")
    if not shown and not collapsed:
        lines.append("Nothing needs attention.")  # curation can return zero
    return "\n".join(lines)


def publish(today: date, state_dir: Path, memory_file: Path, claims: ClaimStore,
            send: Callable[[str], None],
            summarize: Callable[[str], str] | None = None) -> str | None:
    memory = json.loads(memory_file.read_text()) if memory_file.exists() else {}
    decision = classify(memory, read_items(state_dir), today)
    text = render(today, decision.show, decision.collapsed)
    if summarize:
        text = summarize(text)

    posted = post_once(claims, f"newspaper/{today.isoformat()}", lambda: send(text))
    if posted:  # only advance memory when the post really went out
        memory_file.write_text(json.dumps(decision.memory, indent=2))
        return text
    return None
