"""A vault is a folder of markdown files, each with front matter.

Front matter is what makes a file visible to retrieval, and ``generated_at``
is how a reader decides whether to trust it. Generated files always carry it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class Note:
    path: Path
    meta: dict
    body: str

    @property
    def title(self) -> str:
        return self.meta.get("title", self.path.stem)

    @property
    def tags(self) -> list[str]:
        return self.meta.get("tags", [])


def _value(raw: str):
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        return [p.strip() for p in raw[1:-1].split(",") if p.strip()]
    return raw


def parse(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    head, _, body = text[4:].partition("\n---\n")
    meta = {}
    for line in head.splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            meta[k.strip()] = _value(v)
    return meta, body.lstrip("\n")


def load(root: str | Path) -> list[Note]:
    root = Path(root)
    notes = []
    for p in sorted(root.rglob("*.md")):
        meta, body = parse(p.read_text(encoding="utf-8"))
        if meta:  # no front matter = invisible, by design
            notes.append(Note(p.relative_to(root), meta, body))
    return notes


def write_generated(path: Path, *, title: str, kind: str, body: str,
                    tags: list[str] | None = None, now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    front = (
        "---\n"
        f"type: {kind}\n"
        f"title: {title}\n"
        f"tags: [{', '.join(tags or [])}]\n"
        "generated_by: collector\n"
        f"generated_at: {stamp}\n"
        "---\n\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(front + body, encoding="utf-8")
