"""LLM summary of the weekly portfolio changes, with structured output and
chain-of-verification.

Prompts live in the prompts/ library (see prompts/README.md); this module
loads them and owns the JSON schemas. The model receives pre-computed
aggregates from analytics.py and must answer with JSON matching the schema
(response_format=json_schema) — no free-form text is ever parsed.

Chain-of-verification: a second LLM pass compares the generated summary
against the source figures; if it finds mismatches, the summary is
regenerated once with the list of issues attached.
"""

import json
import time
from dataclasses import asdict, dataclass

from openai import OpenAI, RateLimitError

from config import PROJECT_ROOT, Settings

PROMPTS_DIR = PROJECT_ROOT / "prompts"
MAX_ATTEMPTS = 4
DEFAULT_RETRY_DELAY_S = 30
TRANSIENT_RETRY_DELAY_S = 5


class TransientLLMError(Exception):
    """Provider hiccup worth retrying: OpenRouter can return an error payload
    with HTTP 200 (no `choices` in the body) when an upstream provider fails."""


def _prompt(filename: str) -> str:
    return (PROMPTS_DIR / filename).read_text()


SYSTEM_PROMPT = _prompt("weekly_summary_system.md")
VERIFICATION_PROMPT = _prompt("verification_system.md")
EXAMPLE_INPUT = json.loads(_prompt("weekly_summary_example_input.json"))
EXAMPLE_OUTPUT = json.loads(_prompt("weekly_summary_example_output.json"))

RESPONSE_SCHEMA = {
    "name": "weekly_portfolio_summary",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "week_summary": {
                "type": "string",
                "description": "Итог недели, 2-3 предложения",
            },
            "key_movers": {
                "type": "array",
                "description": "Комментарии по бумагам с наибольшим движением",
                "items": {
                    "type": "object",
                    "properties": {
                        "ticker": {"type": "string"},
                        "comment": {"type": "string"},
                    },
                    "required": ["ticker", "comment"],
                    "additionalProperties": False,
                },
            },
            "risks": {
                "type": "array",
                "items": {"type": "string"},
                "description": "1-3 ключевых риска",
            },
            "recommendation": {"type": "string"},
        },
        "required": ["week_summary", "key_movers", "risks", "recommendation"],
        "additionalProperties": False,
    },
}

VERIFICATION_SCHEMA = {
    "name": "summary_verification",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "ok": {"type": "boolean"},
            "issues": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Найденные несоответствия, пусто если ok",
            },
        },
        "required": ["ok", "issues"],
        "additionalProperties": False,
    },
}


@dataclass
class AISummary:
    week_summary: str
    key_movers: list[dict]
    risks: list[str]
    recommendation: str

    @classmethod
    def from_json(cls, raw: str) -> "AISummary":
        data = json.loads(raw)
        missing = {"week_summary", "key_movers", "risks", "recommendation"} - set(data)
        if missing:
            raise ValueError(f"LLM response is missing fields: {sorted(missing)}")
        return cls(**{k: data[k] for k in
                      ("week_summary", "key_movers", "risks", "recommendation")})


def _retry_delay(error: Exception) -> int:
    """Free-tier models get rate-limited upstream; honor Retry-After if present."""
    if not isinstance(error, RateLimitError):
        return TRANSIENT_RETRY_DELAY_S
    try:
        raw = error.body["metadata"]["retry_after_seconds"]
        return max(int(raw), 1)
    except (TypeError, KeyError, ValueError):
        return DEFAULT_RETRY_DELAY_S


def _with_retries(request_fn, settings: Settings):
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return request_fn()
        except (RateLimitError, TransientLLMError) as e:
            if attempt == MAX_ATTEMPTS:
                raise RuntimeError(
                    f"Модель {settings.model} перегружена, попробуйте позже "
                    "или смените LLM_MODEL в .env"
                ) from e
            delay = _retry_delay(e)
            print(f"    модель занята, повтор через {delay} c "
                  f"(попытка {attempt}/{MAX_ATTEMPTS})...")
            time.sleep(delay)


def _complete(client: OpenAI, settings: Settings, schema: dict,
              messages: list[dict]) -> str:
    response = client.chat.completions.create(
        model=settings.model,
        temperature=0.3,
        response_format={"type": "json_schema", "json_schema": schema},
        messages=messages,
    )
    if not response.choices:
        error = (response.model_extra or {}).get("error")
        raise TransientLLMError(f"Провайдер вернул ошибку вместо ответа: {error}")
    return response.choices[0].message.content


def _request_summary(client: OpenAI, payload: dict, settings: Settings,
                     corrections: list[str] | None = None) -> AISummary:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(EXAMPLE_INPUT, ensure_ascii=False)},
        {"role": "assistant",
         "content": json.dumps(EXAMPLE_OUTPUT, ensure_ascii=False)},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    if corrections:
        messages.append({
            "role": "user",
            "content": "Контролёр качества нашёл в предыдущей версии резюме "
                       "несоответствия с данными:\n- " + "\n- ".join(corrections)
                       + "\nНапиши исправленное резюме, строго придерживаясь "
                         "переданных цифр.",
        })
    return AISummary.from_json(
        _complete(client, settings, RESPONSE_SCHEMA, messages))


def _request_verification(client: OpenAI, payload: dict, summary: AISummary,
                          settings: Settings) -> dict:
    content = json.dumps({"analytics": payload, "summary": asdict(summary)},
                         ensure_ascii=False)
    raw = _complete(client, settings, VERIFICATION_SCHEMA, [
        {"role": "system", "content": VERIFICATION_PROMPT},
        {"role": "user", "content": content},
    ])
    data = json.loads(raw)
    return {"ok": bool(data["ok"]), "issues": list(data["issues"])}


def generate_summary(analytics_payload: dict, settings: Settings) -> AISummary:
    """Single-pass summary (used by the CSV demo pipeline)."""
    client = OpenAI(api_key=settings.api_key, base_url=settings.base_url)
    return _with_retries(
        lambda: _request_summary(client, analytics_payload, settings), settings)


def generate_verified_summary(
    analytics_payload: dict, settings: Settings
) -> tuple[AISummary, dict]:
    """Summary + chain-of-verification.

    A second LLM pass checks every figure in the summary against the source
    analytics. If it reports issues, the summary is regenerated once with the
    issue list, then checked again. Returns (summary, verification) where
    verification = {ok, issues, regenerated}.
    """
    client = OpenAI(api_key=settings.api_key, base_url=settings.base_url)

    summary = _with_retries(
        lambda: _request_summary(client, analytics_payload, settings), settings)
    verification = _with_retries(
        lambda: _request_verification(client, analytics_payload, summary,
                                      settings), settings)

    regenerated = False
    if not verification["ok"] and verification["issues"]:
        regenerated = True
        summary = _with_retries(
            lambda: _request_summary(client, analytics_payload, settings,
                                     corrections=verification["issues"]),
            settings)
        verification = _with_retries(
            lambda: _request_verification(client, analytics_payload, summary,
                                          settings), settings)

    return summary, {**verification, "regenerated": regenerated}
