"""Calling a model through a managed API (the Bedrock Converse shape), carefully.

Four habits, each learned the hard way:

1. **Two tiers, chosen by role.** ``triage`` is small and cheap (classification,
   signal vs noise, structured extraction). ``generation`` is stronger
   (narrative, distillation). Code asks for a tier, never for a model id.
2. **Pinned ids, never aliases.** A floating alias changes behavior under you.
3. **An input cap per job.** A scoping bug that sweeps the whole corpus into a
   prompt should fail loudly before it costs money.
4. **Read output defensively.** The first content block is not always text
   (a reasoning block can come first), so never index ``content[0]["text"]``.
   Do not send parameters a newer model may reject (temperature, for example)
   unless you need them.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

TIERS = ("triage", "generation")
FLOATING = ("latest", "alias")


class ConverseAPI(Protocol):
    def converse(self, **kwargs: Any) -> dict: ...


@dataclass(frozen=True)
class Models:
    triage: str       # pinned id of the small, fast model
    generation: str   # pinned id of the stronger model


def validate_pinned(model_id: str) -> str:
    if not model_id or any(word in model_id.lower() for word in FLOATING):
        raise ValueError(f"model must be a pinned id, got: {model_id!r}")
    return model_id


def approx_tokens(text: str) -> int:
    return len(text) // 4  # good enough for a guard rail


def text_of(response: dict) -> str:
    blocks = response.get("output", {}).get("message", {}).get("content", [])
    return "".join(b["text"] for b in blocks if "text" in b).strip()  # skips reasoning blocks


def converse(api: ConverseAPI, models: Models, prompt: str, *, tier: str = "triage",
             system: str = "", max_tokens: int = 1024, max_input_tokens: int = 120_000) -> str:
    if tier not in TIERS:
        raise ValueError(f"unknown tier: {tier}")
    model_id = validate_pinned(getattr(models, tier))

    if approx_tokens(prompt + system) > max_input_tokens:
        raise ValueError("input exceeds the cap: narrow the scope or raise the cap deliberately")

    kwargs: dict[str, Any] = {
        "modelId": model_id,
        "messages": [{"role": "user", "content": [{"text": prompt}]}],
        "inferenceConfig": {"maxTokens": max_tokens},
    }
    if system:
        kwargs["system"] = [{"text": system}]
    return text_of(api.converse(**kwargs))
