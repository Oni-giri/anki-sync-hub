"""Small helpers for the browser tests."""

from __future__ import annotations

import time


def until(page, condition: str, seconds: float = 8) -> None:
    """Wait for a JavaScript condition. Playwright's own way needs `eval`, which the hub forbids."""
    deadline = time.monotonic() + seconds
    while not page.evaluate(condition):
        assert time.monotonic() < deadline, f"Still not true: {condition}"
        page.wait_for_timeout(50)
