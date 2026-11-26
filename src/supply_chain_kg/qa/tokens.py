"""Token estimation for context budgeting.

Primary estimator: ``chars_div_4`` — approximate tokens ≈ ceil(len(text)/4).
This is explicitly approximate and is not a provider tokenizer. Limitations:
it under/over-estimates for non-English text, code, and special tokens; it does
not account for chat-message framing or schema overhead outside the assembled
context body.
"""

from __future__ import annotations

import json
import math
from typing import Any


def estimate_tokens(text: str, *, method: str = "chars_div_4") -> int:
    if method != "chars_div_4":
        raise ValueError(f"unsupported token estimator: {method}")
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


def estimate_json_tokens(obj: Any, *, method: str = "chars_div_4") -> int:
    return estimate_tokens(
        json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str),
        method=method,
    )
