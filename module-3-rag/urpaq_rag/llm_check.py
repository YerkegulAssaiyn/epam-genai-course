"""Diagnose the LLM provider: which kinds of requests work and how long they take.

Run:  python -m urpaq_rag.llm_check
"""
from __future__ import annotations

import time

from openai import OpenAI

from .config import get_settings

LONG_CONTEXT = ("[Веб-разработка (RU) > Урок 15. Массив > КОНСПЕКТ]\n"
                "Массив — это список значений в квадратных скобках: let fruits = ['яблоко', 'груша'].\n") * 12


def main() -> None:
    s = get_settings()
    client = OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key, timeout=60, max_retries=0)
    tests = [
        ("short, no system", {}, [{"role": "user", "content": "Say hi in one word."}]),
        ("short + system", {}, [{"role": "system", "content": "You are a helpful assistant."},
                                {"role": "user", "content": "Say hi in one word."}]),
        ("short + reasoning low", {"reasoning_effort": "low"},
         [{"role": "user", "content": "Say hi in one word."}]),
        ("long context (RAG size)", {}, [{"role": "user", "content": LONG_CONTEXT + "\nЧто такое массив? Ответь одним предложением."}]),
    ]
    print(f"url={s.llm_base_url}  model={s.llm_model}  key set={bool(s.llm_api_key)}\n")
    for name, extra, messages in tests:
        t0 = time.time()
        try:
            r = client.chat.completions.create(model=s.llm_model, messages=messages, max_tokens=4000, **extra)
            text = r if isinstance(r, str) else (r.choices[0].message.content or "")
            print(f"OK    {name:26} {time.time() - t0:5.1f}s  {text.strip()[:60]!r}")
        except Exception as e:
            print(f"FAIL  {name:26} {time.time() - t0:5.1f}s  {type(e).__name__}: {str(e)[:120]}")


if __name__ == "__main__":
    main()
