"""Bound synchronous query work and trace completion without logging user content."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar, copy_context
from dataclasses import dataclass, field
from functools import wraps
from time import monotonic
from typing import Any, Callable
from uuid import uuid4

MAX_WORKERS = 4
QUEUE_SECONDS = 2.0
QUERY_SECONDS = 10.0

_log = logging.getLogger("adfall.runtime")
_pool = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="adfall")
_slots = threading.BoundedSemaphore(MAX_WORKERS)


@dataclass
class _Request:
    id: str = field(default_factory=lambda: uuid4().hex)
    disconnected: threading.Event = field(default_factory=threading.Event)


_request: ContextVar[_Request | None] = ContextVar("adfall_request", default=None)
_stop: ContextVar[Callable[[], bool] | None] = ContextVar("adfall_stop", default=None)


def install_sqlite_timeout(conn: sqlite3.Connection) -> None:
    """All connections opened by one tool share its deadline and cancellation."""
    stop = _stop.get()
    if stop is None:
        deadline = monotonic() + QUERY_SECONDS
        conn.set_progress_handler(lambda: monotonic() >= deadline, 10_000)
    else:
        conn.set_progress_handler(stop, 10_000)


def _ms(start: float) -> int:
    return round((monotonic() - start) * 1000)


def async_tool(func, *, request_scope=None):
    """Preserve the signature used by FastMCP, including its type annotations."""
    @wraps(func)
    async def run(*args, **kwargs):
        # Stateful sessions can outlive the context of their first HTTP request.
        scope = request_scope() if request_scope else None
        req = (scope.get("adfall.request") if scope else _request.get()) or _Request()
        started = monotonic()
        cancelled = threading.Event()
        label = f"request_id={req.id} tool={func.__name__}"
        _log.info("tool_start %s", label)
        try:
            # Don't submit a backlog to the executor. A running, cancelled call
            # keeps its slot until the *worker* finishes, even across event loops.
            while True:
                if req.disconnected.is_set():
                    raise InterruptedError("Client disconnected.")
                if monotonic() - started >= QUEUE_SECONDS:
                    raise TimeoutError("Query workers busy. Retry later.")
                if _slots.acquire(blocking=False):
                    break
                await asyncio.sleep(0.01)

            run_start = monotonic()
            deadline = run_start + QUERY_SECONDS

            def work():
                _stop.set(lambda: cancelled.is_set() or req.disconnected.is_set() or monotonic() >= deadline)
                try:
                    result = func(*args, **kwargs)
                except sqlite3.OperationalError as exc:
                    if getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_INTERRUPT and monotonic() >= deadline:
                        raise TimeoutError("Query timed out.") from exc
                    raise
                size = len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode())
                return result, size

            try:
                future = _pool.submit(copy_context().run, work)
            except BaseException:
                _slots.release()
                raise
            future.add_done_callback(lambda _: _slots.release())
            _log.info("tool_run %s queue_ms=%d", label, round((run_start - started) * 1000))
            async with asyncio.timeout(QUERY_SECONDS):
                result, size = await asyncio.wrap_future(future)
            _log.info("tool_done %s run_ms=%d result_bytes=%d", label, _ms(run_start), size)
            return result
        except (asyncio.CancelledError, Exception) as exc:
            cancelled.set()
            _log.info("tool_stop %s elapsed_ms=%d error=%s", label, _ms(started), type(exc).__name__)
            raise

    return run


class RequestLogMiddleware:
    """Record ASGI sends, not an assurance the client received or parsed them."""

    def __init__(self, app: Callable[..., Any]) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        req = _Request()
        scope["adfall.request"] = req
        token = _request.set(req)
        started = monotonic()
        status = sent = chunks = 0
        complete = False
        error = "-"
        _log.info("http_start request_id=%s", req.id)

        async def receive_logged():
            message = await receive()
            if message["type"] == "http.disconnect" and not complete:
                req.disconnected.set()
            return message

        async def send_logged(message):
            nonlocal status, sent, chunks, complete
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", req.id.encode("ascii")))
                message = {**message, "headers": headers}
            try:
                await send(message)
            except OSError:
                req.disconnected.set()
                raise
            if message["type"] == "http.response.body":
                sent += len(message.get("body", b""))
                chunks += 1
                complete = not message.get("more_body", False)

        try:
            await self.app(scope, receive_logged, send_logged)
        except (asyncio.CancelledError, Exception) as exc:
            error = type(exc).__name__
            raise
        finally:
            _request.reset(token)
            _log.info(
                "http_end request_id=%s status=%d elapsed_ms=%d sent_bytes=%d chunks=%d "
                "complete=%s disconnected=%s error=%s",
                req.id, status, _ms(started), sent, chunks, complete, req.disconnected.is_set(), error,
            )
