"""
AI analysis using PydanticAI, with all model calls routed through LiteLLM.

LiteLLM gives one unified interface for every provider (Gemini, OpenAI,
OpenRouter, ...). Models are addressed by a litellm name carrying the provider
prefix (e.g. "gemini/gemini-2.5-flash", "openrouter/nvidia/...") and LiteLLM
resolves the matching API key from the environment. `litellm.drop_params`
silently drops any parameter a given model doesn't support, so we can pass
Gemini-only knobs (top_k, thinking budget) without breaking other providers.
"""
import asyncio
import os
from dataclasses import dataclass
from types import SimpleNamespace

import asyncpraw
import httpx
import litellm
import logfire
from openai import NOT_GIVEN
from openai.types.chat import ChatCompletion
from pydantic_ai import Agent
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.providers.litellm import LiteLLMProvider

from config import ANALYSIS_MAX_RETRIES, OPENROUTER_API_KEY, OPENROUTER_FALLBACK_MODEL


# Configure Logfire
logfire.configure(token=os.getenv("LOGFIRE_TOKEN"))
logfire.instrument_pydantic_ai()

# Drop unsupported params per-model instead of erroring (e.g. top_k on OpenAI).
litellm.drop_params = True


@dataclass
class AppDeps:
    """Dependencies container for AI agent."""
    reddit_client: asyncpraw.Reddit
    http_client: httpx.AsyncClient


def is_transient_error(exc: Exception) -> bool:
    """
    True for transient model errors worth retrying / falling back on:
    server overload (503 / UNAVAILABLE / "overloaded"), rate limits (429), and
    malformed/empty provider responses.

    Covers pydantic-ai's ModelHTTPError, provider-native errors, and the case
    where OpenRouter returns an error envelope at HTTP 200 — pydantic-ai then
    raises UnexpectedModelBehavior ("Invalid response from OpenAI chat
    completions endpoint" with a ChatCompletion validation error), which is
    retryable, not fatal.
    """
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status in (429, 500, 502, 503, 504):
        return True
    text = str(exc).lower()
    return any(s in text for s in (
        "503", "unavailable", "overloaded", "high demand", "429", "rate limit",
        "invalid response from openai", "validation errors for chatcompletion",
        "timeout", "timed out", "connection",
    ))


class _LiteLLMChatCompletions:
    """chat.completions endpoint that runs litellm.acompletion in-process."""

    async def create(self, *, model: str, messages, **kwargs):
        # Drop the OpenAI-SDK NOT_GIVEN sentinels pydantic-ai passes for unset params.
        params = {k: v for k, v in kwargs.items() if v is not NOT_GIVEN and v is not None}
        params.pop("extra_headers", None)
        # Gemini-only knobs (top_k, thinking) arrive in extra_body; litellm takes
        # them as top-level kwargs.
        params.update(params.pop("extra_body", None) or {})
        if params.pop("stream", False):
            raise NotImplementedError("in-process LiteLLM client does not support streaming")
        params.pop("stream_options", None)

        response = await litellm.acompletion(model=model, messages=messages, **params)
        # pydantic-ai requires an actual openai ChatCompletion instance; litellm's
        # ModelResponse mirrors it, so revalidate the dump.
        return ChatCompletion.model_validate(response.model_dump())


class _LiteLLMInProcessClient:
    """
    Minimal AsyncOpenAI-compatible client that routes chat completions through
    litellm.acompletion in-process.

    pydantic-ai's LiteLLMProvider is built for a LiteLLM *proxy server*: without
    an api_base it creates a plain AsyncOpenAI client that calls api.openai.com
    with a placeholder key (401 for every model). This shim is what actually
    makes "gemini/...", "openrouter/..." names resolve their keys from the
    environment via LiteLLM — no proxy needed.
    """
    base_url = "litellm:in-process"

    def __init__(self):
        self.chat = SimpleNamespace(completions=_LiteLLMChatCompletions())


# Shared LiteLLM provider (one instance routes every provider; keys come from env).
_PROVIDER: LiteLLMProvider | None = None


def _provider() -> LiteLLMProvider:
    global _PROVIDER
    if _PROVIDER is None:
        _PROVIDER = LiteLLMProvider(openai_client=_LiteLLMInProcessClient())
    return _PROVIDER


def _litellm_name(model: str) -> str:
    """Map an app model id to a LiteLLM model name (provider-prefixed)."""
    if model.startswith("litellm:"):
        return model.split(":", 1)[1]
    if model.startswith("openrouter:"):
        return "openrouter/" + model.split(":", 1)[1]
    if model.startswith("openai:"):
        return "openai/" + model.split(":", 1)[1]
    if model.startswith("gemini"):
        return "gemini/" + model
    return model


def _settings(model: str, *, max_output_tokens, temperature, top_p, top_k, thinking_budget) -> OpenAIChatModelSettings:
    """Build per-model settings; Gemini-only knobs go in extra_body (dropped elsewhere)."""
    s: dict = dict(temperature=temperature, top_p=top_p, max_tokens=max_output_tokens)
    extra: dict = {}
    if model.startswith("gemini"):
        if top_k:
            extra["top_k"] = top_k
        if thinking_budget:
            extra["thinking"] = {"type": "enabled", "budget_tokens": int(thinking_budget)}
    if extra:
        s["extra_body"] = extra
    return OpenAIChatModelSettings(**s)


def _litellm_model(model: str, **gen) -> OpenAIChatModel:
    return OpenAIChatModel(_litellm_name(model), provider=_provider(), settings=_settings(model, **gen))


def build_run_model(
    model: str,
    *,
    max_output_tokens: int = 8192,
    temperature: float = 1.0,
    top_p: float = 0.95,
    top_k: int = 64,
    thinking_budget: int = 8192,
):
    """
    Build the model to run, via LiteLLM. Wraps the primary with a free OpenRouter
    fallback (when OPENROUTER_API_KEY is set and the primary isn't already
    OpenRouter/raw-litellm), so a sustained primary outage routes automatically.
    """
    gen = dict(
        max_output_tokens=max_output_tokens, temperature=temperature,
        top_p=top_p, top_k=top_k, thinking_budget=thinking_budget,
    )
    primary = _litellm_model(model, **gen)

    if not model.startswith(("openrouter:", "litellm:")) and OPENROUTER_API_KEY:
        fallback = OpenAIChatModel(
            "openrouter/" + OPENROUTER_FALLBACK_MODEL,
            provider=_provider(),
            settings=OpenAIChatModelSettings(temperature=temperature, top_p=top_p),
        )
        print(f"🛟 OpenRouter fallback enabled: {OPENROUTER_FALLBACK_MODEL}")
        return FallbackModel(primary, fallback, fallback_on=is_transient_error)

    return primary


async def run_agent_with_retry(agent: Agent, prompt: str, deps=None):
    """Run an agent with exponential-backoff retry on transient model errors."""
    last_exc = None
    for attempt in range(1, ANALYSIS_MAX_RETRIES + 1):
        try:
            if deps is not None:
                return await agent.run(prompt, deps=deps)
            return await agent.run(prompt)
        except Exception as e:
            last_exc = e
            if attempt < ANALYSIS_MAX_RETRIES and is_transient_error(e):
                wait = 2 ** (attempt - 1)  # 1, 2, 4, 8 ...
                print(f"⚠️ Transient model error (attempt {attempt}/{ANALYSIS_MAX_RETRIES}): {e}")
                print(f"   Retrying in {wait}s...")
                await asyncio.sleep(wait)
                continue
            raise
    raise last_exc


async def analyze_sources(
    combined_data: str,
    user_prompt: str,
    system_prompt: str,
    model: str,
    reddit_client: asyncpraw.Reddit,
    http_client: httpx.AsyncClient,
    max_output_tokens: int = 8192,
    temperature: float = 1.0,
    top_p: float = 0.95,
    top_k: int = 64,
    thinking_budget: int = 8192
) -> str:
    """
    Analyze combined multi-source data (Reddit, Twitter/X, email) using AI.

    Args:
        combined_data: Formatted data from all enabled sources
        user_prompt: User's analysis criteria
        system_prompt: System instructions for AI
        model: AI model to use (e.g. "gemini-2.5-flash", "openrouter:...", "litellm:...")
        reddit_client: Reddit client (for dependencies)
        http_client: HTTP client (for dependencies)
        max_output_tokens: Maximum tokens in response
        temperature: Sampling temperature (0.0-2.0)
        top_p: Nucleus sampling threshold
        top_k: Top-k sampling value (Gemini)
        thinking_budget: Thinking tokens for Gemini reasoning (max 32768)

    Returns:
        str: AI analysis result
    """
    print("🧠 Running AI analysis...")
    print(f"⚙️ Model: {model} (via LiteLLM)")
    print(f"⚙️ Config: max_tokens={max_output_tokens}, temp={temperature}, top_p={top_p}, top_k={top_k}, thinking={thinking_budget}\n")

    deps = AppDeps(reddit_client=reddit_client, http_client=http_client)

    run_model = build_run_model(
        model,
        max_output_tokens=max_output_tokens,
        temperature=temperature,
        top_p=top_p,
        top_k=top_k,
        thinking_budget=thinking_budget,
    )

    agent = Agent(run_model, system_prompt=system_prompt, deps_type=AppDeps)

    full_prompt = f"{user_prompt}\n\nAnalyze this data:\n{combined_data}"
    result = await run_agent_with_retry(agent, full_prompt, deps=deps)
    print("✅ AI analysis complete\n")
    return result.output
