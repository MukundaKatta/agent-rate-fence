"""Tests for agent_rate_fence.RateFence and RateLimitExceededError."""

import threading
import time

import pytest

from agent_rate_fence import RateFence, RateLimitExceededError

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def fence():
    """Default fence: 3 calls per 60 seconds."""
    return RateFence(window_seconds=60.0, max_calls=3)


@pytest.fixture()
def tiny():
    """Tiny fence for window-expiry tests: 2 calls per 0.05 seconds."""
    return RateFence(window_seconds=0.05, max_calls=2)


# ---------------------------------------------------------------------------
# check()
# ---------------------------------------------------------------------------


def test_check_true_under_limit(fence):
    assert fence.check("alice") is True


def test_check_false_at_limit(fence):
    for _ in range(3):
        fence.record("alice")
    assert fence.check("alice") is False


def test_check_false_over_limit(fence):
    # record more than max; check should still be False
    for _ in range(5):
        fence.record("alice")
    assert fence.check("alice") is False


def test_check_does_not_record(fence):
    # Calling check multiple times should not advance the counter.
    fence.check("alice")
    fence.check("alice")
    fence.check("alice")
    assert fence.remaining("alice") == 3  # still full budget


# ---------------------------------------------------------------------------
# record()
# ---------------------------------------------------------------------------


def test_record_increments_count(fence):
    fence.record("bob")
    assert fence.remaining("bob") == 2


def test_record_multiple(fence):
    fence.record("bob")
    fence.record("bob")
    assert fence.remaining("bob") == 1


def test_record_beyond_limit_does_not_raise(fence):
    # record() never raises — it blindly appends
    for _ in range(5):
        fence.record("bob")
    assert fence.remaining("bob") == 0


# ---------------------------------------------------------------------------
# check_and_record()
# ---------------------------------------------------------------------------


def test_check_and_record_returns_true_and_records(fence):
    result = fence.check_and_record("carol")
    assert result is True
    assert fence.remaining("carol") == 2


def test_check_and_record_returns_false_at_limit(fence):
    for _ in range(3):
        fence.check_and_record("carol")
    result = fence.check_and_record("carol")
    assert result is False


def test_check_and_record_does_not_record_when_false(fence):
    for _ in range(3):
        fence.check_and_record("carol")
    fence.check_and_record("carol")  # over limit — should not record
    # remaining stays 0
    assert fence.remaining("carol") == 0


# ---------------------------------------------------------------------------
# remaining()
# ---------------------------------------------------------------------------


def test_remaining_full_budget(fence):
    assert fence.remaining("dave") == 3


def test_remaining_decrements(fence):
    fence.record("dave")
    assert fence.remaining("dave") == 2


def test_remaining_zero_at_limit(fence):
    for _ in range(3):
        fence.record("dave")
    assert fence.remaining("dave") == 0


# ---------------------------------------------------------------------------
# reset_at()
# ---------------------------------------------------------------------------


def test_reset_at_zero_when_no_calls(fence):
    assert fence.reset_at("eve") == 0.0


def test_reset_at_future_when_calls_recorded(fence):
    before = time.time()
    fence.record("eve")
    ra = fence.reset_at("eve")
    assert ra > before
    # Should be approximately now + window (60s)
    assert ra == pytest.approx(before + 60.0, abs=1.0)


# ---------------------------------------------------------------------------
# enforced() decorator
# ---------------------------------------------------------------------------


def test_enforced_passes_through_under_limit():
    fence = RateFence(window_seconds=60.0, max_calls=5)
    results = []

    @fence.enforced(lambda *a, **kw: kw["user_id"])
    def handle(user_id, value):
        results.append(value)
        return value

    handle(user_id="frank", value=42)
    assert results == [42]


def test_enforced_raises_when_over_limit():
    fence = RateFence(window_seconds=60.0, max_calls=2)

    @fence.enforced(lambda *a, **kw: kw["user_id"])
    def handle(user_id):
        pass

    handle(user_id="grace")
    handle(user_id="grace")
    with pytest.raises(RateLimitExceededError):
        handle(user_id="grace")


def test_enforced_key_fn_receives_correct_args():
    fence = RateFence(window_seconds=60.0, max_calls=5)
    seen_keys: list[str] = []

    def key_fn(*args, **kwargs):
        key = kwargs.get("tenant_id", args[0] if args else "unknown")
        seen_keys.append(key)
        return key

    @fence.enforced(key_fn)
    def work(tenant_id):
        pass

    work(tenant_id="tenant-A")
    work(tenant_id="tenant-B")
    assert seen_keys == ["tenant-A", "tenant-B"]


# ---------------------------------------------------------------------------
# clear()
# ---------------------------------------------------------------------------


def test_clear_key_removes_only_that_key(fence):
    fence.record("henry")
    fence.record("iris")
    fence.clear("henry")
    assert fence.remaining("henry") == 3  # reset
    assert fence.remaining("iris") == 2   # untouched


def test_clear_all_removes_all_keys(fence):
    fence.record("jack")
    fence.record("kate")
    fence.clear()
    assert fence.remaining("jack") == 3
    assert fence.remaining("kate") == 3


# ---------------------------------------------------------------------------
# keys()
# ---------------------------------------------------------------------------


def test_keys_returns_copy():
    fence = RateFence()
    fence.record("alpha")
    fence.record("beta")
    k = fence.keys()
    assert set(k) == {"alpha", "beta"}
    # Mutating the returned list must not affect internal state
    k.clear()
    assert len(fence.keys()) == 2


# ---------------------------------------------------------------------------
# Thread safety
# ---------------------------------------------------------------------------


def test_thread_safety_check_and_record():
    """20 threads competing for the same key; total recorded <= max_calls."""
    fence = RateFence(window_seconds=60.0, max_calls=5)
    successes = []
    lock = threading.Lock()

    def worker():
        ok = fence.check_and_record("shared")
        with lock:
            successes.append(ok)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sum(successes) <= 5
    assert sum(successes) == 5  # exactly max_calls succeed when window is fresh


# ---------------------------------------------------------------------------
# RateLimitExceededError attributes
# ---------------------------------------------------------------------------


def test_rate_limit_exceeded_error_attributes():
    err = RateLimitExceededError(key="mykey", limit=10, window_seconds=30.0)
    assert err.key == "mykey"
    assert err.limit == 10
    assert err.window_seconds == 30.0
    assert "mykey" in str(err)
    assert "10" in str(err)
    assert "30.0" in str(err)


# ---------------------------------------------------------------------------
# Window expiry
# ---------------------------------------------------------------------------


def test_window_expiry_old_calls_do_not_count(tiny):
    """Calls recorded before the window should not count against the limit."""
    tiny.record("zara")
    tiny.record("zara")
    assert tiny.remaining("zara") == 0

    # Wait for the window to pass
    time.sleep(0.07)

    # Old calls have expired — budget is fresh again
    assert tiny.remaining("zara") == 2
    assert tiny.check_and_record("zara") is True


def test_window_expiry_reset_at_becomes_zero_after_expiry(tiny):
    tiny.record("zara")
    time.sleep(0.07)
    # After expiry, prune clears the deque
    assert tiny.reset_at("zara") == 0.0


# ---------------------------------------------------------------------------
# Extra coverage
# ---------------------------------------------------------------------------


def test_independent_keys_do_not_share_budget(fence):
    """Each key has its own independent sliding window."""
    for _ in range(3):
        fence.record("x")
    # "x" is exhausted but "y" is untouched
    assert fence.check("x") is False
    assert fence.check("y") is True


def test_enforced_does_not_swallow_function_return():
    fence = RateFence(window_seconds=60.0, max_calls=5)

    @fence.enforced(lambda *a, **kw: "key")
    def add(a, b):
        return a + b

    assert add(2, 3) == 5


def test_clear_nonexistent_key_is_noop(fence):
    """clear() on a key that was never recorded must not raise."""
    fence.clear("no-such-key")  # should not raise
    assert fence.remaining("no-such-key") == 3
