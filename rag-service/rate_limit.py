"""In-memory per-IP rate limiting, global daily cap, concurrency lock, and TTL cache."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from datetime import date


class RateLimitExceeded(Exception):
    def __init__(self, message: str, retry_after: int = 60) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class GuardRails:
    def __init__(
        self,
        per_min: int = 5,
        per_hour: int = 20,
        per_day: int = 50,
        global_daily_cap: int = 300,
        cache_ttl_seconds: int = 3600,
    ) -> None:
        self.per_min = per_min
        self.per_hour = per_hour
        self.per_day = per_day
        self.global_daily_cap = global_daily_cap
        self.cache_ttl = cache_ttl_seconds

        self._lock = threading.Lock()
        self._ip_hits: dict[str, deque[float]] = defaultdict(deque)
        self._active_streams: set[str] = set()
        self._global_day: date = date.today()
        self._global_count: int = 0
        # cache_key -> (expires_at, answer_text, sources)
        self._cache: dict[str, tuple[float, str, list[dict[str, str]]]] = {}

    def _reset_global_if_new_day(self) -> None:
        today = date.today()
        if today != self._global_day:
            self._global_day = today
            self._global_count = 0

    def check_and_acquire(self, client_ip: str) -> None:
        now = time.time()
        with self._lock:
            self._reset_global_if_new_day()

            if self._global_count >= self.global_daily_cap:
                raise RateLimitExceeded(
                    "Daily assistant limit has been reached for this website. Please try again tomorrow.",
                    retry_after=3600,
                )

            if client_ip in self._active_streams:
                raise RateLimitExceeded(
                    "Please wait for your current response to finish before sending another message.",
                    retry_after=5,
                )

            q = self._ip_hits[client_ip]
            # Drop timestamps older than 24h
            day_cutoff = now - 86400
            while q and q[0] < day_cutoff:
                q.popleft()

            in_last_min = sum(1 for t in q if t >= now - 60)
            if in_last_min >= self.per_min:
                raise RateLimitExceeded(
                    f"Rate limit exceeded ({self.per_min} requests/minute). Please wait a moment.",
                    retry_after=30,
                )

            in_last_hour = sum(1 for t in q if t >= now - 3600)
            if in_last_hour >= self.per_hour:
                raise RateLimitExceeded(
                    f"Hourly limit exceeded ({self.per_hour} requests/hour). Please try again later.",
                    retry_after=600,
                )

            if len(q) >= self.per_day:
                raise RateLimitExceeded(
                    f"Daily personal limit exceeded ({self.per_day} requests/day). Please try again tomorrow.",
                    retry_after=3600,
                )

            q.append(now)
            self._global_count += 1
            self._active_streams.add(client_ip)

    def release(self, client_ip: str) -> None:
        with self._lock:
            self._active_streams.discard(client_ip)

    def get_cached(self, key: str) -> tuple[str, list[dict[str, str]]] | None:
        if self.cache_ttl <= 0:
            return None
        now = time.time()
        with self._lock:
            item = self._cache.get(key)
            if item is None:
                return None
            expires_at, answer, sources = item
            if now > expires_at:
                self._cache.pop(key, None)
                return None
            return answer, sources

    def set_cached(self, key: str, answer: str, sources: list[dict[str, str]]) -> None:
        if self.cache_ttl <= 0 or not answer.strip():
            return
        with self._lock:
            # Cap cache entries to keep memory bounded on 2GB VPS
            if len(self._cache) >= 200:
                oldest_key = next(iter(self._cache))
                self._cache.pop(oldest_key, None)
            self._cache[key] = (time.time() + self.cache_ttl, answer, sources)

    @property
    def stats(self) -> dict[str, int]:
        with self._lock:
            self._reset_global_if_new_day()
            return {
                "global_daily_used": self._global_count,
                "global_daily_cap": self.global_daily_cap,
                "cached_responses": len(self._cache),
            }
