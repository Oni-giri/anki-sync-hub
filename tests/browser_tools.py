"""Small helpers for the browser tests."""

from __future__ import annotations

import time
from contextlib import suppress

from anki import errors as anki_errors


def until(page, condition: str, seconds: float = 8) -> None:
    """Wait for a JavaScript condition. Playwright's own way needs `eval`, which the hub forbids."""
    deadline = time.monotonic() + seconds
    while not page.evaluate(condition):
        assert time.monotonic() < deadline, f"Still not true: {condition}"
        page.wait_for_timeout(50)


def synced(site, read):
    """What another Anki client gets, once the app has nothing left to send."""
    deadline = time.monotonic() + 15
    while True:
        answer = site.contexts[-1].request.get(f"{site.address}/api/study/accounts/1/sync")
        # The sync server takes one client at a time.
        if answer.ok and answer.json()["unsent"] == 0:
            with suppress(anki_errors.SyncError):
                site.hub.sync(site.hub.phones[0])
                return read(site.hub.phones[0])
        assert time.monotonic() < deadline, "The app's changes were not sent."
        time.sleep(0.1)
