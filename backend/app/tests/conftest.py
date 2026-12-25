"""Pytest fixtures ensuring SlowAPI in-memory rate-limit counters reset cleanly between test cases."""

import pytest

from app.core.rate_limit import limiter


@pytest.fixture(autouse=True)
def _reset_rate_limiter_between_tests():
    limiter.reset()
    yield
    limiter.reset()
