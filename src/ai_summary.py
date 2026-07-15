"""LLM summary of the weekly portfolio changes, with structured output.

The model receives pre-computed aggregates from analytics.py and must answer
with JSON matching RESPONSE_SCHEMA (enforced via response_format=json_schema).
No free-form text is ever parsed.
"""

import json
import time
from dataclasses import dataclass

from openai import OpenAI, RateLimitError

from config import Settings

MAX_ATTEMPTS = 4
DEFAULT_RETRY_DELAY_S = 30


class TransientLLMError(Exception):
    """Provider hiccup worth retrying: OpenRouter can return an error payload
    with HTTP 200 (no `choices` in the body) when an upstream provider fails."""

SYSTEM_PROMPT = """\
Ты — ассистент аналитика по облигациям. Твоя задача — кратко и по делу
резюмировать изменения в портфеле за неделю для еженедельного отчёта.

Правила:
- Используй только цифры из переданных данных, ничего не выдумывай.
- Пиши по-русски, деловым, но живым языком, без канцелярита.
- Проценты и цифры указывай точно как в данных.
- Рекомендация должна быть осторожной: это аналитическая заметка,
  а не инвестиционный совет.
"""

# few-shot: one example keeps style and length consistent between runs
EXAMPLE_INPUT = {
    "portfolio_avg_ytm_pct": 12.1,
    "portfolio_avg_ytm_prev_week_pct": 11.8,
    "portfolio_avg_ytm_change_pp": 0.3,
    "portfolio_avg_duration_years": 2.4,
    "bonds_total": 10,
    "bonds_with_significant_move": 2,
    "significant_move_threshold_pct": 1.5,
    "top_gainers": [
        {"ticker": "AAA-01", "issuer": "Alpha", "price_change_pct": 2.1,
         "ytm_change_pp": -0.8, "rating": "A"}
    ],
    "top_losers": [
        {"ticker": "CCC-03", "issuer": "Gamma", "price_change_pct": -2.4,
         "ytm_change_pp": 1.1, "rating": "BB"}
    ],
}

EXAMPLE_OUTPUT = {
    "week_summary": (
        "Неделя прошла спокойно: средняя доходность портфеля выросла на 0.3 п.п. "
        "до 12.1%, существенные движения цен затронули лишь 2 бумаги из 10. "
        "Средняя дюрация портфеля остаётся умеренной — 2.4 года."
    ),
    "key_movers": [
        {"ticker": "AAA-01",
         "comment": "Alpha прибавила 2.1% в цене, доходность снизилась на 0.8 п.п. — "
                    "вероятна переоценка кредитного качества рынком."},
        {"ticker": "CCC-03",
         "comment": "Gamma потеряла 2.4%, доходность выросла на 1.1 п.п. — "
                    "стоит следить за новостями эмитента (рейтинг BB)."},
    ],
    "risks": [
        "Рост средней доходности портфеля может указывать на общее давление на цены.",
        "Снижение цены Gamma при рейтинге BB — кандидат на пересмотр позиции.",
    ],
    "recommendation": (
        "Портфель не требует срочных действий; по бумаге CCC-03 имеет смысл "
        "подготовить короткую справку по эмитенту к следующей неделе."
    ),
}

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


def _retry_delay(error: RateLimitError) -> int:
    """Free-tier models get rate-limited upstream; honor Retry-After if present."""
    try:
        raw = error.body["metadata"]["retry_after_seconds"]
        return max(int(raw), 1)
    except (TypeError, KeyError, ValueError):
        return DEFAULT_RETRY_DELAY_S


def generate_summary(analytics_payload: dict, settings: Settings) -> AISummary:
    """Ask the LLM to summarize pre-computed analytics; returns validated JSON."""
    client = OpenAI(api_key=settings.api_key, base_url=settings.base_url)

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return _request_summary(client, analytics_payload, settings)
        except (RateLimitError, TransientLLMError) as e:
            if attempt == MAX_ATTEMPTS:
                raise RuntimeError(
                    f"Модель {settings.model} перегружена, попробуйте позже "
                    "или смените LLM_MODEL в .env"
                ) from e
            delay = _retry_delay(e) if isinstance(e, RateLimitError) else 5
            print(f"    модель занята, повтор через {delay} c "
                  f"(попытка {attempt}/{MAX_ATTEMPTS})...")
            time.sleep(delay)


def _request_summary(client: OpenAI, analytics_payload: dict,
                     settings: Settings) -> AISummary:
    response = client.chat.completions.create(
        model=settings.model,
        temperature=0.3,
        response_format={"type": "json_schema", "json_schema": RESPONSE_SCHEMA},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(EXAMPLE_INPUT, ensure_ascii=False)},
            {"role": "assistant",
             "content": json.dumps(EXAMPLE_OUTPUT, ensure_ascii=False)},
            {"role": "user",
             "content": json.dumps(analytics_payload, ensure_ascii=False)},
        ],
    )

    if not response.choices:
        error = (response.model_extra or {}).get("error")
        raise TransientLLMError(f"Провайдер вернул ошибку вместо ответа: {error}")
    return AISummary.from_json(response.choices[0].message.content)
