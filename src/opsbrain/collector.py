"""Example collector: fetch from a source, write markdown, nothing else.

A collector has no LLM and no opinions. Its only contract is: produce a
front-mattered markdown file with ``generated_at``. Any single collector can
fail without taking the others down, and a staleness check can alarm on old
``generated_at`` values.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable

from . import vault

Source = Callable[[], list[dict]]


def collect(source: Source, out: Path, *, title: str, now: datetime | None = None) -> int:
    rows = source()
    body = "\n".join(f"- {r['key']} | {r['level']} | {r['text']}" for r in rows) + "\n"
    vault.write_generated(out, title=title, kind="state", body=body, tags=["state"], now=now)
    return len(rows)


def fake_certificates() -> list[dict]:
    """Stand-in for a real API call (certificate manager, ticket board, pager...)."""
    return [
        {"key": "cert:api.example.com", "level": "14d", "text": "Certificate for api.example.com expires in 14 days"},
        {"key": "cert:www.example.com", "level": "40d", "text": "Certificate for www.example.com expires in 40 days"},
    ]
