"""Entry point skeleton: one function, routed by event.

A serverless function (or any worker) receives either a scheduler payload like
``{"flow": "newspaper"}`` or a bus event with a ``detail-type``. Both resolve to
a named flow. Unknown flows are reported, never silently dropped.

Register flows with ``@flow("name")`` and keep each one small. Real flows would
call ``newspaper.publish``, ``peak`` flows, an investigation relay and so on.
"""
from __future__ import annotations

from typing import Callable

Flow = Callable[[dict], dict]

FLOWS: dict[str, Flow] = {}

# Bus events that have no explicit "flow" key map here.
EVENT_ROUTES = {"Investigation Completed": "investigation"}


def flow(name: str) -> Callable[[Flow], Flow]:
    def register(fn: Flow) -> Flow:
        FLOWS[name] = fn
        return fn
    return register


def resolve(event: dict) -> str | None:
    return event.get("flow") or EVENT_ROUTES.get(event.get("detail-type", ""))


def handle(event: dict, context: object = None) -> dict:
    name = resolve(event)
    fn = FLOWS.get(name or "")
    if fn is None:
        return {"ok": False, "error": f"unknown flow: {name}"}
    return fn(event)


@flow("ping")
def ping(event: dict) -> dict:
    return {"ok": True, "flow": "ping"}


@flow("investigation")
def investigation(event: dict) -> dict:
    """Skeleton: match the event to its agent space, relay a short summary once."""
    # 1. find the space from event["detail"]; ignore unlisted spaces
    # 2. claim f"investigation/{task_id}" (claims.post_once)
    # 3. post cause / impact / action in the incident thread
    return {"ok": True, "flow": "investigation", "todo": True}
