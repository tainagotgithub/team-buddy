"""Synonyms as data, not as regex scattered through the code.

Each group (a check, a system, a service) declares its own aliases in config.
Matching normalizes both sides and compares stems, so "usages", "usage" and
"uso" meet in the middle. Adding a synonym is a config change reviewed like any
other, with no change to the matching code.

    {"cpu": ["processor", "processador", "cpu load"],
     "disk": ["storage", "volume", "iops"]}
"""
from __future__ import annotations

import re

from .intent import normalize

# Longest first. Deliberately small and dumb: predictable beats clever here.
SUFFIXES = ("amentos", "amento", "coes", "cao", "mente", "ando", "ados", "ada", "ado",
            "ing", "ies", "ed", "es", "s")
MIN_STEM = 3


def stem(word: str) -> str:
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= MIN_STEM:
            return word[: -len(suffix)]
    return word


def stems(text: str) -> tuple[str, ...]:
    return tuple(stem(w) for w in re.findall(r"[a-z0-9]+", normalize(text)))


def _contains(haystack: tuple[str, ...], needle: tuple[str, ...]) -> bool:
    n = len(needle)
    return n > 0 and any(haystack[i:i + n] == needle for i in range(len(haystack) - n + 1))


class AliasIndex:
    """``groups`` maps a group name to its aliases. The name itself is an alias too."""

    def __init__(self, groups: dict[str, list[str]]):
        self._phrases = {
            name: [stems(a) for a in {name, *aliases} if stems(a)]
            for name, aliases in groups.items()
        }

    def match(self, text: str) -> set[str]:
        tokens = stems(text)
        return {name for name, phrases in self._phrases.items()
                if any(_contains(tokens, p) for p in phrases)}
