# agent-rate-fence

Per-key sliding-window rate limiting for agent loops. Zero dependencies.

```python
from agent_rate_fence import PerKeyRateFence

fence = PerKeyRateFence(
    limits={
        "web_search": (5, 60),   # 5 calls per minute
        "read_file": (20, 60),
    },
    default=(3, 60),
)

if fence.acquire("web_search"):
    result = web_search(query)
else:
    # retry after fence.retry_after("web_search") seconds
```

## Install

```bash
pip install agent-rate-fence
```
