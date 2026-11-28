"""Post-once guarantee without a database.

Event buses deliver at least once, chat platforms retry, schedulers can fire
twice. Before any side effect, a worker *claims* a key. Only the first writer
wins; everyone else skips. If the side effect fails, the claim is released so a
retry can succeed.

The only primitive needed is an atomic "create if absent":

* local filesystem: ``os.open(path, O_CREAT | O_EXCL)``
* object storage: a conditional write (S3 ``PutObject`` with
  ``If-None-Match: *``), which fails if the key already exists

Swap the store, keep the logic.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Protocol


class ClaimStore(Protocol):
    def claim(self, key: str) -> bool:
        """Return True if this caller is the first to claim ``key``."""

    def release(self, key: str) -> None:
        """Forget a claim, so the work can be retried."""


class FileClaimStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = key.replace("/", "__")
        return self.root / safe

    def claim(self, key: str) -> bool:
        try:
            fd = os.open(self._path(key), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
        os.close(fd)
        return True

    def release(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class MemoryClaimStore:
    """For tests."""

    def __init__(self) -> None:
        self._keys: set[str] = set()

    def claim(self, key: str) -> bool:
        if key in self._keys:
            return False
        self._keys.add(key)
        return True

    def release(self, key: str) -> None:
        self._keys.discard(key)


def post_once(store: ClaimStore, key: str, send: Callable[[], None]) -> bool:
    """Run ``send`` at most once per ``key``. Returns True if it ran."""
    if not store.claim(key):
        return False
    try:
        send()
    except Exception:
        store.release(key)  # a failed post must not block the retry
        raise
    return True
