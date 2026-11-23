"""Ask the AI for JSON and validate it."""

import json
import logging
import re

from pydantic import ValidationError

from app.ai.builder.schemas import BuildError
from app.ai.gateway import chat

logger = logging.getLogger(__name__)


def parse_json(raw: str) -> dict:
    """Models often wrap JSON in ```fences``` or add chatter; take the outermost {...}."""
    text = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object found")
    return json.loads(text[start:end + 1])


def ask(model_cls, messages, *, feature: str, org_id, user_id, max_tokens: int = 4000):
    """Call the AI and validate the answer; retry once if it was not valid JSON for this schema."""
    last: Exception | None = None
    for _ in range(2):
        raw = chat(messages, feature=feature, org_id=org_id, user_id=user_id, temperature=0.3, max_tokens=max_tokens)
        try:
            return model_cls.model_validate(parse_json(raw))
        except (ValueError, ValidationError) as exc:
            last = exc
            logger.warning(
                "AI returned invalid %s JSON (%s). reply length=%d, start=%r, end=%r",
                model_cls.__name__, exc, len(raw), raw[:200], raw[-200:],
            )
    raise BuildError("The AI returned an unusable answer, please try again") from last
