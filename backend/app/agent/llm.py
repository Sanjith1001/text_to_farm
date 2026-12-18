"""One entry point for the LLM providers: Groq (development, two API keys) and Gemini (testing).

Nodes call `llm.call_llm(...)` through the module (not `from ... import call_llm`) so tests
can replace it with a fake.
"""
import asyncio
import json
import re
from typing import Literal

from app.config import settings

Provider = Literal["groq", "groq2", "gemini"]
Role = Literal["router", "responder"]

# "groq2" = same Groq models on a second API key (its own free-tier quota).
PROVIDER_LABELS = {"groq": "Groq", "groq2": "Groq 2", "gemini": "Gemini"}
GROQ_PROVIDERS = ("groq", "groq2")

_groq_clients: dict = {}
_gemini_client = None


def api_key_for(provider: str) -> str:
    return {"groq": settings.groq_api_key, "groq2": settings.groq2_api_key,
            "gemini": settings.gemini_api_key}.get(provider, "")


class LLMError(Exception):
    def __init__(self, provider: str, message: str):
        self.provider = provider
        super().__init__(message)


def model_for(provider: str, role: Role) -> str:
    if provider == "gemini":
        return settings.gemini_model_router if role == "router" else settings.gemini_model_responder
    return settings.groq_model_router if role == "router" else settings.groq_model_responder


def normalize_provider(provider: str | None) -> str:
    p = (provider or settings.default_llm_provider or "groq").lower()
    return p if p in PROVIDER_LABELS else "groq"


def _groq(provider: str = "groq"):
    if provider not in _groq_clients:
        key = api_key_for(provider)
        if not key:
            raise LLMError(provider, f"{provider.upper()}_API_KEY is not set in backend/.env")
        from groq import AsyncGroq
        _groq_clients[provider] = AsyncGroq(api_key=key, timeout=settings.llm_timeout_seconds)
    return _groq_clients[provider]


def _gemini():
    global _gemini_client
    if _gemini_client is None:
        if not settings.gemini_api_key:
            raise LLMError("gemini", "GEMINI_API_KEY is not set in backend/.env")
        from google import genai
        from google.genai import types
        # v1beta lists the "-latest" aliases and newest models.
        _gemini_client = genai.Client(
            api_key=settings.gemini_api_key, http_options=types.HttpOptions(api_version="v1beta")
        )
    return _gemini_client


async def _call_groq(system_prompt: str, user_prompt: str, model: str, json_mode: bool,
                     provider: str = "groq") -> str:
    kwargs: dict = {}
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    if model.startswith("openai/gpt-oss"):
        kwargs["reasoning_effort"] = "low"
    completion = await _groq(provider).chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
        temperature=0.1,
        **kwargs,
    )
    return completion.choices[0].message.content or ""


async def _call_gemini(system_prompt: str, user_prompt: str, model: str, json_mode: bool) -> str:
    from google.genai import types
    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=0.1,
        response_mime_type="application/json" if json_mode else "text/plain",
    )
    response = await asyncio.wait_for(
        _gemini().aio.models.generate_content(model=model, contents=user_prompt, config=config),
        timeout=settings.llm_timeout_seconds,
    )
    return response.text or ""


async def call_llm(
    system_prompt: str,
    user_prompt: str,
    provider: str,
    role: Role = "router",
    json_mode: bool = False,
) -> tuple[str, str]:
    """Returns (text, model_name). Raises LLMError with a readable message on any failure."""
    provider = normalize_provider(provider)
    model = model_for(provider, role)
    try:
        if provider == "gemini":
            text = await _call_gemini(system_prompt, user_prompt, model, json_mode)
        else:
            text = await _call_groq(system_prompt, user_prompt, model, json_mode, provider)
    except LLMError:
        raise
    except asyncio.TimeoutError:
        raise LLMError(provider, f"{PROVIDER_LABELS[provider]} did not answer in time.")
    except Exception as e:  # SDK errors: auth, rate limit, network, bad model name...
        raise LLMError(provider, _friendly_error(provider, model, e)) from e
    return text, model


def _friendly_error(provider: str, model: str, e: Exception) -> str:
    label = PROVIDER_LABELS[provider]
    raw = str(e)
    code = getattr(e, "status_code", None) or getattr(e, "code", None)
    if code == 429 or "429" in raw or "RESOURCE_EXHAUSTED" in raw or "rate limit" in raw.lower():
        if "per day" in raw.lower() or "PerDay" in raw:
            retry = re.search(r"retry in ([0-9hms.]+)", raw)
            when = f" (resets in about {retry.group(1).split('.')[0]})" if retry else ""
            return f"{label} daily free-tier quota for {model} is used up{when}"
        return f"{label} free-tier rate limit reached for {model} - wait about 30 seconds and try again"
    if code == 503 or "503" in raw or "UNAVAILABLE" in raw:
        return f"{label} model {model} is overloaded right now - try again shortly"
    if code in (401, 403) or "401" in raw or "403" in raw or "API key" in raw:
        return f"{label} rejected the API key - check backend/.env"
    if code == 404 or "404" in raw or "NOT_FOUND" in raw:
        return f"{label} model '{model}' was not found - check the model name in backend/.env"
    return f"{label} error: {raw[:300]}"


def parse_json(text: str) -> dict:
    """Parse the model's JSON output (tolerates ```json fences)."""
    cleaned = text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            return {}
        try:
            data = json.loads(cleaned[start:end + 1])
        except json.JSONDecodeError:
            return {}
    return data if isinstance(data, dict) else {}
