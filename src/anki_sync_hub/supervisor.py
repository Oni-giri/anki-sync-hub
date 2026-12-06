from __future__ import annotations

import logging
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from .config import Settings
from .db import Database

LOGGER = logging.getLogger(__name__)
SYNC_USER_ENV = re.compile(r"^SYNC_USER\d+$")
HEARTBEAT_INTERVAL_SECONDS = 20.0
HEALTHY_SYNC_STATES = frozenset({"waiting-for-user", "starting", "reloading", "running"})


def probe_http_health(port: int, timeout: float = 3.0) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=timeout) as resp:
            return resp.status == 200
    except OSError:
        return False


def check_sync_health(
    settings: Settings,
    database: Database,
    *,
    max_age_seconds: int = 60,
    timeout: float = 3.0,
) -> bool:
    if not settings.database_path.exists():
        return False
    try:
        state_entry = database.runtime_state("sync_service")
    except Exception:
        return False
    if state_entry is None:
        return False
    state, updated_at = state_entry
    if state not in HEALTHY_SYNC_STATES:
        return False
    if int(time.time()) - updated_at > max_age_seconds:
        return False
    if state == "running":
        return probe_http_health(settings.sync_port, timeout=timeout)
    return True


class SyncSupervisor:
    def __init__(self, settings: Settings, database: Database):
        self.settings = settings
        self.database = database
        self.child: subprocess.Popen[bytes] | None = None
        self.stopping = False
        self.generation = -1
        self._last_state: str | None = None
        self._last_state_written: float = 0.0

    def run(self) -> int:
        signal.signal(signal.SIGTERM, self._handle_stop)
        signal.signal(signal.SIGINT, self._handle_stop)
        self.settings.ensure_directories()
        self.database.migrate()
        backoff = 1

        while not self.stopping:
            generation = self.database.credential_generation()
            credentials = self.database.enabled_sync_credentials()

            if not credentials:
                self._stop_child()
                self._record_state("waiting-for-user")
                self.generation = generation
                self._pause(2)
                continue

            if self.child is not None and generation != self.generation:
                LOGGER.info("Sync credentials changed; reloading the sync service")
                self._record_state("reloading", force=True)
                self._stop_child()

            if self.child is None:
                self.child = self._start_child(credentials)
                self.generation = generation
                self._record_state("starting", force=True)
                if self._wait_for_child_ready():
                    self._record_state("running", force=True)
                    backoff = 1
                    self._pause(2)
                    continue

            exit_code = self.child.poll()
            if exit_code is None:
                if self._last_state != "running" and probe_http_health(
                    self.settings.sync_port, timeout=1.0
                ):
                    self._record_state("running", force=True)
                else:
                    self._record_state(self._last_state or "running")
                backoff = 1
                self._pause(2)
                continue

            LOGGER.error("Sync service exited with code %s", exit_code)
            self._record_state(f"error:{exit_code}", force=True)
            self.child = None
            self._pause(backoff)
            backoff = min(backoff * 2, 30)

        self._stop_child()
        self._record_state("stopped", force=True)
        return 0

    def _record_state(self, state: str, *, force: bool = False) -> None:
        now = time.monotonic()
        if (
            force
            or state != self._last_state
            or (now - self._last_state_written) >= HEARTBEAT_INTERVAL_SECONDS
        ):
            self.database.set_runtime_state("sync_service", state)
            self._last_state = state
            self._last_state_written = now

    def _wait_for_child_ready(self, timeout: float = 10.0) -> bool:
        deadline = time.monotonic() + timeout
        while not self.stopping and self.child is not None and time.monotonic() < deadline:
            if self.child.poll() is not None:
                return False
            if probe_http_health(self.settings.sync_port, timeout=0.5):
                return True
            time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))
        return False

    def _start_child(self, credentials: list[tuple[str, str]]) -> subprocess.Popen[bytes]:
        env = {key: value for key, value in os.environ.items() if not SYNC_USER_ENV.match(key)}
        env.update(
            {
                "SYNC_HOST": "0.0.0.0",
                "SYNC_PORT": str(self.settings.sync_port),
                "SYNC_BASE": str(self.settings.sync_dir),
                "PASSWORDS_HASHED": "1",
            }
        )
        for index, (username, password_hash) in enumerate(credentials, start=1):
            env[f"SYNC_USER{index}"] = f"{username}:{password_hash}"

        command = os.environ.get("ANKI_HUB_SYNC_COMMAND")
        args = command.split() if command else [sys.executable, "-m", "anki.syncserver"]
        LOGGER.info("Starting official Anki sync service for %d user(s)", len(credentials))
        return subprocess.Popen(args, env=env, cwd=Path.cwd())

    def _stop_child(self) -> None:
        if self.child is None:
            return
        if self.child.poll() is None:
            self.child.terminate()
            try:
                self.child.wait(timeout=20)
            except subprocess.TimeoutExpired:
                LOGGER.warning("Sync service did not stop gracefully; killing it")
                self.child.kill()
                self.child.wait(timeout=5)
        self.child = None

    def _handle_stop(self, _signal_number: int, _frame: object) -> None:
        self.stopping = True

    def _pause(self, seconds: int) -> None:
        deadline = time.monotonic() + seconds
        while not self.stopping and time.monotonic() < deadline:
            time.sleep(min(0.25, deadline - time.monotonic()))
