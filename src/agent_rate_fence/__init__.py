"""agent_rate_fence — per-key sliding-window rate limiting for agent loops.

Limit how many times a tool (or any key) can be called within a time window.
Zero runtime dependencies (standard library only).

See :class:`RateFence` for a single limit and :class:`PerKeyRateFence` for
per-key limits.
"""

from .core import (
    PerKeyRateFence,
    RateFence,
    RateLimitExceeded,
)

__version__ = "0.1.0"

__all__ = [
    "PerKeyRateFence",
    "RateFence",
    "RateLimitExceeded",
    "__version__",
]
