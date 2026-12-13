"""Offline concurrency, SQLite and transport checks. No application or listener."""

from __future__ import annotations

import asyncio
import inspect
import sqlite3
import threading
import time
import unittest
from contextlib import closing
from unittest.mock import patch

import runtime_support as runtime


async def wait_until(predicate):
    async with asyncio.timeout(2):
        while not predicate():
            await asyncio.sleep(0.005)


def lookup(term: str = "AD") -> dict[str, str]:
    """Return a short synthetic answer."""
    return {"text": term}


class RuntimeTests(unittest.TestCase):
    def test_signature_and_repeated_loops(self):
        tool = runtime.async_tool(lookup)
        self.assertTrue(inspect.iscoroutinefunction(tool))
        self.assertEqual(inspect.signature(tool, eval_str=True), inspect.signature(lookup, eval_str=True))
        self.assertEqual((tool.__name__, tool.__doc__), (lookup.__name__, lookup.__doc__))
        for _ in range(2):
            self.assertEqual(asyncio.run(tool()), lookup())

    def test_sqlite_budget_direct_call(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            with patch.object(runtime, "QUERY_SECONDS", 0):
                runtime.install_sqlite_timeout(conn)
            with self.assertRaises(sqlite3.OperationalError) as caught:
                conn.execute("WITH RECURSIVE n(i) AS (VALUES(0) UNION ALL SELECT i+1 "
                             "FROM n WHERE i<50000) SELECT sum(i) FROM n")
            self.assertEqual(caught.exception.sqlite_errorcode, sqlite3.SQLITE_INTERRUPT)


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_slow_query_leaves_fast_worker_and_event_loop_available(self):
        gate, entered = threading.Event(), threading.Event()

        def slow():
            entered.set()
            return gate.wait(3)

        task = asyncio.create_task(runtime.async_tool(slow)())
        try:
            await wait_until(entered.is_set)
            self.assertEqual(await asyncio.wait_for(runtime.async_tool(lookup)(), 1), lookup())
            self.assertFalse(task.done())
        finally:
            gate.set()
            self.assertTrue(await task)

    async def test_burst_bounds_concurrency(self):
        active = peak = 0
        guard = threading.Lock()

        def read(i):
            nonlocal active, peak
            with guard:
                active += 1
                peak = max(active, peak)
            time.sleep(0.01)
            with guard:
                active -= 1
            return i

        read_async = runtime.async_tool(read)
        values = list(range(40))
        self.assertEqual(await asyncio.gather(*(read_async(i) for i in values)), values)
        self.assertGreater(peak, 1)
        self.assertLessEqual(peak, runtime.MAX_WORKERS)

    async def test_cancellation_keeps_slots_until_worker_exit(self):
        gate = threading.Event()
        entries = [threading.Event() for _ in range(runtime.MAX_WORKERS)]

        def wait(entry):
            entry.set()
            return gate.wait(3)

        tasks = [asyncio.create_task(runtime.async_tool(wait)(e)) for e in entries]
        try:
            await wait_until(lambda: all(e.is_set() for e in entries))
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            with patch.object(runtime, "QUEUE_SECONDS", 0.02), self.assertRaisesRegex(TimeoutError, "busy"):
                await runtime.async_tool(lookup)()
        finally:
            gate.set()
        self.assertEqual(await runtime.async_tool(lookup)(), lookup())

    async def test_timeout_interrupts_active_sqlite(self):
        exited = threading.Event()

        def slow_sql():
            with closing(sqlite3.connect(":memory:")) as conn:
                runtime.install_sqlite_timeout(conn)
                try:
                    conn.execute("WITH RECURSIVE n(i) AS (VALUES(0) UNION ALL SELECT i+1 "
                                 "FROM n WHERE i<100000000) SELECT sum(i) FROM n")
                except sqlite3.OperationalError as exc:
                    if exc.sqlite_errorcode == sqlite3.SQLITE_INTERRUPT:
                        exited.set()
                    raise

        with patch.object(runtime, "QUERY_SECONDS", 0.1), self.assertRaises(TimeoutError):
            await runtime.async_tool(slow_sql)()
        await wait_until(exited.is_set)
        self.assertEqual(await runtime.async_tool(lookup)(), lookup())

    async def test_failure_logs_class_only(self):
        def fail(secret):
            raise ValueError(secret)

        with self.assertLogs("adfall.runtime", level="INFO") as logs, self.assertRaises(ValueError):
            await runtime.async_tool(fail)("PRIVATE")
        self.assertIn("error=ValueError", logs.output[-1])
        self.assertNotIn("PRIVATE", str(logs.output))


class MiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def test_stateful_dispatch_uses_current_request_scope(self):
        requests = []

        async def app(scope, receive, send):
            requests.append(scope)
            if len(requests) == 1:
                # The tool can be invoked in a longer-lived session's context.
                await runtime.RequestLogMiddleware(app)({"type": "http"}, None, None)
                await runtime.async_tool(lookup, request_scope=lambda: requests[1])()

        with self.assertLogs("adfall.runtime", level="INFO") as logs:
            await runtime.RequestLogMiddleware(app)({"type": "http"}, None, None)
        ids = [scope["adfall.request"].id for scope in requests]
        self.assertNotEqual(*ids)
        self.assertIn(f"tool_start request_id={ids[1]}", str(logs.output))

    async def test_trace_and_utf8_size_without_content(self):
        sent = []

        async def send(msg):
            sent.append(msg)

        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200})
            await runtime.async_tool(lookup)("Ö")
            await send({"type": "http.response.body", "body": b"PRIVATE", "more_body": True})
            await send({"type": "http.response.body", "body": b"!"})

        with self.assertLogs("adfall.runtime", level="INFO") as logs:
            await runtime.RequestLogMiddleware(app)({"type": "http", "path": "/PRIVATE"}, None, send)
        trace = dict(sent[0]["headers"])[b"x-request-id"].decode()
        self.assertEqual(len(trace), 32)
        self.assertTrue(all(f"request_id={trace}" in line for line in logs.output))
        self.assertIn("result_bytes=13", str(logs.output))
        self.assertIn("sent_bytes=8 chunks=2 complete=True", logs.output[-1])
        self.assertNotIn("PRIVATE", str(logs.output))
        self.assertNotIn("Ö", str(logs.output))

    async def test_disconnect_before_final_chunk(self):
        async def receive():
            return {"type": "http.disconnect"}

        async def send(msg):
            pass

        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200})
            await send({"type": "http.response.body", "body": b"ab", "more_body": True})
            await receive()
            with self.assertRaises(InterruptedError):
                await runtime.async_tool(lookup)()

        with self.assertLogs("adfall.runtime", level="INFO") as logs:
            await runtime.RequestLogMiddleware(app)({"type": "http"}, receive, send)
        self.assertIn("sent_bytes=2 chunks=1 complete=False disconnected=True", logs.output[-1])
        self.assertEqual(await runtime.async_tool(lookup)(), lookup())

    async def test_failed_send_is_not_counted(self):
        async def send(msg):
            raise BrokenPipeError("PRIVATE")

        async def app(scope, receive, send):
            await send({"type": "http.response.body", "body": b"PRIVATE"})

        with self.assertLogs("adfall.runtime", level="INFO") as logs, self.assertRaises(BrokenPipeError):
            await runtime.RequestLogMiddleware(app)({"type": "http"}, None, send)
        self.assertIn("sent_bytes=0 chunks=0 complete=False disconnected=True error=BrokenPipeError", logs.output[-1])
        self.assertNotIn("PRIVATE", str(logs.output))

    async def test_non_http_passthrough(self):
        async def app(scope, receive, send):
            self.assertEqual(scope, {"type": "lifespan"})

        with self.assertNoLogs("adfall.runtime", level="INFO"):
            await runtime.RequestLogMiddleware(app)({"type": "lifespan"}, None, None)


if __name__ == "__main__":
    unittest.main()
