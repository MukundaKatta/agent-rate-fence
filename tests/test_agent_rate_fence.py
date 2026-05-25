"""Tests for agent_rate_fence."""

from __future__ import annotations

import pytest

from agent_rate_fence import AgentRateFence, RateLimitExceeded

# ---------------------------------------------------------------------------
# Fake clock helper
# ---------------------------------------------------------------------------


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


# ---------------------------------------------------------------------------
# Constructor / repr / properties
# ---------------------------------------------------------------------------


def test_repr():
    f = AgentRateFence(max_calls=5, window_seconds=60)
    assert "max_calls=5" in repr(f)
    assert "window_seconds=60" in repr(f)


def test_max_calls_property():
    assert AgentRateFence(max_calls=10, window_seconds=1).max_calls == 10


def test_window_seconds_property():
    assert AgentRateFence(max_calls=1, window_seconds=30).window_seconds == 30


def test_invalid_max_calls():
    with pytest.raises(ValueError):
        AgentRateFence(max_calls=0, window_seconds=60)


def test_invalid_window():
    with pytest.raises(ValueError):
        AgentRateFence(max_calls=1, window_seconds=0)
    with pytest.raises(ValueError):
        AgentRateFence(max_calls=1, window_seconds=-1)


# ---------------------------------------------------------------------------
# allow — basic behaviour
# ---------------------------------------------------------------------------


def test_allow_first_call():
    clock = FakeClock()
    f = AgentRateFence(max_calls=3, window_seconds=60, clock=clock)
    assert f.allow("alice") is True


def test_allow_up_to_limit():
    clock = FakeClock()
    f = AgentRateFence(max_calls=3, window_seconds=60, clock=clock)
    assert f.allow("alice") is True
    assert f.allow("alice") is True
    assert f.allow("alice") is True


def test_allow_blocked_at_limit():
    clock = FakeClock()
    f = AgentRateFence(max_calls=3, window_seconds=60, clock=clock)
    f.allow("alice")
    f.allow("alice")
    f.allow("alice")
    assert f.allow("alice") is False


def test_allow_independent_keys():
    clock = FakeClock()
    f = AgentRateFence(max_calls=2, window_seconds=60, clock=clock)
    f.allow("alice")
    f.allow("alice")
    # alice is now blocked, but bob is independent
    assert f.allow("bob") is True


def test_allow_resets_after_window():
    clock = FakeClock()
    f = AgentRateFence(max_calls=2, window_seconds=10, clock=clock)
    f.allow("alice")
    f.allow("alice")
    assert f.allow("alice") is False
    # Advance past the window
    clock.advance(11)
    assert f.allow("alice") is True


def test_allow_sliding_window():
    clock = FakeClock()
    f = AgentRateFence(max_calls=2, window_seconds=10, clock=clock)
    clock.t = 0
    f.allow("k")  # t=0
    clock.advance(5)
    f.allow("k")  # t=5
    clock.advance(6)
    # t=11: first call (t=0) is now outside window [1, 11]
    # only t=5 is in window -> 1 used, allow another
    assert f.allow("k") is True


# ---------------------------------------------------------------------------
# require
# ---------------------------------------------------------------------------


def test_require_ok():
    clock = FakeClock()
    f = AgentRateFence(max_calls=3, window_seconds=60, clock=clock)
    f.require("alice")  # should not raise


def test_require_raises_when_throttled():
    clock = FakeClock()
    f = AgentRateFence(max_calls=1, window_seconds=60, clock=clock)
    f.allow("alice")
    with pytest.raises(RateLimitExceeded) as exc_info:
        f.require("alice")
    err = exc_info.value
    assert err.key == "alice"
    assert err.max_calls == 1
    assert err.window_seconds == 60


def test_require_records_call():
    clock = FakeClock()
    f = AgentRateFence(max_calls=3, window_seconds=60, clock=clock)
    f.require("k")
    assert f.used("k") == 1


# ---------------------------------------------------------------------------
# check (non-recording)
# ---------------------------------------------------------------------------


def test_check_true_when_allowed():
    clock = FakeClock()
    f = AgentRateFence(max_calls=3, window_seconds=60, clock=clock)
    assert f.check("k") is True


def test_check_false_when_throttled():
    clock = FakeClock()
    f = AgentRateFence(max_calls=2, window_seconds=60, clock=clock)
    f.allow("k")
    f.allow("k")
    assert f.check("k") is False


def test_check_does_not_record():
    clock = FakeClock()
    f = AgentRateFence(max_calls=3, window_seconds=60, clock=clock)
    f.check("k")
    f.check("k")
    assert f.used("k") == 0


# ---------------------------------------------------------------------------
# record
# ---------------------------------------------------------------------------


def test_record_counts():
    clock = FakeClock()
    f = AgentRateFence(max_calls=5, window_seconds=60, clock=clock)
    f.record("k")
    f.record("k")
    assert f.used("k") == 2


def test_record_affects_allow():
    clock = FakeClock()
    f = AgentRateFence(max_calls=2, window_seconds=60, clock=clock)
    f.record("k")
    f.record("k")
    assert f.allow("k") is False


# ---------------------------------------------------------------------------
# remaining / used
# ---------------------------------------------------------------------------


def test_remaining_full():
    clock = FakeClock()
    f = AgentRateFence(max_calls=5, window_seconds=60, clock=clock)
    assert f.remaining("k") == 5


def test_remaining_decrements():
    clock = FakeClock()
    f = AgentRateFence(max_calls=5, window_seconds=60, clock=clock)
    f.allow("k")
    f.allow("k")
    assert f.remaining("k") == 3


def test_remaining_zero_when_throttled():
    clock = FakeClock()
    f = AgentRateFence(max_calls=2, window_seconds=60, clock=clock)
    f.allow("k")
    f.allow("k")
    assert f.remaining("k") == 0


def test_used_starts_at_zero():
    f = AgentRateFence(max_calls=5, window_seconds=60)
    assert f.used("new_key") == 0


# ---------------------------------------------------------------------------
# reset_at
# ---------------------------------------------------------------------------


def test_reset_at_none_when_no_calls():
    f = AgentRateFence(max_calls=3, window_seconds=60)
    assert f.reset_at("k") is None


def test_reset_at_after_call():
    clock = FakeClock(start=100.0)
    f = AgentRateFence(max_calls=3, window_seconds=60, clock=clock)
    f.allow("k")
    assert f.reset_at("k") == pytest.approx(160.0)


# ---------------------------------------------------------------------------
# reset / reset_all / keys
# ---------------------------------------------------------------------------


def test_reset_clears_key():
    clock = FakeClock()
    f = AgentRateFence(max_calls=3, window_seconds=60, clock=clock)
    f.allow("k")
    f.reset("k")
    assert f.used("k") == 0


def test_reset_returns_self():
    f = AgentRateFence(max_calls=3, window_seconds=60)
    assert f.reset("k") is f


def test_reset_all():
    clock = FakeClock()
    f = AgentRateFence(max_calls=3, window_seconds=60, clock=clock)
    f.allow("a")
    f.allow("b")
    f.reset_all()
    assert f.used("a") == 0
    assert f.used("b") == 0


def test_reset_all_returns_self():
    f = AgentRateFence(max_calls=3, window_seconds=60)
    assert f.reset_all() is f


def test_keys_sorted():
    clock = FakeClock()
    f = AgentRateFence(max_calls=3, window_seconds=60, clock=clock)
    f.allow("z")
    f.allow("a")
    f.allow("m")
    assert f.keys() == ["a", "m", "z"]


def test_keys_excludes_reset_key():
    clock = FakeClock()
    f = AgentRateFence(max_calls=3, window_seconds=60, clock=clock)
    f.allow("a")
    f.allow("b")
    f.reset("b")
    assert "b" not in f.keys()
