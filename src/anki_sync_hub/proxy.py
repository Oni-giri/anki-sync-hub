from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import AsyncIterator, Iterable, Mapping
from urllib.parse import urlsplit

import anyio
import httpx
from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse

from .db import Database

LOGGER = logging.getLogger(__name__)

# Longer request bodies are streamed instead of being held in memory.
MAX_BUFFERED_BODY_BYTES = 1024 * 1024

HOP_BY_HOP_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)


def _connection_nominated(headers: Iterable[tuple[str, str]]) -> set[str]:
    nominated: set[str] = set()
    for name, value in headers:
        if name.lower() == "connection":
            for item in value.split(","):
                token = item.strip().lower()
                if token:
                    nominated.add(token)
    return nominated


def _rewrite_location(value: str, upstream_base: str) -> str:
    upstream = urlsplit(upstream_base)
    location = urlsplit(value)
    if location.scheme == upstream.scheme and location.netloc.lower() == upstream.netloc.lower():
        rewritten = location.path or "/"
        if location.query:
            rewritten += f"?{location.query}"
        if location.fragment:
            rewritten += f"#{location.fragment}"
        return rewritten
    return value


def _filtered_response_headers(headers: httpx.Headers, upstream_base: str) -> list[tuple[str, str]]:
    excluded = HOP_BY_HOP_HEADERS | _connection_nominated(headers.multi_items())
    filtered: list[tuple[str, str]] = []
    for name, value in headers.multi_items():
        lowered = name.lower()
        if lowered in excluded:
            continue
        if lowered == "location":
            value = _rewrite_location(value, upstream_base)
        filtered.append((name, value))
    return filtered


async def _record_metric_safely(
    database: Database,
    route: str,
    status_code: int,
    request_bytes: int,
    response_bytes: int,
    latency_ms: int,
) -> None:
    try:
        await anyio.to_thread.run_sync(
            database.record_proxy_metric,
            route,
            status_code,
            request_bytes,
            response_bytes,
            latency_ms,
        )
    except sqlite3.Error:
        LOGGER.warning("Failed to record proxy metric for %s", route, exc_info=True)


async def proxy_sync_request(
    request: Request,
    namespace: str,
    path: str,
    client: httpx.AsyncClient,
    database: Database,
    upstream_base: str,
    *,
    service_name: str = "sync",
    trailing_slash: bool = False,
    drop_headers: frozenset[str] = frozenset(),
    add_headers: Mapping[str, str] | None = None,
) -> StreamingResponse:
    started = time.monotonic()
    route = f"/{namespace}"
    if path:
        suffix = f"/{path}"
    elif trailing_slash:
        suffix = "/"
    else:
        suffix = ""
    upstream_url = f"{upstream_base}/{namespace}{suffix}"
    if request.url.query:
        upstream_url += f"?{request.url.query}"

    request_bytes = [0]
    response_bytes = [0]

    body_stream = request.stream()

    async def read_body() -> bytes | AsyncIterator[bytes]:
        """Return a short body whole, or an iterator over a long one.

        A streamed body ends with a separate empty chunk. Anki's sync server answers without
        reading it and then resets the connection, which cuts off large responses such as
        media downloads. A whole body is sent with a Content-Length and has no such chunk.
        """
        head = bytearray()
        async for chunk in body_stream:
            request_bytes[0] += len(chunk)
            head.extend(chunk)
            if len(head) > MAX_BUFFERED_BODY_BYTES:
                return remaining_body(bytes(head))
        return bytes(head)

    async def remaining_body(head: bytes) -> AsyncIterator[bytes]:
        yield head
        async for chunk in body_stream:
            request_bytes[0] += len(chunk)
            yield chunk

    excluded_request_headers = (
        HOP_BY_HOP_HEADERS
        | {"host"}
        | drop_headers
        | _connection_nominated(request.headers.items())
    )
    headers = [
        (name, value)
        for name, value in request.headers.items()
        if name.lower() not in excluded_request_headers
    ]
    headers.extend((add_headers or {}).items())
    has_body = (
        request.method not in {"GET", "HEAD", "OPTIONS"}
        or "content-length" in request.headers
        or "transfer-encoding" in request.headers
    )
    if request.method == "DELETE" and (
        "content-length" not in request.headers and "transfer-encoding" not in request.headers
    ):
        has_body = False

    upstream_request = client.build_request(
        request.method,
        upstream_url,
        headers=headers,
        content=await read_body() if has_body else None,
    )
    try:
        upstream_response = await client.send(upstream_request, stream=True)
    except httpx.HTTPError as error:
        latency_ms = int((time.monotonic() - started) * 1000)
        await _record_metric_safely(database, route, 502, request_bytes[0], 0, latency_ms)
        raise HTTPException(
            status_code=502, detail=f"The {service_name} service is unavailable."
        ) from error

    async def outgoing_body() -> AsyncIterator[bytes]:
        try:
            async for chunk in upstream_response.aiter_raw():
                response_bytes[0] += len(chunk)
                yield chunk
        finally:
            await upstream_response.aclose()
            latency_ms = int((time.monotonic() - started) * 1000)
            await _record_metric_safely(
                database,
                route,
                upstream_response.status_code,
                request_bytes[0],
                response_bytes[0],
                latency_ms,
            )

    response = StreamingResponse(
        outgoing_body(),
        status_code=upstream_response.status_code,
    )
    for name, value in _filtered_response_headers(upstream_response.headers, upstream_base):
        response.headers.append(name, value)
    return response
