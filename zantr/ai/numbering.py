"""Sentence numbers as the answers write them."""

from __future__ import annotations

import re
from typing import Any


def numbers(value: Any) -> list[int]:
    """Sentence numbers in whatever form they come: 12, "12", "12, 14", "12-14", "S12", [12, "14"]."""
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, (int, float)):
        return [int(value)]
    if isinstance(value, str):
        out: list[int] = []
        for a, b in re.findall(r"(\d+)(?:\s*(?:-|–|to)\s*(\d+))?", value):
            first, last = int(a), int(b or a)
            out += range(first, last + 1) if first <= last <= first + 12 else [first]
        return out
    if isinstance(value, (list, tuple)):
        return [n for v in value for n in numbers(v)]
    return []
