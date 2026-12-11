"""Unified LLM & Embeddings client supporting Google AI Studio (Gemini) and OpenRouter."""

from __future__ import annotations

import os
import re
import time
from typing import Iterator


class LLMConfigError(RuntimeError):
    """Raised when required provider configuration or API key is missing."""


class LLMClient:
    def __init__(self) -> None:
        self.provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
        self.llm_model = os.getenv("LLM_MODEL", "").strip()
        self.embed_model = os.getenv("EMBED_MODEL", "").strip()

        if self.provider == "gemini":
            api_key = os.getenv("GEMINI_API_KEY", "").strip()
            if not api_key:
                raise LLMConfigError(
                    "GEMINI_API_KEY is not set. Copy rag-service/.env.example to "
                    "rag-service/.env and paste your Google AI Studio API key."
                )
            if not self.llm_model:
                self.llm_model = "gemini-3.5-flash-lite"
            if not self.embed_model:
                self.embed_model = "gemini-embedding-001"

            from google import genai  # lazy import

            self._genai = genai
            self._client = genai.Client(api_key=api_key)

        elif self.provider == "openrouter":
            api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
            if not api_key:
                raise LLMConfigError(
                    "OPENROUTER_API_KEY is not set. Configure it in rag-service/.env."
                )
            if not self.llm_model:
                self.llm_model = "openai/gpt-4.1-mini"
            if not self.embed_model:
                self.embed_model = "openai/text-embedding-3-small"

            from openai import OpenAI  # lazy import

            headers: dict[str, str] = {}
            site_url = os.getenv("OPENROUTER_SITE_URL", "").strip()
            app_name = os.getenv("OPENROUTER_APP_NAME", "").strip()
            if site_url:
                headers["HTTP-Referer"] = site_url
            if app_name:
                headers["X-Title"] = app_name

            self._client = OpenAI(
                base_url="https://openrouter.ai/api/v1",
                api_key=api_key,
                default_headers=headers or None,
            )
        else:
            raise LLMConfigError(
                f"Unsupported LLM_PROVIDER='{self.provider}'. Use 'gemini' or 'openrouter'."
            )

    @staticmethod
    def _parse_retry_delay(exc: Exception, attempt: int) -> float:
        msg = str(exc)
        m = re.search(r"retry in\s+([0-9]+(?:\.[0-9]+)?)s", msg, re.IGNORECASE)
        if not m:
            m = re.search(r"retryDelay['\"]?\s*[:=]\s*['\"]?([0-9]+)s", msg, re.IGNORECASE)
        if m:
            return min(90.0, max(5.0, float(m.group(1)) + 2.0))
        return min(65.0, 20.0 * attempt)

    def _embed_single_batch(self, batch: list[str]) -> list[list[float]]:
        if self.provider == "gemini":
            resp = self._client.models.embed_content(
                model=self.embed_model,
                contents=batch,
            )
            return [list(emb.values) for emb in resp.embeddings]

        resp = self._client.embeddings.create(
            model=self.embed_model,
            input=batch,
        )
        return [list(item.embedding) for item in resp.data]

    def embed_texts(
        self,
        texts: list[str],
        batch_size: int = 16,
        max_retries: int = 8,
    ) -> list[list[float]]:
        """Generate dense embedding vectors with automatic retry on 429 rate limits."""
        if not texts:
            return []

        vectors: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            for attempt in range(1, max_retries + 1):
                try:
                    vectors.extend(self._embed_single_batch(batch))
                    break
                except Exception as exc:
                    err_str = str(exc)
                    is_rate_limit = (
                        "429" in err_str
                        or "RESOURCE_EXHAUSTED" in err_str
                        or "rate limit" in err_str.lower()
                    )
                    if not is_rate_limit or attempt == max_retries:
                        raise
                    delay = self._parse_retry_delay(exc, attempt)
                    print(
                        f"  [429 rate limit] Waiting {delay:.0f}s before retry "
                        f"({attempt}/{max_retries})...",
                        flush=True,
                    )
                    time.sleep(delay)
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self.embed_texts([text], batch_size=1)[0]

    def stream_chat(
        self,
        system_instruction: str,
        user_prompt: str,
        history: list[dict[str, str]] | None = None,
        max_output_tokens: int = 1024,
        image: dict[str, str] | None = None,
    ) -> Iterator[str]:
        """Yield incremental text chunks from the configured LLM provider (text or multimodal)."""
        history = history or []

        if self.provider == "gemini":
            yield from self._stream_gemini(
                system_instruction=system_instruction,
                user_prompt=user_prompt,
                history=history,
                max_output_tokens=max_output_tokens,
                image=image,
            )
            return

        # OpenRouter (OpenAI Chat Completions streaming, with optional Vision image)
        messages: list[dict] = [
            {"role": "system", "content": system_instruction}
        ]
        for turn in history:
            role = "assistant" if turn.get("role") == "assistant" else "user"
            content = (turn.get("content") or "").strip()
            if content:
                messages.append({"role": role, "content": content})

        if image and image.get("data") and image.get("mime_type"):
            data_url = f"data:{image['mime_type']};base64,{image['data']}"
            messages.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_prompt},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            )
        else:
            messages.append({"role": "user", "content": user_prompt})

        stream = self._client.chat.completions.create(
            model=self.llm_model,
            messages=messages,
            max_tokens=max_output_tokens,
            stream=True,
        )
        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            text = getattr(delta, "content", None)
            if text:
                yield text

    def _stream_gemini(
        self,
        system_instruction: str,
        user_prompt: str,
        history: list[dict[str, str]],
        max_output_tokens: int,
        image: dict[str, str] | None = None,
    ) -> Iterator[str]:
        """Stream from Gemini using Interactions API when available, with SDK fallback."""
        # Format multi-turn transcript cleanly into the input so RAG context stays
        # freshly grounded on every turn (stateless: store=False).
        full_input = user_prompt
        if history:
            lines = ["Previous conversation turns:"]
            for turn in history:
                label = "Assistant" if turn.get("role") == "assistant" else "User"
                text = (turn.get("content") or "").strip()
                if text:
                    lines.append(f"{label}: {text}")
            lines.append("")
            lines.append(user_prompt)
            full_input = "\n".join(lines)

        has_image = bool(image and image.get("data") and image.get("mime_type"))

        # Prefer Interactions API (google-genai >= 3.x)
        interactions_api = getattr(self._client, "interactions", None)
        if interactions_api is not None and hasattr(interactions_api, "create"):
            interaction_input: str | list[dict[str, str]]
            if has_image and image is not None:
                interaction_input = [
                    {"type": "text", "text": full_input},
                    {
                        "type": "image",
                        "data": image["data"],
                        "mime_type": image["mime_type"],
                    },
                ]
            else:
                interaction_input = full_input

            stream = interactions_api.create(
                model=self.llm_model,
                input=interaction_input,
                system_instruction=system_instruction,
                generation_config={"max_output_tokens": max_output_tokens},
                store=False,
                stream=True,
            )
            for event in stream:
                event_type = getattr(event, "event_type", None) or getattr(
                    event, "type", None
                )
                delta = getattr(event, "delta", None)
                if delta is not None:
                    delta_type = getattr(delta, "type", None)
                    delta_text = getattr(delta, "text", None)
                    if delta_text and (delta_type in (None, "text")):
                        yield delta_text
                        continue
                # Fallback if event exposes text directly
                if event_type == "content.delta" and delta is not None:
                    txt = getattr(delta, "text", None)
                    if txt:
                        yield txt
            return

        # Fallback for older google-genai 1.x/2.x if Interactions API is absent
        import base64
        from google.genai import types

        contents: list | str = full_input
        if has_image and image is not None:
            contents = [
                full_input,
                types.Part.from_bytes(
                    data=base64.b64decode(image["data"]),
                    mime_type=image["mime_type"],
                ),
            ]

        stream = self._client.models.generate_content_stream(
            model=self.llm_model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                max_output_tokens=max_output_tokens,
            ),
        )
        for chunk in stream:
            if chunk.text:
                yield chunk.text
