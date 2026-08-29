"""
One wrapper class per provider, each exposing the same .complete() method,
so the orchestrator never needs to know which provider it's talking to.

Model names are read from environment variables with defaults set below.
Provider model names change often - if a call fails with a model-not-found
error, that's almost always the fix: check the provider's current model
list (linked in .env.example) and update the corresponding env var.
"""

import asyncio
import os


class Provider:
    """
    Shared async wrapper. Each provider's .complete() is a normal blocking
    SDK call; running it in a thread via asyncio.to_thread gives real
    concurrency for these I/O-bound calls without needing to verify each
    SDK's separate native-async surface. This is the pattern
    karpathy/llm-council uses (query_models_parallel via asyncio.gather) to
    fire all council members at once instead of one after another. Swap to
    each SDK's native async client later if you want streaming too.
    """

    async def acomplete(self, *args, **kwargs) -> str:
        return await asyncio.to_thread(self.complete, *args, **kwargs)


class ClaudeProvider(Provider):
    name = "Claude"

    def __init__(self, model: str | None = None):
        import anthropic
        self.client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
        self.model = model or os.environ.get("ANTHROPIC_MODEL", "claude-opus-5")

    def complete(self, system: str, user: str, use_web_search: bool = False,
                 max_tokens: int = 6000) -> str:
        kwargs = dict(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        if use_web_search:
            kwargs["tools"] = [{"type": "web_search_20250305", "max_uses": 8}]
        resp = self.client.messages.create(**kwargs)
        return "".join(
            block.text for block in resp.content if getattr(block, "type", None) == "text"
        )


class OpenAIProvider(Provider):
    name = "GPT"

    def __init__(self, model: str | None = None):
        from openai import OpenAI
        self.client = OpenAI()  # reads OPENAI_API_KEY
        self.model = model or os.environ.get("OPENAI_MODEL", "gpt-5.1")

    def complete(self, system: str, user: str, use_web_search: bool = False,
                 max_tokens: int = 6000) -> str:
        kwargs = dict(
            model=self.model,
            input=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            max_output_tokens=max_tokens,
        )
        if use_web_search:
            kwargs["tools"] = [{"type": "web_search"}]
        resp = self.client.responses.create(**kwargs)
        return resp.output_text


class GeminiProvider(Provider):
    name = "Gemini"

    def __init__(self, model: str | None = None):
        from google import genai
        self.client = genai.Client()  # reads GEMINI_API_KEY
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-3-pro")

    def complete(self, system: str, user: str, use_web_search: bool = False,
                 max_tokens: int = 6000) -> str:
        from google.genai import types
        config_kwargs = {
            "system_instruction": system,
            "max_output_tokens": max_tokens,
        }
        if use_web_search:
            config_kwargs["tools"] = [types.Tool(google_search=types.GoogleSearch())]
        resp = self.client.models.generate_content(
            model=self.model,
            contents=user,
            config=types.GenerateContentConfig(**config_kwargs),
        )
        return resp.text
