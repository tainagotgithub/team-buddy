"""Retrieval protocol: cheap, bounded and cited.

1. Read the index (one line per document), never glob blindly.
2. Expand jargon through the glossary (keyword search is the engine, so
   aliases are what make internal names findable).
3. Open at most MAX_FILES files.
4. Cite ``path`` and ``generated_at`` for every claim.
5. If nothing matches, say so. Do not answer from general knowledge.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .vault import Note

MAX_FILES = 5


@dataclass
class Hit:
    path: str
    generated_at: str
    score: int
    lines: list[str]


def build_index(notes: list[Note]) -> str:
    rows = []
    for n in notes:
        rows.append(f"{n.path} | {n.meta.get('type', '?')} | {n.title} | {','.join(n.tags)}")
    return "\n".join(rows)


def parse_glossary(text: str) -> dict[str, list[str]]:
    """Lines like ``- term: alias one, alias two``."""
    out: dict[str, list[str]] = {}
    for line in text.splitlines():
        m = re.match(r"-\s*([\w-]+):\s*(.+)", line)
        if m:
            out[m.group(1).lower()] = [a.strip().lower() for a in m.group(2).split(",")]
    return out


def expand(query: str, glossary: dict[str, list[str]]) -> set[str]:
    terms = set(re.findall(r"[\w-]+", query.lower()))
    for t in list(terms):
        terms.update(glossary.get(t, []))
    return terms


def search(notes: list[Note], query: str, glossary: dict[str, list[str]] | None = None) -> list[Hit]:
    terms = expand(query, glossary or {})
    hits = []
    for n in notes:
        haystack = f"{n.title} {' '.join(n.tags)} {n.body}".lower()
        score = sum(haystack.count(t) for t in terms)
        if not score:
            continue
        lines = [l.strip() for l in n.body.splitlines() if any(t in l.lower() for t in terms)][:3]
        hits.append(Hit(str(n.path), n.meta.get("generated_at", "unknown"), score, lines))
    hits.sort(key=lambda h: h.score, reverse=True)
    return hits[:MAX_FILES]


def answer(hits: list[Hit]) -> str:
    if not hits:
        return "Not in the vault."
    out = []
    for h in hits:
        out.append(f"- {h.path} (generated_at: {h.generated_at})")
        out.extend(f"    > {l}" for l in h.lines)
    return "\n".join(out)


def answer_or_escalate(query: str, hits: list[Hit], escalate=None) -> str:
    """Never a dry "not found" when something else can still look.

    The vault knows what people wrote down; an infrastructure agent knows what
    is deployed. Say which one an answer came from, and only fall back to
    "not found" when there is nobody left to ask.
    """
    if hits:
        return "From the vault:\n" + answer(hits)
    if escalate is None:
        return "Not in the vault."
    return "Not in the vault, so I asked the infrastructure agent:\n" + escalate(query)
