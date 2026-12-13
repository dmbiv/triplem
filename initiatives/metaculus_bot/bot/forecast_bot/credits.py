"""OpenRouter credit metering.

litellm has no prices for the newest models, so per-call cost estimates read $0. The key's own usage and remaining
limit, read from OpenRouter before and after a run, give the real spend.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

import requests

logger = logging.getLogger(__name__)

KEY_URL = "https://openrouter.ai/api/v1/key"


@dataclass(frozen=True)
class KeyStatus:
    usage_usd: float | None
    limit_usd: float | None
    remaining_usd: float | None


def _num(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) else None


def key_status(api_key: str | None = None, timeout: float = 20) -> KeyStatus | None:
    """Current usage and remaining limit of the OpenRouter key, or None if it cannot be read."""
    api_key = api_key or os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        return None
    try:
        resp = requests.get(KEY_URL, headers={"Authorization": f"Bearer {api_key}"}, timeout=timeout)
        resp.raise_for_status()
        data = resp.json().get("data") or {}
    except (requests.RequestException, ValueError) as e:
        logger.warning("could not read OpenRouter key status: %s", e)
        return None
    return KeyStatus(
        usage_usd=_num(data.get("usage")),
        limit_usd=_num(data.get("limit")),
        remaining_usd=_num(data.get("limit_remaining")),
    )


def spent(before: KeyStatus | None, after: KeyStatus | None) -> float | None:
    if before is None or after is None or before.usage_usd is None or after.usage_usd is None:
        return None
    return round(after.usage_usd - before.usage_usd, 4)


def enough_credit(status: KeyStatus | None, minimum_usd: float) -> bool:
    """False only when the key reports a remaining limit below the minimum. Unknown means go ahead."""
    if status is None or status.remaining_usd is None:
        return True
    return status.remaining_usd >= minimum_usd
