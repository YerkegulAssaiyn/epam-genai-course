"""LLM client for any OpenAI-compatible chat/completions API.

Works with Google Gemini (OpenAI-compatible endpoint), the CodeMie proxy, Groq, OpenRouter or a local Ollama server — only
LLM_BASE_URL, LLM_API_KEY and LLM_MODEL change.
"""
from __future__ import annotations

from collections.abc import Iterator

from .config import Settings

Message = dict[str, str]


class OpenAICompatibleLLM:
    def __init__(self, base_url: str | None, api_key: str | None, model: str,
                 temperature: float = 0.2, max_tokens: int = 4000, timeout: float = 120.0,
                 reasoning_effort: str | None = None, fallback_models: list[str] | None = None):
        from openai import OpenAI

        self.client = OpenAI(base_url=base_url, api_key=api_key or "not-needed",
                             timeout=timeout, max_retries=2)  # the SDK retries 429/5xx with backoff
        self.model = model
        self.fallback_models = [m for m in (fallback_models or []) if m != model]
        self.temperature = temperature
        self.max_tokens = max_tokens
        # Thinking models (Gemini 3) spend time "thinking" before answering; "low" keeps answers fast.
        self.extra = {"reasoning_effort": reasoning_effort} if reasoning_effort else {}

    def chat(self, messages: list[Message]) -> str:
        """Simple request -> response. If the provider is overloaded (5xx, timeout, rate limit),
        the same request is sent to the fallback models one by one."""
        import openai

        retryable = (openai.InternalServerError, openai.APITimeoutError, openai.RateLimitError,
                     openai.APIConnectionError)
        last_error: Exception | None = None
        for model in [self.model] + self.fallback_models:
            try:
                return self._chat_once(messages, model)
            except retryable as e:
                last_error = e
                print(f"[llm] {model} failed with {type(e).__name__}, trying the next model...")
        raise last_error

    def _chat_once(self, messages: list[Message], model: str) -> str:
        resp = self.client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            **self.extra,
        )
        if isinstance(resp, str):
            # The server answered with something that is not JSON (wrong URL, proxy page, HTML error).
            raise RuntimeError(f"LLM API returned a non-JSON response. Check LLM_BASE_URL / LLM_API_KEY. "
                               f"First 300 characters: {resp[:300]!r}")
        return (resp.choices[0].message.content or "").strip()

    def stream(self, messages: list[Message]) -> Iterator[str]:
        """Streaming response: yields text pieces as they arrive."""
        stream = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            stream=True,
            **self.extra,
        )
        for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    def ask(self, prompt: str, system: str | None = None) -> str:
        messages: list[Message] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        return self.chat(messages)


class FakeLLM:
    """Offline stand-in for automated tests only: echoes what it received."""

    model = "fake"

    def chat(self, messages: list[Message]) -> str:
        user = messages[-1]["content"]
        if "RU: <" in messages[0]["content"]:  # Module 4 cross-lingual rewrite
            q = user.split("Question:")[-1].strip()
            return f"Q: {q}\nRU: {q} (ru)"
        if "Rewrite" in messages[0]["content"]:
            return user.split("Question:")[-1].strip()
        return "[fake LLM answer] context received, " + str(user.count("[source ")) + " sources"

    def stream(self, messages: list[Message]) -> Iterator[str]:
        yield self.chat(messages)

    def ask(self, prompt: str, system: str | None = None) -> str:
        return self.chat([{"role": "system", "content": system or ""},
                          {"role": "user", "content": prompt}])


def create_llm_client(settings: Settings):
    if settings.llm_provider.lower() == "fake":
        return FakeLLM()
    is_gemini = "generativelanguage.googleapis.com" in (settings.llm_base_url or "")
    reasoning = settings.llm_reasoning_effort
    if reasoning is None and is_gemini:
        reasoning = "low"  # sensible default for Gemini
    fallbacks = settings.llm_fallback_models
    if not fallbacks and is_gemini:
        fallbacks = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash"]
    if reasoning and reasoning.lower() in ("off", "none", "default"):
        reasoning = None  # LLM_REASONING_EFFORT=off -> do not send the parameter at all
    return OpenAICompatibleLLM(
        settings.llm_base_url, settings.llm_api_key, settings.llm_model,
        temperature=settings.llm_temperature, timeout=settings.llm_timeout,
        reasoning_effort=reasoning, fallback_models=fallbacks,
    )


if __name__ == "__main__":
    # Quick check that the provider works: python -m urpaq_rag.llm_client
    from .config import get_settings

    llm = create_llm_client(get_settings())
    print(llm.ask("Say hello in Kazakh, Russian and English in one line."))
