from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from anki.collection import Collection


@pytest.fixture
def hub(tmp_path: Path):
    from study_hub import Hub

    hub = Hub(tmp_path)
    try:
        yield hub
    finally:
        hub.close()


@pytest.fixture
def app(hub):
    from study_hub import App

    return lambda: App(hub)


@pytest.fixture(autouse=True)
def no_uploads_and_same_timezone(monkeypatch):
    """Fail on any upload by the study app, and leave the time zone as it was."""
    full_sync = Collection.full_upload_or_download
    zone = os.environ.get("TZ")

    def checked(self, **kwargs):
        assert "/study/" not in self.path or kwargs["upload"] is False
        return full_sync(self, **kwargs)

    monkeypatch.setattr(Collection, "full_upload_or_download", checked)
    yield
    if os.environ.get("TZ") != zone:
        os.environ.pop("TZ", None)
        if zone is not None:
            os.environ["TZ"] = zone
        time.tzset()
        time.sleep(1.1)
