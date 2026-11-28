"""Say each thing once, again only when it changes.

A daily digest that repeats "certificate X expires soon" for 30 days teaches
people to ignore it. Each item has a stable ``key`` and a ``level`` that only
changes when the *situation* changes (14 days left -> 7 days left).

| Situation                  | Digest                           |
|----------------------------|----------------------------------|
| new item                   | shown                            |
| level changed              | shown again                      |
| unchanged                  | collapsed into "still pending: N"|
| unchanged for REMIND_DAYS  | shown once more as a reminder    |
| unseen for FORGET_DAYS     | forgotten                        |

The whole memory is one small JSON document.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

REMIND_DAYS = 7
FORGET_DAYS = 14


@dataclass(frozen=True)
class Item:
    key: str
    level: str
    text: str


@dataclass
class Decision:
    show: list[tuple[Item, str]]  # (item, reason: new | changed | reminder)
    collapsed: list[Item]
    memory: dict


def classify(memory: dict, items: list[Item], today: date) -> Decision:
    new_memory: dict = {}
    show: list[tuple[Item, str]] = []
    collapsed: list[Item] = []

    for item in items:
        prev = memory.get(item.key)
        if prev is None:
            reason = "new"
        elif prev["level"] != item.level:
            reason = "changed"
        elif today - date.fromisoformat(prev["last_shown"]) >= timedelta(days=REMIND_DAYS):
            reason = "reminder"
        else:
            reason = None

        if reason:
            show.append((item, reason))
            last_shown = today
        else:
            collapsed.append(item)
            last_shown = date.fromisoformat(prev["last_shown"])

        new_memory[item.key] = {
            "level": item.level,
            "last_seen": today.isoformat(),
            "last_shown": last_shown.isoformat(),
        }

    # Keep unseen items for a while (they may flap), then forget them.
    for key, prev in memory.items():
        if key in new_memory:
            continue
        if today - date.fromisoformat(prev["last_seen"]) < timedelta(days=FORGET_DAYS):
            new_memory[key] = prev

    return Decision(show=show, collapsed=collapsed, memory=new_memory)
