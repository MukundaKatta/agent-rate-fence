"""Per-key sliding-window rate limiter for LLM agent operations.

All timing is wall-clock based (``time.monotonic``).  The clock is
injectable so tests run deterministically without sleeping.

Example::

    from agent_rate_fence import AgentRateFence

    # Allow 10 calls per minute per key
    fence = AgentRateFence(max_calls=10, window_seconds=60)

    if fence.allow("user:alice"):
        result = call_llm(...)
    else:
        raise ValueError("Rate limit exceeded for alice")

    # Or raise automatically
    fence.require("user:alice")   # raises RateLimitExceeded if over limit
    result = call_llm(...)
"""

from __future__ import annotations

import time
from collections import deque
from typing import Callable


class RateLimitExceeded(Exception):
    """Raised by :meth:`AgentRateFence.require` when the key is throttled.

    Attributes:
        key:        The rate-limited key.
        max_calls:  The configured call limit.
        window_seconds: The window size.
    """

    def __init__(self, key: str, max_calls: int, window_seconds: float) -> None:
        self.key = key
        self.max_calls = max_calls
        self.window_seconds = window_seconds
        super().__init__(
            f"Rate limit exceeded for '{key}': {max_calls} calls per {window_seconds}s"
        )


class AgentRateFence:
    """Sliding-window rate limiter with per-key call tracking.

    Each key gets its own independent call history.  The window slides
    forward in real time — old entries outside the window are pruned on
    every ``allow``/``check``/``require`` call.

    Args:
        max_calls:      Maximum number of allowed calls per window per key.
        window_seconds: Size of the sliding window in seconds.
        clock:          Callable returning the current time as a float.
                        Defaults to ``time.monotonic``.  Inject a fake
                        clock in tests for deterministic behaviour.
    """

    def __init__(
        self,
        max_calls: int,
        window_seconds: float,
        *,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if max_calls < 1:
            raise ValueError(f"max_calls must be >= 1, got {max_calls}")
        if window_seconds <= 0:
            raise ValueError(f"window_seconds must be > 0, got {window_seconds}")
        self._max = max_calls
        self._window = window_seconds
        self._clock = clock or time.monotonic
        # key -> deque of timestamps (oldest first)
        self._history: dict[str, deque[float]] = {}

    # ------------------------------------------------------------------
    # Core API
    # ------------------------------------------------------------------

    def allow(self, key: str) -> bool:
        """Check whether *key* is within the rate limit, and record the call.

        If the call is allowed, it is **recorded** (counts against the limit).
        If it is not allowed, nothing is recorded.

        Args:
            key: Arbitrary string identifying the resource or caller.

        Returns:
            ``True`` if the call is allowed; ``False`` if throttled.
        """
        now = self._clock()
        dq = self._get_dq(key)
        self._prune(dq, now)
        if len(dq) >= self._max:
            return False
        dq.append(now)
        return True

    def require(self, key: str) -> None:
        """Like :meth:`allow`, but raises on throttle.

        Args:
            key: Arbitrary string identifying the resource or caller.

        Raises:
            RateLimitExceeded: If the key is currently throttled.
        """
        if not self.allow(key):
            raise RateLimitExceeded(key, self._max, self._window)

    def check(self, key: str) -> bool:
        """Check whether *key* is within the rate limit **without** recording.

        Args:
            key: Arbitrary string to check.

        Returns:
            ``True`` if a call would be allowed right now; ``False`` if
            the key is currently throttled.
        """
        now = self._clock()
        dq = self._get_dq(key)
        self._prune(dq, now)
        return len(dq) < self._max

    def record(self, key: str) -> None:
        """Record a call without checking the limit.

        Useful when the call already happened externally but you still want
        to track it against the window.

        Args:
            key: Arbitrary string identifying the resource or caller.
        """
        now = self._clock()
        dq = self._get_dq(key)
        self._prune(dq, now)
        dq.append(now)

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def remaining(self, key: str) -> int:
        """Return how many more calls *key* can make in the current window.

        Args:
            key: Key to query.

        Returns:
            Number of remaining calls (>= 0).
        """
        now = self._clock()
        dq = self._get_dq(key)
        self._prune(dq, now)
        return max(0, self._max - len(dq))

    def used(self, key: str) -> int:
        """Return how many calls *key* has made in the current window.

        Args:
            key: Key to query.
        """
        now = self._clock()
        dq = self._get_dq(key)
        self._prune(dq, now)
        return len(dq)

    def reset_at(self, key: str) -> float | None:
        """Return the wall-clock time (from :attr:`clock`) when the oldest
        call leaves the window, or ``None`` if no calls have been made.

        Args:
            key: Key to query.
        """
        dq = self._get_dq(key)
        if not dq:
            return None
        return dq[0] + self._window

    # ------------------------------------------------------------------
    # Management
    # ------------------------------------------------------------------

    def reset(self, key: str) -> AgentRateFence:
        """Clear the call history for *key*.

        Args:
            key: Key to reset.

        Returns:
            ``self`` for chaining.
        """
        self._history.pop(key, None)
        return self

    def reset_all(self) -> AgentRateFence:
        """Clear the call history for all keys.

        Returns:
            ``self`` for chaining.
        """
        self._history.clear()
        return self

    def keys(self) -> list[str]:
        """Return a sorted list of all keys that have call history."""
        return sorted(self._history.keys())

    @property
    def max_calls(self) -> int:
        """The configured call limit per window."""
        return self._max

    @property
    def window_seconds(self) -> float:
        """The configured window size in seconds."""
        return self._window

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _get_dq(self, key: str) -> deque[float]:
        if key not in self._history:
            self._history[key] = deque()
        return self._history[key]

    def _prune(self, dq: deque[float], now: float) -> None:
        """Remove timestamps older than ``now - window_seconds``."""
        cutoff = now - self._window
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def __repr__(self) -> str:
        return f"AgentRateFence(max_calls={self._max}, window_seconds={self._window})"
