# agent-rate-fence

Per-key sliding-window rate limiter for LLM agent operations.

Zero dependencies. Injectable clock for deterministic testing.

## Install

```bash
pip install agent-rate-fence
```

## Usage

```python
from agent_rate_fence import AgentRateFence, RateLimitExceeded

# 10 calls per 60 seconds per key
fence = AgentRateFence(max_calls=10, window_seconds=60)

if fence.allow("user:alice"):
    result = call_llm(...)
else:
    print("Rate limited")

# Or raise automatically
try:
    fence.require("user:alice")
    result = call_llm(...)
except RateLimitExceeded as e:
    print(f"Throttled: {e}")
```

## API

### `AgentRateFence(max_calls, window_seconds, *, clock=None)`

| Parameter | Description |
|-----------|-------------|
| `max_calls` | Maximum calls per window per key. |
| `window_seconds` | Sliding window size in seconds. |
| `clock` | Optional `() -> float` for deterministic testing. |

### Core

| Method | Returns | Description |
|--------|---------|-------------|
| `allow(key)` | `bool` | Check and record. Returns `False` if throttled. |
| `require(key)` | `None` | Like `allow()` but raises `RateLimitExceeded`. |
| `check(key)` | `bool` | Check without recording. |
| `record(key)` | `None` | Record without checking. |

### Queries

| Method | Returns | Description |
|--------|---------|-------------|
| `remaining(key)` | `int` | Remaining calls in current window. |
| `used(key)` | `int` | Calls made in current window. |
| `reset_at(key)` | `float \| None` | When the oldest call leaves the window. |
| `keys()` | `list[str]` | Sorted list of all tracked keys. |

### Management

| Method | Returns | Description |
|--------|---------|-------------|
| `reset(key)` | `self` | Clear history for one key. |
| `reset_all()` | `self` | Clear history for all keys. |

## Testing with a fake clock

```python
class FakeClock:
    def __init__(self): self.t = 0.0
    def __call__(self): return self.t

clock = FakeClock()
fence = AgentRateFence(max_calls=2, window_seconds=10, clock=clock)

fence.allow("k")  # t=0
fence.allow("k")  # t=0
assert fence.allow("k") is False  # throttled

clock.t = 11  # advance past the window
assert fence.allow("k") is True   # allowed again
```

## License

MIT
