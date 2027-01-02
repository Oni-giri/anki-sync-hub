"""Small helpers for the browser tests."""

from __future__ import annotations

import time


def until(page, condition: str, seconds: float = 8) -> None:
    """Wait for a JavaScript condition. Playwright's own way needs `eval`, which the hub forbids."""
    deadline = time.monotonic() + seconds
    while not page.evaluate(condition):
        assert time.monotonic() < deadline, f"Still not true: {condition}"
        page.wait_for_timeout(50)


def reviews(hub) -> list[list[int]]:
    """What a second Anki client gets: the rating and the time of every answer, oldest first."""
    from test_study_review import App

    phone = hub.phones[0]
    for service in hub.services:
        App(hub, service).post("sync")
    hub.sync(phone)
    return phone.db.all("SELECT ease, time FROM revlog ORDER BY id")
