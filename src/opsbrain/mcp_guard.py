"""A bounded, read-only door for an agent: guard rails around a log search tool.

The agent supplies parameters; the server builds the query. Most of the
security model is that one sentence. This skeleton shows the rails and leaves
the backend (OpenSearch, Loki, a SQL view...) to you.

Rails, in the order a request meets them:
tool allowlist -> index allowlist -> bounded window -> mandatory filters ->
bounded rows -> field allowlist -> redaction -> truncation.
Add network-level limits too (reserved concurrency, API throttling, auth).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

Backend = Callable[[dict], list[dict]]

REDACTIONS = [
    (re.compile(r"(?i)bearer\s+[a-z0-9._\-]+"), "Bearer [redacted]"),
    (re.compile(r"(?i)(password|secret|token|api[_-]?key)(\s*[=:]\s*)\S+"), r"\1\2[redacted]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    (re.compile(r"\b\d{13,19}\b"), "[number]"),
]


@dataclass(frozen=True)
class Limits:
    default_window_minutes: int = 15
    max_window_minutes: int = 24 * 60
    max_rows: int = 50
    max_text_chars: int = 200
    max_message_chars: int = 400


def redact(value: str) -> str:
    for pattern, repl in REDACTIONS:
        value = pattern.sub(repl, value)
    return value


class BoundedLogTools:
    TOOLS = frozenset({"search_logs"})  # an added tool is not callable by accident

    def __init__(self, backend: Backend, *, allowed_indices: set[str],
                 mandatory_filters: list[dict], return_fields: set[str],
                 limits: Limits = Limits()):
        self.backend = backend
        self.allowed_indices = allowed_indices
        self.mandatory_filters = mandatory_filters
        self.return_fields = return_fields
        self.limits = limits

    def call(self, tool: str, params: dict) -> dict:
        if tool not in self.TOOLS:
            raise ValueError(f"unknown tool: {tool}")
        return getattr(self, tool)(**params)

    def search_logs(self, index: str, service: str | None = None,
                    window_minutes: int | None = None, severity: str = "ERROR",
                    text: str | None = None) -> dict:
        if index not in self.allowed_indices:
            raise ValueError(f"index not allowed: {index}")

        lim = self.limits
        window = min(window_minutes or lim.default_window_minutes, lim.max_window_minutes)

        filters = [{"severity": severity}] + list(self.mandatory_filters)
        if service:
            filters.append({"service": service})

        query = {
            "index": index,
            "window_minutes": window,
            "filters": filters,
            "text": (text or "")[: lim.max_text_chars] or None,
            "size": lim.max_rows,
        }
        rows = self.backend(query)[: lim.max_rows]

        events = [
            {
                k: (redact(str(v))[: lim.max_message_chars] if isinstance(v, str) else v)
                for k, v in row.items()
                if k in self.return_fields  # a newly indexed field is never leaked by default
            }
            for row in rows
        ]
        # The same evidence contract every time, so findings can be checked against it.
        return {"window_minutes": window, "count": len(events), "events": events}
