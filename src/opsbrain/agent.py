"""Talking to an investigation agent without becoming one.

The Brain orchestrates: it routes a question to the right agent space, gives the
agent the team context a good teammate would bring, and labels where the answer
came from. The agent does the reasoning and has the live access.

``AgentClient`` is the only thing to implement for a real provider.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from . import retrieval
from .vault import Note


class AgentClient(Protocol):
    def ask(self, space: str, question: str, context: str = "") -> str: ...


@dataclass(frozen=True)
class Route:
    space: str
    keywords: tuple[str, ...]


class Router:
    """Naming a topic wins; otherwise the default space answers."""

    def __init__(self, routes: list[Route], default_space: str):
        self.routes = routes
        self.default_space = default_space

    def space_for(self, question: str) -> str:
        q = question.lower()
        for r in self.routes:
            if any(k in q for k in r.keywords):
                return r.space
        return self.default_space


def build_context(question: str, glossary: dict[str, list[str]], hits: list[retrieval.Hit]) -> str:
    """What a fresh agent chat does not know: jargon, the system page, who is on call."""
    terms = retrieval.expand(question, glossary) - set(retrieval.expand(question, {}))
    parts = []
    if terms:
        parts.append("Team terms: " + ", ".join(sorted(terms)))
    for h in hits[:2]:
        parts.append(f"From {h.path}: " + " ".join(h.lines))
    return "\n".join(parts)


def ask(question: str, notes: list[Note], glossary: dict[str, list[str]],
        agent: AgentClient, router: Router) -> str:
    """Vault first, then the agent. Never a dry "not found" when someone can look."""
    hits = retrieval.search(notes, question, glossary)
    context = build_context(question, glossary, hits)
    return retrieval.answer_or_escalate(
        question, hits, lambda q: agent.ask(router.space_for(q), q, context)
    )


class FakeAgent:
    """Stand-in for tests and demos."""

    def ask(self, space: str, question: str, context: str = "") -> str:
        return f"[{space}] I looked at the connected infrastructure for: {question}"
