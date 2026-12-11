"""Hybrid retriever: SQLite FTS5 (BM25) + in-memory numpy cosine + RRF."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import numpy as np

CODE_INTENT_RE = re.compile(
    r"\b(code|r code|r-code|script|scripts|function|glmnet|cv\.glmnet|glm\.nb|"
    r"ggplot|dplyr|parquet|sqlite|ferry|ellis|1-ferry|2-ellis|flow\.r|"
    r"source|implementation|implement|recode|formula|syntax|"
    r"код|коду|скрипт|функці|реаліз|пакет|бібліотек|порахувал|перекодув)\b",
    re.IGNORECASE,
)

CURRENT_PAGE_RE = re.compile(
    r"\b(this page|this report|this chart|this graph|this table|here|"
    r"ця сторінк|цю сторінк|цій сторінц|цей звіт|цей графік|ця таблиц|тут)\b",
    re.IGNORECASE,
)


BOILERPLATE_SECTIONS = {"session", "session info", "session information", "session-info"}


@dataclass
class RetrievedChunk:
    chunk_id: int
    chunk_type: str
    url: str
    anchor: str
    page_title: str
    section_title: str
    report_id: str
    text: str
    score: float

    @property
    def full_url(self) -> str:
        if self.anchor and self.url.startswith("/"):
            return f"{self.url}#{self.anchor}"
        return self.url


class HybridRetriever:
    def __init__(self, index_path: Path) -> None:
        self.index_path = index_path
        self._mtime: float = 0.0
        self.meta: dict[str, str] = {}
        self.pages: list[dict[str, str]] = []
        self.chunks: list[dict] = []
        self.id_to_idx: dict[int, int] = {}
        self.embeddings: np.ndarray | None = None
        self.reload_if_changed()

    def reload_if_changed(self) -> None:
        if not self.index_path.exists():
            return
        mtime = self.index_path.stat().st_mtime
        if mtime == self._mtime and self.chunks:
            return

        conn = sqlite3.connect(self.index_path)
        conn.row_factory = sqlite3.Row
        try:
            self.meta = {
                row["key"]: row["value"]
                for row in conn.execute("SELECT key, value FROM meta")
            }
            self.pages = [
                dict(row)
                for row in conn.execute(
                    "SELECT url, title, report_id, summary FROM pages ORDER BY url"
                )
            ]
            rows = conn.execute(
                """
                SELECT id, chunk_type, url, anchor, page_title,
                       section_title, report_id, text, embedding
                FROM chunks
                ORDER BY id
                """
            ).fetchall()
        finally:
            conn.close()

        self.chunks = []
        self.id_to_idx = {}
        vecs: list[np.ndarray] = []
        for idx, row in enumerate(rows):
            self.chunks.append(
                {
                    "id": row["id"],
                    "chunk_type": row["chunk_type"],
                    "url": row["url"],
                    "anchor": row["anchor"],
                    "page_title": row["page_title"],
                    "section_title": row["section_title"],
                    "report_id": row["report_id"],
                    "text": row["text"],
                }
            )
            self.id_to_idx[row["id"]] = idx
            vecs.append(np.frombuffer(row["embedding"], dtype=np.float32))

        self.embeddings = np.vstack(vecs) if vecs else None
        self._mtime = mtime

    @property
    def is_ready(self) -> bool:
        return bool(self.chunks) and self.embeddings is not None

    def _fts_search(self, query: str, limit: int = 30) -> list[int]:
        tokens = re.findall(r"[A-Za-z0-9_\u0400-\u04FF]{2,}", query)
        if not tokens:
            return []
        # OR-join sanitized tokens so partial keyword hits still rank cleanly
        fts_query = " OR ".join(f'"{tok}"' for tok in tokens[:14])
        conn = sqlite3.connect(self.index_path)
        try:
            rows = conn.execute(
                """
                SELECT rowid
                FROM chunks_fts
                WHERE chunks_fts MATCH ?
                ORDER BY bm25(chunks_fts, 4.0, 3.0, 5.0, 1.0)
                LIMIT ?
                """,
                (fts_query, limit),
            ).fetchall()
            return [int(r[0]) for r in rows]
        except sqlite3.OperationalError:
            return []
        finally:
            conn.close()

    def search(
        self,
        query: str,
        query_embedding: list[float],
        current_url: str | None = None,
        top_k: int = 8,
    ) -> list[RetrievedChunk]:
        self.reload_if_changed()
        if not self.is_ready or self.embeddings is None:
            return []

        want_code = bool(CODE_INTENT_RE.search(query))
        focus_current = bool(current_url and CURRENT_PAGE_RE.search(query))
        norm_current = (current_url or "").split("#")[0].split("?")[0].strip()

        # 1. Dense vector ranking (cosine similarity on L2-normalized rows)
        q_vec = np.asarray(query_embedding, dtype=np.float32)
        q_norm = float(np.linalg.norm(q_vec))
        if q_norm > 0:
            q_vec = q_vec / q_norm
        sims = self.embeddings @ q_vec
        vec_order = np.argsort(-sims)[:40]

        # 2. Sparse FTS5 BM25 ranking
        fts_ids = self._fts_search(query, limit=30)

        # 3. Reciprocal Rank Fusion (RRF)
        k_rrf = 50.0
        scores: dict[int, float] = {}

        for rank, idx in enumerate(vec_order):
            cid = self.chunks[int(idx)]["id"]
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k_rrf + rank + 1)

        for rank, cid in enumerate(fts_ids):
            if cid in self.id_to_idx:
                scores[cid] = scores.get(cid, 0.0) + 1.15 / (k_rrf + rank + 1)

        # Boost chunks from the user's current page when appropriate
        if norm_current:
            page_boost = 0.035 if focus_current else 0.008
            for idx, ch in enumerate(self.chunks):
                if ch["url"] == norm_current:
                    cid = ch["id"]
                    if cid in scores or focus_current:
                        base = scores.get(cid, float(max(0.0, sims[idx])) * 0.01)
                        scores[cid] = base + page_boost

        ranked_ids = sorted(scores.keys(), key=lambda c: scores[c], reverse=True)

        def is_boilerplate(ch: dict) -> bool:
            sec = (ch.get("section_title") or "").strip().lower()
            anc = (ch.get("anchor") or "").strip().lower()
            return sec in BOILERPLATE_SECTIONS or anc in BOILERPLATE_SECTIONS

        selected: list[RetrievedChunk] = []
        if want_code:
            # Blend prose/tables + R code chunks
            content_quota, code_quota = 5, 4
            c_taken = k_taken = 0
            for cid in ranked_ids:
                ch = self.chunks[self.id_to_idx[cid]]
                if is_boilerplate(ch):
                    continue
                if ch["chunk_type"] == "code" and k_taken < code_quota:
                    selected.append(self._to_result(ch, scores[cid]))
                    k_taken += 1
                elif ch["chunk_type"] == "content" and c_taken < content_quota:
                    selected.append(self._to_result(ch, scores[cid]))
                    c_taken += 1
                if c_taken >= content_quota and k_taken >= code_quota:
                    break
        else:
            # Narrative & tables only (avoids R plotting noise)
            for cid in ranked_ids:
                ch = self.chunks[self.id_to_idx[cid]]
                if ch["chunk_type"] != "content" or is_boilerplate(ch):
                    continue
                selected.append(self._to_result(ch, scores[cid]))
                if len(selected) >= top_k:
                    break

        return selected

    @staticmethod
    def _to_result(ch: dict, score: float) -> RetrievedChunk:
        return RetrievedChunk(
            chunk_id=ch["id"],
            chunk_type=ch["chunk_type"],
            url=ch["url"],
            anchor=ch["anchor"],
            page_title=ch["page_title"],
            section_title=ch["section_title"],
            report_id=ch["report_id"],
            text=ch["text"],
            score=score,
        )
