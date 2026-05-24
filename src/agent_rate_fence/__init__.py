"""
agent-rate-fence: Per-key sliding-window rate limiter for multi-tenant agent deployments.

Rate-limit by user_id, session_id, tenant_id, or any string key. Thread-safe, zero deps.
"""

import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from functools import wraps

__all__ = ["RateFence", "RateLimitExceededError"]
__version__ = "0.1.0"


class RateLimitExceededError(Exception):
    """Raised when a key exceeds the configured rate limit."""

    def __init__(self, key: str, limit: int, window_seconds: float) -> None:
        self.key = key
        self.limit = limit
        self.window_seconds = window_seconds
        super().__init__(
            f"Rate limit exceeded for '{key}': {limit} calls per {window_seconds}s"
        )


class RateFence:
    """
    Thread-safe sliding-window rate limiter keyed by arbitrary string keys.

    Each key (user_id, tenant_id, session_id, etc.) maintains its own deque of
    call timestamps. On each operation, timestamps older than ``window_seconds``
    are pruned from the front of the deque before counting.

    Args:
        window_seconds: Length of the sliding window in seconds. Default 60.
        max_calls: Maximum number of calls allowed within the window. Default 100.
    """

    def __init__(self, window_seconds: float = 60.0, max_calls: int = 100) -> None:
        self._window = window_seconds
        self._max_calls = max_calls
        # RLock so internal helpers can call each other without deadlock.
        self._lock = threading.RLock()
        self._timestamps: dict[str, deque[float]] = defaultdict(deque)

    # ------------------------------------------------------------------
    # Internal helpers (must be called with lock held)
    # ------------------------------------------------------------------

    def _prune(self, key: str) -> None:
        """Remove timestamps that have fallen outside the current window."""
        dq = self._timestamps[key]
        cutoff = time.time() - self._window
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def _count(self, key: str) -> int:
        """Return the number of calls in window for *key* (after pruning)."""
        self._prune(key)
        return len(self._timestamps[key])

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def check(self, key: str) -> bool:
        """
        Return True if *key* has fewer than max_calls in the current window.

        This is a read-only probe — it does **not** record a call.
        """
        with self._lock:
            return self._count(key) < self._max_calls

    def record(self, key: str) -> None:
        """
        Record one call for *key*.

        Does not check the limit — use :meth:`check_and_record` for
        atomic check-then-record semantics.
        """
        with self._lock:
            self._timestamps[key].append(time.time())

    def check_and_record(self, key: str) -> bool:
        """
        Atomically check the limit and, if under it, record the call.

        Returns:
            True  if *key* was under the limit and the call was recorded.
            False if *key* was at or over the limit (nothing is recorded).
        """
        with self._lock:
            if self._count(key) < self._max_calls:
                self._timestamps[key].append(time.time())
                return True
            return False

    def remaining(self, key: str) -> int:
        """
        Return the number of calls *key* may still make in the current window.

        Returns max_calls when no calls have been recorded for *key*.
        Returns 0 when the key is at or over the limit.
        """
        with self._lock:
            used = self._count(key)
            return max(0, self._max_calls - used)

    def reset_at(self, key: str) -> float:
        """
        Return the Unix timestamp at which the oldest in-window call expires.

        Returns 0.0 if no calls have been recorded for *key*.
        """
        with self._lock:
            self._prune(key)
            dq = self._timestamps[key]
            if not dq:
                return 0.0
            return dq[0] + self._window

    def enforced(self, key_fn: Callable) -> Callable:
        """
        Decorator factory that enforces the rate limit for the decorated function.

        ``key_fn`` receives the same ``(*args, **kwargs)`` as the decorated
        function and must return the string key to rate-limit against.

        Example::

            fence = RateFence(window_seconds=60, max_calls=10)

            @fence.enforced(lambda *a, **kw: kw["user_id"])
            def handle_request(user_id: str, payload: dict) -> dict:
                ...

        Raises:
            RateLimitExceededError: when the key is over the limit.
        """

        def decorator(fn: Callable) -> Callable:
            @wraps(fn)
            def wrapper(*args, **kwargs):
                key = key_fn(*args, **kwargs)
                if not self.check_and_record(key):
                    raise RateLimitExceededError(key, self._max_calls, self._window)
                return fn(*args, **kwargs)

            return wrapper

        return decorator

    def clear(self, key: str | None = None) -> None:
        """
        Clear call history.

        Args:
            key: If given, clear only this key's history.
                 If None, clear history for all keys.
        """
        with self._lock:
            if key is None:
                self._timestamps.clear()
            elif key in self._timestamps:
                del self._timestamps[key]

    def keys(self) -> list[str]:
        """Return a snapshot list of all currently tracked keys."""
        with self._lock:
            return list(self._timestamps.keys())
