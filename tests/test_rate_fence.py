"""Standard-library ``unittest`` suite for agent_rate_fence.

Run with::

    python3 -m unittest discover -s tests

No third-party dependencies are required.
"""

import os
import sys
import time
import unittest

# Support running directly from a source checkout (``src/`` layout) without an
# install step, e.g. ``python3 -m unittest discover -s tests``. If the package
# is installed, the installed copy takes precedence and this is a no-op.
_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from agent_rate_fence import PerKeyRateFence, RateFence, RateLimitExceeded  # noqa: E402

# ---------------------------------------------------------------------------
# RateFence — construction / validation
# ---------------------------------------------------------------------------


class TestRateFenceConstruction(unittest.TestCase):
    def test_init_invalid_limit(self):
        with self.assertRaises(ValueError):
            RateFence(limit=0, window_seconds=60)

    def test_init_negative_limit(self):
        with self.assertRaises(ValueError):
            RateFence(limit=-1, window_seconds=60)

    def test_init_invalid_window(self):
        with self.assertRaises(ValueError):
            RateFence(limit=5, window_seconds=0)

    def test_init_negative_window(self):
        with self.assertRaises(ValueError):
            RateFence(limit=5, window_seconds=-1)

    def test_init_valid(self):
        f = RateFence(limit=5, window_seconds=60)
        self.assertEqual(f.limit, 5)
        self.assertEqual(f.window_seconds, 60)


# ---------------------------------------------------------------------------
# RateFence — acquire / check
# ---------------------------------------------------------------------------


class TestRateFenceAcquire(unittest.TestCase):
    def test_check_under_limit(self):
        f = RateFence(limit=5, window_seconds=60)
        self.assertTrue(f.check())

    def test_check_does_not_record(self):
        f = RateFence(limit=5, window_seconds=60)
        f.check()
        f.check()
        self.assertEqual(f.used(), 0)

    def test_acquire_under_limit(self):
        f = RateFence(limit=5, window_seconds=60)
        self.assertTrue(f.acquire())

    def test_acquire_at_limit_returns_false(self):
        f = RateFence(limit=3, window_seconds=60)
        self.assertTrue(f.acquire())
        self.assertTrue(f.acquire())
        self.assertTrue(f.acquire())
        self.assertFalse(f.acquire())

    def test_check_false_at_limit(self):
        f = RateFence(limit=2, window_seconds=60)
        f.acquire()
        f.acquire()
        self.assertFalse(f.check())

    def test_acquire_raise_mode(self):
        f = RateFence(limit=1, window_seconds=60)
        f.acquire()
        with self.assertRaises(RateLimitExceeded):
            f.acquire(raise_on_limit=True)

    def test_acquire_raise_mode_succeeds_under_limit(self):
        f = RateFence(limit=2, window_seconds=60)
        self.assertTrue(f.acquire(raise_on_limit=True))


# ---------------------------------------------------------------------------
# RateFence — exception payload
# ---------------------------------------------------------------------------


class TestRateLimitExceeded(unittest.TestCase):
    def test_attrs(self):
        f = RateFence(limit=1, window_seconds=60)
        f.acquire()
        with self.assertRaises(RateLimitExceeded) as ctx:
            f.acquire(raise_on_limit=True)
        exc = ctx.exception
        self.assertEqual(exc.limit, 1)
        self.assertEqual(exc.window_seconds, 60)
        self.assertGreaterEqual(exc.retry_after, 0)

    def test_message_contains_limit(self):
        exc = RateLimitExceeded(key="search", limit=3, window_seconds=60, retry_after=1.5)
        self.assertIn("search", str(exc))
        self.assertIn("3", str(exc))


# ---------------------------------------------------------------------------
# RateFence — counters
# ---------------------------------------------------------------------------


class TestRateFenceCounters(unittest.TestCase):
    def test_remaining_full(self):
        f = RateFence(limit=5, window_seconds=60)
        self.assertEqual(f.remaining(), 5)

    def test_remaining_after_calls(self):
        f = RateFence(limit=5, window_seconds=60)
        f.acquire()
        f.acquire()
        self.assertEqual(f.remaining(), 3)

    def test_remaining_never_negative(self):
        f = RateFence(limit=1, window_seconds=60)
        f.acquire()
        f.acquire(raise_on_limit=False)  # over limit, not recorded
        self.assertEqual(f.remaining(), 0)

    def test_used_after_calls(self):
        f = RateFence(limit=5, window_seconds=60)
        f.acquire()
        f.acquire()
        self.assertEqual(f.used(), 2)

    def test_retry_after_zero_when_under(self):
        f = RateFence(limit=5, window_seconds=60)
        self.assertEqual(f.retry_after(), 0.0)

    def test_retry_after_positive_when_over(self):
        f = RateFence(limit=2, window_seconds=60)
        f.acquire()
        f.acquire()
        self.assertGreater(f.retry_after(), 0)

    def test_retry_after_within_window(self):
        f = RateFence(limit=1, window_seconds=60)
        f.acquire()
        # retry_after should never exceed the window length
        self.assertLessEqual(f.retry_after(), 60)


# ---------------------------------------------------------------------------
# RateFence — reset / window expiry
# ---------------------------------------------------------------------------


class TestRateFenceLifecycle(unittest.TestCase):
    def test_reset(self):
        f = RateFence(limit=3, window_seconds=60)
        f.acquire()
        f.acquire()
        f.reset()
        self.assertEqual(f.used(), 0)
        self.assertEqual(f.remaining(), 3)

    def test_window_expiry(self):
        f = RateFence(limit=2, window_seconds=0.05)
        f.acquire()
        f.acquire()
        self.assertFalse(f.acquire())
        time.sleep(0.06)
        # Window expired — should work again
        self.assertTrue(f.acquire())

    def test_retry_after_zero_after_expiry(self):
        f = RateFence(limit=1, window_seconds=0.05)
        f.acquire()
        self.assertGreater(f.retry_after(), 0)
        time.sleep(0.06)
        self.assertEqual(f.retry_after(), 0.0)


# ---------------------------------------------------------------------------
# PerKeyRateFence
# ---------------------------------------------------------------------------


class TestPerKeyRateFence(unittest.TestCase):
    def test_acquire_under(self):
        f = PerKeyRateFence(limits={"search": (3, 60)})
        self.assertTrue(f.acquire("search"))

    def test_acquire_at_limit(self):
        f = PerKeyRateFence(limits={"search": (2, 60)})
        f.acquire("search")
        f.acquire("search")
        self.assertFalse(f.acquire("search"))

    def test_check(self):
        f = PerKeyRateFence(limits={"search": (3, 60)})
        self.assertTrue(f.check("search"))
        f.acquire("search")
        f.acquire("search")
        f.acquire("search")
        self.assertFalse(f.check("search"))

    def test_different_keys_independent(self):
        f = PerKeyRateFence(limits={"a": (1, 60), "b": (5, 60)})
        f.acquire("a")
        self.assertFalse(f.acquire("a"))
        self.assertTrue(f.acquire("b"))

    def test_default_applied(self):
        f = PerKeyRateFence(default=(2, 60))
        f.acquire("unknown_tool")
        f.acquire("unknown_tool")
        self.assertFalse(f.acquire("unknown_tool"))

    def test_explicit_limit_overrides_default(self):
        f = PerKeyRateFence(limits={"search": (1, 60)}, default=(10, 60))
        f.acquire("search")
        self.assertFalse(f.acquire("search"))  # uses explicit (1, 60)
        # a different key falls back to the default
        for _ in range(10):
            self.assertTrue(f.acquire("other"))
        self.assertFalse(f.acquire("other"))

    def test_unconstrained(self):
        f = PerKeyRateFence()  # no limits, no default
        for _ in range(100):
            self.assertTrue(f.acquire("tool"))

    def test_remaining(self):
        f = PerKeyRateFence(limits={"t": (5, 60)})
        f.acquire("t")
        self.assertEqual(f.remaining("t"), 4)

    def test_remaining_unconstrained(self):
        f = PerKeyRateFence()
        self.assertIsNone(f.remaining("t"))

    def test_used(self):
        f = PerKeyRateFence(limits={"t": (5, 60)})
        f.acquire("t")
        f.acquire("t")
        self.assertEqual(f.used("t"), 2)

    def test_used_unconstrained_is_zero(self):
        f = PerKeyRateFence()
        f.acquire("t")
        self.assertEqual(f.used("t"), 0)

    def test_retry_after_zero(self):
        f = PerKeyRateFence(limits={"t": (5, 60)})
        self.assertEqual(f.retry_after("t"), 0.0)

    def test_retry_after_positive(self):
        f = PerKeyRateFence(limits={"t": (2, 60)})
        f.acquire("t")
        f.acquire("t")
        self.assertGreater(f.retry_after("t"), 0)

    def test_retry_after_unconstrained(self):
        f = PerKeyRateFence()
        self.assertEqual(f.retry_after("t"), 0.0)

    def test_check_unconstrained_true(self):
        f = PerKeyRateFence()
        self.assertTrue(f.check("anything"))

    def test_raise_on_limit(self):
        f = PerKeyRateFence(limits={"t": (1, 60)})
        f.acquire("t")
        with self.assertRaises(RateLimitExceeded) as ctx:
            f.acquire("t", raise_on_limit=True)
        self.assertEqual(ctx.exception.key, "t")

    def test_raise_on_limit_unconstrained_never_raises(self):
        f = PerKeyRateFence()
        for _ in range(50):
            self.assertTrue(f.acquire("t", raise_on_limit=True))

    def test_reset_one(self):
        f = PerKeyRateFence(limits={"a": (1, 60), "b": (1, 60)})
        f.acquire("a")
        f.acquire("b")
        f.reset("a")
        self.assertTrue(f.check("a"))  # reset
        self.assertFalse(f.check("b"))  # still limited

    def test_reset_all(self):
        f = PerKeyRateFence(limits={"a": (1, 60), "b": (1, 60)})
        f.acquire("a")
        f.acquire("b")
        f.reset()
        self.assertTrue(f.check("a"))
        self.assertTrue(f.check("b"))

    def test_summary(self):
        f = PerKeyRateFence(limits={"search": (5, 60)})
        f.acquire("search")
        s = f.summary()
        self.assertIn("search", s)
        self.assertEqual(s["search"]["used"], 1)
        self.assertEqual(s["search"]["remaining"], 4)
        self.assertEqual(s["search"]["limit"], 5)

    def test_summary_empty_before_use(self):
        f = PerKeyRateFence(limits={"search": (5, 60)})
        self.assertEqual(f.summary(), {})

    def test_per_key_window_expiry(self):
        f = PerKeyRateFence(limits={"t": (1, 0.05)})
        self.assertTrue(f.acquire("t"))
        self.assertFalse(f.acquire("t"))
        time.sleep(0.06)
        self.assertTrue(f.acquire("t"))


if __name__ == "__main__":
    unittest.main()
