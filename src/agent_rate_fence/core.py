"""
agent_rate_fence — per-key sliding-window rate limiting for agent loops.

Limit how many times a tool (or any key) can be called within a time window.
Zero dependencies (stdlib: collections, time).
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from typing import Any

# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class RateLimitExceeded(Exception):
    """Raised when a rate limit is exceeded."""

    def __init__(
        self,
        key: str,
        limit: int,
        window_seconds: float,
        retry_after: float,
    ) -> None:
        self.key = key
        self.limit = limit
        self.window_seconds = window_seconds
        self.retry_after = retry_after
        super().__init__(
            f"Rate limit exceeded for {key!r}: {limit} per {window_seconds}s "
            f"(retry after {retry_after:.2f}s)"
        )


# ---------------------------------------------------------------------------
# Single-key fence
# ---------------------------------------------------------------------------


class RateFence:
    """
    Sliding-window rate limiter for a single key or global limit.

    Usage::

        fence = RateFence(limit=5, window_seconds=60)

        if fence.acquire():
            call_api()
        else:
            # rate limited; wait fence.retry_after() seconds
    """

    def __init__(self, limit: int, window_seconds: float) -> None:
        """
        Args:
            limit: Max number of calls allowed within the window.
            window_seconds: Length of the sliding window in seconds.
        """
        if limit <= 0:
            raise ValueError("limit must be positive")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self.limit = limit
        self.window_seconds = window_seconds
        self._calls: deque[float] = deque()

    def _evict_old(self, now: float) -> None:
        cutoff = now - self.window_seconds
        while self._calls and self._calls[0] <= cutoff:
            self._calls.popleft()

    def check(self) -> bool:
        """
        Return True if a call can be made without exceeding the limit.

        Does NOT record the call.
        """
        now = time.monotonic()
        self._evict_old(now)
        return len(self._calls) < self.limit

    def acquire(self, *, raise_on_limit: bool = False) -> bool:
        """
        Attempt to record a call.

        Args:
            raise_on_limit: If True, raises :class:`RateLimitExceeded`
                            instead of returning False.

        Returns:
            True if the call was recorded (under limit).
            False if over limit (and ``raise_on_limit`` is False).
        """
        now = time.monotonic()
        self._evict_old(now)
        if len(self._calls) < self.limit:
            self._calls.append(now)
            return True
        if raise_on_limit:
            raise RateLimitExceeded(
                key="",
                limit=self.limit,
                window_seconds=self.window_seconds,
                retry_after=self.retry_after(),
            )
        return False

    def retry_after(self) -> float:
        """
        Return seconds to wait before the next call will succeed.

        Returns 0.0 if currently under limit.
        """
        now = time.monotonic()
        self._evict_old(now)
        if len(self._calls) < self.limit:
            return 0.0
        # Oldest call in window + window_seconds = when it expires
        oldest = self._calls[0]
        return max(0.0, (oldest + self.window_seconds) - now)

    def remaining(self) -> int:
        """Return number of calls remaining in the current window."""
        now = time.monotonic()
        self._evict_old(now)
        return max(0, self.limit - len(self._calls))

    def used(self) -> int:
        """Return number of calls made in the current window."""
        now = time.monotonic()
        self._evict_old(now)
        return len(self._calls)

    def reset(self) -> None:
        """Clear all recorded calls."""
        self._calls.clear()


# ---------------------------------------------------------------------------
# Per-key fence
# ---------------------------------------------------------------------------


@dataclass
class _FenceSpec:
    limit: int
    window_seconds: float


class PerKeyRateFence:
    """
    Per-key sliding-window rate limiter.

    Usage::

        fence = PerKeyRateFence(
            limits={
                "web_search": (5, 60),    # 5 calls per minute
                "read_file": (20, 60),    # 20 per minute
            },
            default=(3, 60),              # all other keys: 3 per minute
        )

        if fence.acquire("web_search"):
            result = web_search(query)
        else:
            # rate limited; wait fence.retry_after("web_search") seconds
    """

    def __init__(
        self,
        limits: dict[str, tuple[int, float]] | None = None,
        *,
        default: tuple[int, float] | None = None,
    ) -> None:
        """
        Args:
            limits: ``{key: (limit, window_seconds)}`` mapping.
            default: Default ``(limit, window_seconds)`` for unlisted keys.
                     If None, unlisted keys are unconstrained.
        """
        self._specs: dict[str, _FenceSpec] = {}
        if limits:
            for key, (lim, win) in limits.items():
                self._specs[key] = _FenceSpec(limit=lim, window_seconds=win)
        self._default: _FenceSpec | None = None
        if default is not None:
            self._default = _FenceSpec(limit=default[0], window_seconds=default[1])
        # Per-key RateFence instances (lazy)
        self._fences: dict[str, RateFence] = {}

    def _get_fence(self, key: str) -> RateFence | None:
        if key not in self._fences:
            spec = self._specs.get(key) or self._default
            if spec is None:
                return None  # unconstrained
            self._fences[key] = RateFence(limit=spec.limit, window_seconds=spec.window_seconds)
        return self._fences[key]

    def check(self, key: str) -> bool:
        """
        Return True if a call to *key* is currently under its limit.

        Returns True for unconstrained keys.
        """
        fence = self._get_fence(key)
        if fence is None:
            return True
        return fence.check()

    def acquire(self, key: str, *, raise_on_limit: bool = False) -> bool:
        """
        Attempt to record a call to *key*.

        Returns True if allowed, False if rate-limited.
        """
        fence = self._get_fence(key)
        if fence is None:
            return True
        if raise_on_limit:
            ok = fence.acquire(raise_on_limit=False)
            if not ok:
                raise RateLimitExceeded(
                    key=key,
                    limit=fence.limit,
                    window_seconds=fence.window_seconds,
                    retry_after=fence.retry_after(),
                )
            return True
        return fence.acquire()

    def retry_after(self, key: str) -> float:
        """Seconds to wait before the next call to *key* will succeed."""
        fence = self._get_fence(key)
        if fence is None:
            return 0.0
        return fence.retry_after()

    def remaining(self, key: str) -> int | None:
        """Calls remaining for *key*. None if key is unconstrained."""
        fence = self._get_fence(key)
        if fence is None:
            return None
        return fence.remaining()

    def used(self, key: str) -> int:
        """Calls made for *key* in the current window."""
        fence = self._get_fence(key)
        if fence is None:
            return 0
        return fence.used()

    def reset(self, key: str | None = None) -> None:
        """
        Reset recorded calls.

        Args:
            key: Reset a specific key; reset all if None.
        """
        if key is None:
            for f in self._fences.values():
                f.reset()
        elif key in self._fences:
            self._fences[key].reset()

    def summary(self) -> dict[str, Any]:
        """Return usage summary for all keys that have been accessed."""
        return {
            key: {"used": f.used(), "remaining": f.remaining(), "limit": f.limit}
            for key, f in self._fences.items()
        }
