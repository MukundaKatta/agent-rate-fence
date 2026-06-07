# agent-rate-fence

Per-key sliding-window rate limiting for agent loops. Limit how many times a
tool (or any key) can be called within a rolling time window. Pure Python,
**zero runtime dependencies** (standard library only).

LLM agents that call tools in a loop can easily run away — hammering a search
API, re-reading the same file, or burning through a quota in seconds.
`agent-rate-fence` gives you a tiny, in-process fence that says "no more than N
calls of this kind per W seconds" without pulling in Redis, a web server, or
any third-party package.

## Install

```bash
pip install agent-rate-fence
```

Requires Python 3.10+.

## Quick start

```python
from agent_rate_fence import PerKeyRateFence

fence = PerKeyRateFence(
    limits={
        "web_search": (5, 60),   # 5 calls per 60 seconds
        "read_file": (20, 60),   # 20 calls per 60 seconds
    },
    default=(3, 60),             # every other tool: 3 per 60 seconds
)

if fence.acquire("web_search"):
    result = web_search(query)
else:
    wait = fence.retry_after("web_search")
    print(f"web_search is rate limited; retry in {wait:.1f}s")
```

### Guarding a tool dispatcher in an agent loop

A common pattern: a single `PerKeyRateFence` in front of whatever runs the
agent's chosen tool.

```python
from agent_rate_fence import PerKeyRateFence, RateLimitExceeded

fence = PerKeyRateFence(
    limits={"web_search": (5, 60), "shell": (10, 60)},
    default=(20, 60),
)

def run_tool(name: str, **kwargs):
    # Raises RateLimitExceeded instead of silently dropping the call.
    fence.acquire(name, raise_on_limit=True)
    return TOOLS[name](**kwargs)

try:
    output = run_tool("web_search", query="...")
except RateLimitExceeded as exc:
    # Hand a useful message back to the model so it can wait or pick another tool.
    output = f"Rate limit hit for {exc.key}; retry in {exc.retry_after:.1f}s."
```

### A single global limit

If you only need one limit (not per-key), use `RateFence` directly:

```python
from agent_rate_fence import RateFence

fence = RateFence(limit=10, window_seconds=60)

if fence.check():          # peek without consuming
    if fence.acquire():    # consume one slot
        call_api()
```

## How it works

Each key keeps a `deque` of monotonic timestamps. On every call, timestamps
older than `window_seconds` are evicted, and a call is allowed only if fewer
than `limit` timestamps remain in the window. This is a true **sliding
window** (not fixed buckets), so a burst at the end of one window plus a burst
at the start of the next can never exceed `limit` within any `window_seconds`
span.

Timing uses `time.monotonic()`, so it is unaffected by wall-clock or NTP
adjustments.

> Note: this is an in-process, single-machine fence. It is not shared across
> processes or hosts and is intended for guarding a single agent loop.

## API

### `RateFence(limit, window_seconds)`

A sliding-window limiter for one key / one global limit.

| Method | Description |
| --- | --- |
| `check() -> bool` | True if a call would be allowed right now. Does **not** record a call. |
| `acquire(*, raise_on_limit=False) -> bool` | Record a call. Returns True if under the limit, False if not. With `raise_on_limit=True`, raises `RateLimitExceeded` instead of returning False. |
| `retry_after() -> float` | Seconds until the next call would succeed; `0.0` if under the limit. |
| `remaining() -> int` | Calls remaining in the current window. |
| `used() -> int` | Calls recorded in the current window. |
| `reset() -> None` | Clear all recorded calls. |

Constructor raises `ValueError` if `limit` or `window_seconds` is not positive.

### `PerKeyRateFence(limits=None, *, default=None)`

Routes each key to its own `RateFence`.

- `limits`: `{key: (limit, window_seconds)}` for known keys.
- `default`: `(limit, window_seconds)` applied to any key not in `limits`.
  If `default` is `None`, unlisted keys are **unconstrained** (always allowed).

| Method | Description |
| --- | --- |
| `check(key) -> bool` | True if a call to `key` would be allowed now (True for unconstrained keys). |
| `acquire(key, *, raise_on_limit=False) -> bool` | Record a call to `key`. Same semantics as `RateFence.acquire`. |
| `retry_after(key) -> float` | Seconds until the next call to `key` would succeed. |
| `remaining(key) -> int \| None` | Calls remaining for `key`; `None` if unconstrained. |
| `used(key) -> int` | Calls recorded for `key` in the current window. |
| `reset(key=None) -> None` | Reset one key, or all keys if `key is None`. |
| `summary() -> dict` | `{key: {"used", "remaining", "limit"}}` for every key touched so far. |

### `RateLimitExceeded`

Raised by `acquire(..., raise_on_limit=True)`. Attributes: `key`, `limit`,
`window_seconds`, `retry_after`.

## Development

The test suite uses only the standard library, so no install or extra tooling
is needed to run it:

```bash
python3 -m unittest discover -s tests -v
```

Linting (optional) uses [ruff](https://docs.astral.sh/ruff/):

```bash
pip install -e ".[dev]"
ruff check src tests
ruff format --check src tests
```

## License

MIT — see [LICENSE](LICENSE).
