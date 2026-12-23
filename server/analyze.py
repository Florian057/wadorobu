"""Kleidungserkennung über die Claude-API. Aktiv nur mit eigenem Zugang."""

import base64
import json
import os
from pathlib import Path

PROMPTS = Path(__file__).parent.parent / "app" / "prompts.json"
MODEL = "claude-opus-5-6"


class AnalyzeError(Exception):
    pass


def enabled() -> bool:
    # WADOROBU_CLAUDE=1 nutzt eine vorhandene Anmeldung über `ant auth login`.
    return bool(
        os.environ.get("ANTHROPIC_API_KEY")
        or os.environ.get("ANTHROPIC_AUTH_TOKEN")
        or os.environ.get("WADOROBU_CLAUDE") == "1"
    )


def analyze(kind: str, photo: bytes, wardrobe: str = "") -> dict:
    import anthropic

    spec = json.loads(PROMPTS.read_text("utf-8"))[kind]
    try:
        response = anthropic.Anthropic(timeout=90.0, max_retries=1).beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={
                "effort": "low",
                "format": {"type": "json_schema", "schema": spec["schema"]},
            },
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {
                        "type": "base64", "media_type": "image/jpeg",
                        "data": base64.standard_b64encode(photo).decode("ascii"),
                    }},
                    {"type": "text", "text": spec["prompt"].replace("{{wardrobe}}", wardrobe)},
                ],
            }],
        )
    except anthropic.AuthenticationError as e:
        raise AnalyzeError("Der Claude-Zugang ist ungültig. Prüfe den API-Key in .env.") from e
    except anthropic.RateLimitError as e:
        raise AnalyzeError("Das Claude-Limit ist erreicht. Versuch es später noch mal.") from e
    except anthropic.APIStatusError as e:
        raise AnalyzeError(f"Claude hat die Anfrage abgelehnt (Fehler {e.status_code}).") from e
    except anthropic.APIConnectionError as e:
        raise AnalyzeError("Claude ist gerade nicht erreichbar.") from e
    except anthropic.AnthropicError as e:
        raise AnalyzeError("Der Claude-Zugang ist nicht eingerichtet.") from e

    if response.stop_reason != "end_turn":
        raise AnalyzeError("Claude konnte das Foto nicht auswerten.")
    text = "".join(b.text for b in response.content if b.type == "text")
    try:
        return json.loads(text)
    except ValueError as e:
        raise AnalyzeError("Claude konnte das Foto nicht auswerten.") from e
