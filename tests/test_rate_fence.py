import time
import pytest
from agent_rate_fence import RateLimitExceeded, RateFence, PerKeyRateFence


# ---------------------------------------------------------------------------
# RateFence — basic
# ---------------------------------------------------------------------------

def test_init_invalid_limit():
    with pytest.raises(ValueError):
        RateFence(limit=0, window_seconds=60)

def test_init_invalid_window():
    with pytest.raises(ValueError):
        RateFence(limit=5, window_seconds=0)

def test_check_under_limit():
    f = RateFence(limit=5, window_seconds=60)
    assert f.check()

def test_acquire_under_limit():
    f = RateFence(limit=5, window_seconds=60)
    assert f.acquire()

def test_acquire_at_limit():
    f = RateFence(limit=3, window_seconds=60)
    f.acquire()
    f.acquire()
    f.acquire()
    assert not f.acquire()

def test_acquire_raise_mode():
    f = RateFence(limit=1, window_seconds=60)
    f.acquire()
    with pytest.raises(RateLimitExceeded):
        f.acquire(raise_on_limit=True)

def test_rate_limit_exceeded_attrs():
    f = RateFence(limit=1, window_seconds=60)
    f.acquire()
    try:
        f.acquire(raise_on_limit=True)
    except RateLimitExceeded as e:
        assert e.limit == 1
        assert e.window_seconds == 60
        assert e.retry_after >= 0

def test_remaining_full():
    f = RateFence(limit=5, window_seconds=60)
    assert f.remaining() == 5

def test_remaining_after_calls():
    f = RateFence(limit=5, window_seconds=60)
    f.acquire()
    f.acquire()
    assert f.remaining() == 3

def test_used_after_calls():
    f = RateFence(limit=5, window_seconds=60)
    f.acquire()
    f.acquire()
    assert f.used() == 2

def test_retry_after_zero_when_under():
    f = RateFence(limit=5, window_seconds=60)
    assert f.retry_after() == 0.0

def test_retry_after_positive_when_over():
    f = RateFence(limit=2, window_seconds=60)
    f.acquire()
    f.acquire()
    assert f.retry_after() > 0

def test_reset():
    f = RateFence(limit=3, window_seconds=60)
    f.acquire()
    f.acquire()
    f.reset()
    assert f.used() == 0
    assert f.remaining() == 3

def test_window_expiry():
    f = RateFence(limit=2, window_seconds=0.05)
    f.acquire()
    f.acquire()
    assert not f.acquire()
    time.sleep(0.06)
    # Window expired — should work again
    assert f.acquire()


# ---------------------------------------------------------------------------
# PerKeyRateFence — basic
# ---------------------------------------------------------------------------

def test_per_key_acquire_under():
    f = PerKeyRateFence(limits={"search": (3, 60)})
    assert f.acquire("search")

def test_per_key_acquire_at_limit():
    f = PerKeyRateFence(limits={"search": (2, 60)})
    f.acquire("search")
    f.acquire("search")
    assert not f.acquire("search")

def test_per_key_check():
    f = PerKeyRateFence(limits={"search": (3, 60)})
    assert f.check("search")
    f.acquire("search")
    f.acquire("search")
    f.acquire("search")
    assert not f.check("search")

def test_per_key_different_keys_independent():
    f = PerKeyRateFence(limits={"a": (1, 60), "b": (5, 60)})
    f.acquire("a")
    assert not f.acquire("a")
    assert f.acquire("b")

def test_per_key_default_applied():
    f = PerKeyRateFence(default=(2, 60))
    f.acquire("unknown_tool")
    f.acquire("unknown_tool")
    assert not f.acquire("unknown_tool")

def test_per_key_unconstrained():
    f = PerKeyRateFence()  # no limits, no default
    for _ in range(100):
        assert f.acquire("tool")  # always allowed

def test_per_key_remaining():
    f = PerKeyRateFence(limits={"t": (5, 60)})
    f.acquire("t")
    assert f.remaining("t") == 4

def test_per_key_remaining_unconstrained():
    f = PerKeyRateFence()
    assert f.remaining("t") is None

def test_per_key_used():
    f = PerKeyRateFence(limits={"t": (5, 60)})
    f.acquire("t")
    f.acquire("t")
    assert f.used("t") == 2

def test_per_key_retry_after_zero():
    f = PerKeyRateFence(limits={"t": (5, 60)})
    assert f.retry_after("t") == 0.0

def test_per_key_retry_after_positive():
    f = PerKeyRateFence(limits={"t": (2, 60)})
    f.acquire("t")
    f.acquire("t")
    assert f.retry_after("t") > 0

def test_per_key_raise_on_limit():
    f = PerKeyRateFence(limits={"t": (1, 60)})
    f.acquire("t")
    with pytest.raises(RateLimitExceeded) as exc:
        f.acquire("t", raise_on_limit=True)
    assert exc.value.key == "t"

def test_per_key_reset_one():
    f = PerKeyRateFence(limits={"a": (1, 60), "b": (1, 60)})
    f.acquire("a")
    f.acquire("b")
    f.reset("a")
    assert f.check("a")   # reset
    assert not f.check("b")  # still limited

def test_per_key_reset_all():
    f = PerKeyRateFence(limits={"a": (1, 60), "b": (1, 60)})
    f.acquire("a")
    f.acquire("b")
    f.reset()
    assert f.check("a")
    assert f.check("b")

def test_per_key_summary():
    f = PerKeyRateFence(limits={"search": (5, 60)})
    f.acquire("search")
    s = f.summary()
    assert "search" in s
    assert s["search"]["used"] == 1
    assert s["search"]["remaining"] == 4
