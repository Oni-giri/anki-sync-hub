from __future__ import annotations

import argparse
import logging
import re
from urllib.parse import unquote

import uvicorn

from .config import Settings
from .db import Database
from .supervisor import SyncSupervisor, check_sync_health, probe_http_health

# Study addresses can hold the front of a new card, a search, or a file name. The log keeps the
# account and the kind of request, and drops the rest.
_STUDY_ADDRESS = re.compile(
    r"((?:https?://[^/]+)?/(?:api|internal)/study(?:/accounts(?:/\d+(?:/[a-z]+)?)?)?)(?=[/?]|$)"
)


class HideStudyContent(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(self._shorten(value) for value in record.args)
        return True

    @staticmethod
    def _shorten(value: object) -> object:
        # The router decodes an address before it matches, so this has to do the same.
        address = unquote(str(value))
        match = _STUDY_ADDRESS.match(address)
        if match is None:
            return value
        return match[1] if match[1] == address else f"{match[1]}…"


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    # Both write the address of every request.
    for name in ("uvicorn.access", "httpx"):
        logging.getLogger(name).addFilter(HideStudyContent())


def main() -> int:
    parser = argparse.ArgumentParser(prog="anki-sync-hub")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("web", help="run the browser control plane and gateway")
    subparsers.add_parser("sync-supervisor", help="run the official sync service supervisor")
    subparsers.add_parser("mcp", help="run the authenticated MCP service")
    hc = subparsers.add_parser("healthcheck", help="check health of a service")
    hc.add_argument("service", choices=("web", "sync", "mcp"))
    args = parser.parse_args()

    configure_logging()
    settings = Settings.from_env()

    if args.command == "healthcheck":
        if args.service == "web":
            return 0 if probe_http_health(settings.listen_port) else 1
        if args.service == "mcp":
            return 0 if probe_http_health(settings.mcp_port) else 1
        database = Database(settings.database_path)
        return 0 if check_sync_health(settings, database) else 1

    if args.command == "web":
        from .main import create_app

        uvicorn.run(
            create_app(settings),
            host=settings.listen_host,
            port=settings.listen_port,
            proxy_headers=True,
            forwarded_allow_ips="*",
        )
        return 0

    if args.command == "mcp":
        from .mcp_server import create_mcp_app

        uvicorn.run(
            create_mcp_app(settings),
            host=settings.listen_host,
            port=settings.mcp_port,
            proxy_headers=False,
        )
        return 0

    database = Database(settings.database_path)
    return SyncSupervisor(settings, database).run()


if __name__ == "__main__":
    raise SystemExit(main())
