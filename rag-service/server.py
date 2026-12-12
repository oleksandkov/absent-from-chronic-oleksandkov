"""FastAPI server for the Absent from Chronic RAG Assistant.

Run locally:
  cd rag-service
  uv run uvicorn server:app --host 127.0.0.1 --port 8001 --reload
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Iterator

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from llm_client import LLMClient, LLMConfigError
from prompts import build_system_instruction, build_user_prompt
from rate_limit import GuardRails, RateLimitExceeded
from retriever import HybridRetriever

SERVICE_DIR = Path(__file__).resolve().parent
load_dotenv(SERVICE_DIR / ".env")

INDEX_PATH = (SERVICE_DIR / os.getenv("RAG_INDEX_PATH", "./data/rag-index.sqlite")).resolve()
KNOWLEDGE_DIR = (SERVICE_DIR / os.getenv("KNOWLEDGE_DIR", "./knowledge")).resolve()
ALLOWED_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:7110,http://127.0.0.1:7110,https://absent-from-chronic.fidesaa.ca",
    ).split(",")
    if o.strip()
]
TRUST_PROXY_HEADERS = os.getenv("TRUST_PROXY_HEADERS", "false").lower() == "true"
MAX_MESSAGE_CHARS = int(os.getenv("MAX_MESSAGE_CHARS", "800"))
MAX_HISTORY_TURNS = int(os.getenv("MAX_HISTORY_TURNS", "6"))
MAX_OUTPUT_TOKENS = int(os.getenv("MAX_OUTPUT_TOKENS", "1024"))

app = FastAPI(title="Absent from Chronic RAG API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

retriever = HybridRetriever(INDEX_PATH)
guard = GuardRails(
    per_min=int(os.getenv("RATE_LIMIT_PER_MIN", "5")),
    per_hour=int(os.getenv("RATE_LIMIT_PER_HOUR", "20")),
    per_day=int(os.getenv("RATE_LIMIT_PER_DAY", "50")),
    global_daily_cap=int(os.getenv("GLOBAL_DAILY_CAP", "300")),
    cache_ttl_seconds=int(os.getenv("CACHE_TTL_SECONDS", "3600")),
)

_llm_client: LLMClient | None = None


def get_llm() -> LLMClient:
    global _llm_client
    if _llm_client is None:
        _llm_client = LLMClient()
    return _llm_client


def get_client_ip(request: Request) -> str:
    if TRUST_PROXY_HEADERS:
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def sse_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class HistoryTurn(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., max_length=2500)


class SelectedImage(BaseModel):
    mime_type: str = Field(..., pattern=r"^image/(jpeg|png|webp)$")
    data_base64: str = Field(..., min_length=20, max_length=750_000)
    caption: str | None = Field(default=None, max_length=400)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    current_url: str | None = Field(default=None, max_length=300)
    current_title: str | None = Field(default=None, max_length=200)
    selected_text: str | None = Field(default=None, max_length=2500)
    selected_section: str | None = Field(default=None, max_length=200)
    selected_table: str | None = Field(default=None, max_length=6000)
    selected_image: SelectedImage | None = None
    history: list[HistoryTurn] = Field(default_factory=list)


@app.get("/api/rag/health")
def health() -> dict:
    retriever.reload_if_changed()
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    api_key_present = bool(
        os.getenv("GEMINI_API_KEY", "").strip()
        if provider == "gemini"
        else os.getenv("OPENROUTER_API_KEY", "").strip()
    )
    return {
        "status": "ok" if retriever.is_ready and api_key_present else "needs_setup",
        "provider": provider,
        "llm_model": os.getenv("LLM_MODEL", "gemini-3.5-flash-lite"),
        "embed_model": os.getenv("EMBED_MODEL", "gemini-embedding-001"),
        "api_key_configured": api_key_present,
        "index_ready": retriever.is_ready,
        "pages_indexed": len(retriever.pages),
        "chunks_indexed": len(retriever.chunks),
        "index_meta": retriever.meta,
        "limits": guard.stats,
    }


@app.post("/api/rag/chat")
def chat(req: ChatRequest, request: Request) -> StreamingResponse:
    message = req.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")
    if len(message) > MAX_MESSAGE_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"Message too long (max {MAX_MESSAGE_CHARS} characters).",
        )

    retriever.reload_if_changed()
    if not retriever.is_ready:
        raise HTTPException(
            status_code=503,
            detail="RAG index is not built yet. Run `uv run python indexer.py` inside rag-service/.",
        )

    try:
        llm = get_llm()
    except LLMConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # Verify embed_model consistency with index
    indexed_embed = retriever.meta.get("embed_model")
    if indexed_embed and indexed_embed != llm.embed_model:
        raise HTTPException(
            status_code=503,
            detail=(
                f"Index embed_model ({indexed_embed}) does not match configured "
                f"EMBED_MODEL ({llm.embed_model}). Re-run `uv run python indexer.py --rebuild`."
            ),
        )

    client_ip = get_client_ip(request)
    trimmed_history = [
        {"role": t.role, "content": t.content[:1500]}
        for t in req.history[-MAX_HISTORY_TURNS:]
    ]

    selected_text = (req.selected_text or "").strip() or None
    selected_section = (req.selected_section or "").strip() or None
    selected_table = (req.selected_table or "").strip() or None
    selected_image = req.selected_image
    has_attachment = bool(selected_text or selected_table or selected_image)

    # Cache hit check for single-turn / starter questions without attachments
    cache_key = ""
    if not trimmed_history and not has_attachment:
        norm_url = (req.current_url or "").split("#")[0].split("?")[0]
        cache_key = f"{norm_url}||{message.lower()}"
        cached = guard.get_cached(cache_key)
        if cached is not None:
            cached_answer, cached_sources = cached

            def cached_stream() -> Iterator[str]:
                yield sse_event("sources", {"sources": cached_sources, "cached": True})
                yield sse_event("delta", {"text": cached_answer})
                yield sse_event("done", {"cached": True})

            return StreamingResponse(cached_stream(), media_type="text/event-stream")

    try:
        guard.check_and_acquire(client_ip)
    except RateLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc

    def event_stream() -> Iterator[str]:
        collected: list[str] = []
        try:
            # Enrich retrieval query with selected quote / chart caption / section
            retrieval_parts = [message]
            if selected_section:
                retrieval_parts.append(selected_section)
            if selected_text:
                retrieval_parts.append(selected_text[:500])
            if selected_image and selected_image.caption:
                retrieval_parts.append(selected_image.caption)
            if selected_table:
                retrieval_parts.append(selected_table[:300])
            retrieval_query = "\n".join(retrieval_parts)

            q_emb = llm.embed_query(retrieval_query)
            chunks = retriever.search(
                query=retrieval_query,
                query_embedding=q_emb,
                current_url=req.current_url,
                top_k=8,
            )

            # Deduplicate source links for UI source chips
            sources: list[dict[str, str]] = []
            seen_urls: set[str] = set()
            for ch in chunks:
                if ch.full_url not in seen_urls:
                    seen_urls.add(ch.full_url)
                    sources.append(
                        {
                            "title": f"{ch.page_title} — {ch.section_title}",
                            "url": ch.full_url,
                            "type": ch.chunk_type,
                        }
                    )

            yield sse_event("sources", {"sources": sources[:6], "cached": False})

            system_instruction = build_system_instruction(KNOWLEDGE_DIR, retriever.pages)
            user_prompt = build_user_prompt(
                message=message,
                chunks=chunks,
                current_url=req.current_url,
                current_title=req.current_title,
                selected_text=selected_text,
                selected_section=selected_section,
                selected_table=selected_table,
                image_caption=selected_image.caption if selected_image else None,
                has_image=selected_image is not None,
                pages=retriever.pages,
                related_urls=retriever.get_related_urls(req.current_url),
            )

            image_payload = (
                {
                    "mime_type": selected_image.mime_type,
                    "data": selected_image.data_base64,
                }
                if selected_image is not None
                else None
            )

            for delta in llm.stream_chat(
                system_instruction=system_instruction,
                user_prompt=user_prompt,
                history=trimmed_history,
                max_output_tokens=MAX_OUTPUT_TOKENS,
                image=image_payload,
            ):
                collected.append(delta)
                yield sse_event("delta", {"text": delta})

            full_answer = "".join(collected)
            if cache_key and full_answer:
                guard.set_cached(cache_key, full_answer, sources[:6])

            yield sse_event("done", {"cached": False})
        except Exception as exc:
            yield sse_event("error", {"message": f"Assistant error: {exc}"})
        finally:
            guard.release(client_ip)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
