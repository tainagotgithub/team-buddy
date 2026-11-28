"""Verify an inbound chat-platform webhook (Slack signing scheme).

Reject when the timestamp is old (replay) or the HMAC does not match. Compare
in constant time. Ack fast and do the real work asynchronously, otherwise the
platform retries and you see the same event twice (see ``claims.py``).
"""
from __future__ import annotations

import hashlib
import hmac
import time

MAX_AGE_SECONDS = 5 * 60


def sign(secret: str, timestamp: str, body: str) -> str:
    base = f"v0:{timestamp}:{body}".encode()
    return "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()


def verify(secret: str, timestamp: str, body: str, signature: str, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    try:
        if abs(now - int(timestamp)) > MAX_AGE_SECONDS:
            return False
    except ValueError:
        return False
    return hmac.compare_digest(sign(secret, timestamp, body), signature)
