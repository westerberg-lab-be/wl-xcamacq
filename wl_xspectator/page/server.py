"""The page program's HTTP server: GET only, on the standard library. `docs/contracts/page-server.md` is the contract.

A browser never slows the program or another browser: each has its own thread and a bounded queue, and what feeds the
store only ever appends to a queue.
"""

from __future__ import annotations

import json
import re
import socket
import socketserver
import sys
import threading
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import parse_qsl

from wl_xspectator.message import SLOTS
from wl_xspectator.page import Settings
from wl_xspectator.page.store import Store
from wl_xspectator.pagemsg import PageTable, pack_step, pack_table

QUEUE_MAX = 256  # events a browser may be behind: about 2 s at 20 steps and 100 pictures a second
KEEPALIVE_S = 5.0  # an idle /live is written to this often, so that a browser that left is found
SOCKET_TIMEOUT_S = 10.0  # a connection that takes nothing, or asks nothing, this long is closed
REFUSE_S = 0.2  # how long a connection past the most is given to say its request, so that it hears the refusal
BODY_MAX = 65536  # what comes with a request is read up to this, and thrown away

_PICTURE = re.compile(rf"/picture/([0-{SLOTS - 1}])/([0-9]{{1,16}})\.jpg")
_HOST = re.compile(r"(\[[0-9A-Fa-f:.]+\]|[^\[\]:@/\s]+)(:[0-9]+)?")
_LAB_US = re.compile(r"[0-9]{1,16}")
_LENGTH = re.compile(r"[0-9]{1,16}")

_NO_ROOM = b"too many connections\n"
_REFUSAL = (b"HTTP/1.1 503 Service Unavailable\r\nContent-Type: text/plain\r\nContent-Length: %d\r\nVary: Origin\r\n"
            b"Cache-Control: no-store\r\nConnection: close\r\n\r\n%s" % (len(_NO_ROOM), _NO_ROOM))


class Browser:
    """One /live stream's queue. `put` never blocks; `drop` is called once if the browser is too far behind."""

    def __init__(self, drop: Callable[[], None]):
        self._drop = drop
        self._queue: deque[tuple[str, bytes]] = deque()
        self._ready = threading.Condition()
        self._closed = False

    def put(self, kind: str, data: bytes) -> None:
        with self._ready:
            if self._closed:
                return
            if len(self._queue) >= QUEUE_MAX:
                # Picture notices go first: a newer picture is on its way. Rows are never left out of a stream.
                self._queue = deque(item for item in self._queue if item[0] != "picture")
                if len(self._queue) >= QUEUE_MAX:
                    if kind != "picture":
                        self._close()
                        self._drop()
                    return
            self._queue.append((kind, data))
            self._ready.notify()

    def take(self, timeout: float) -> tuple | None:
        """The oldest event; () when none came in `timeout`; None once closed."""
        with self._ready:
            if not self._queue and not self._closed:
                self._ready.wait(timeout)
            if self._closed:
                return None
            return self._queue.popleft() if self._queue else ()

    def _close(self) -> None:
        self._closed = True
        self._queue.clear()
        self._ready.notify()

    def close(self) -> None:
        with self._ready:
            self._close()


def _json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")


class PageServer(ThreadingHTTPServer):
    """Serves `store` on `settings.bind`. Run `serve_forever()`; `stop()` from another thread ends it."""

    daemon_threads = True

    def __init__(self, settings: Settings, store: Store):
        self.settings, self.store = settings, store
        self._browsers: set[Browser] = set()
        self._serving = False
        self._count = threading.Lock()
        self._connections = 0
        super().__init__((settings.bind, settings.port), _Handler)
        store.listen(self._publish)

    def server_bind(self) -> None:
        # HTTPServer's own also looks the address's name up, which this program has no use for.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def process_request(self, request, client_address) -> None:
        with self._count:
            room = self._connections < self.settings.most_connections
            self._connections += room
        if not room:
            self._refuse(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:  # no thread was started
            self._give_back()
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._give_back()

    def _give_back(self) -> None:
        with self._count:
            self._connections -= 1

    def _refuse(self, request: socket.socket) -> None:
        """On the accepting thread, so that a refusal costs no thread. What was asked is read first: closing on unread
        bytes can lose the answer."""
        try:
            request.settimeout(REFUSE_S)
            try:
                request.recv(BODY_MAX)
            except TimeoutError:
                pass
            request.sendall(_REFUSAL)
        except OSError:
            pass  # it left
        self.shutdown_request(request)

    def serve_forever(self, poll_interval: float = 0.5) -> None:
        self._serving = True
        try:
            super().serve_forever(poll_interval)
        finally:
            self._serving = False

    def stop(self) -> None:
        with self.store.lock:
            for browser in self._browsers:
                browser.close()
        if self._serving:  # shutdown() waits for ever on a server that is not serving
            self.shutdown()
        self.server_close()

    def handle_error(self, request, client_address) -> None:
        if not isinstance(sys.exc_info()[1], OSError):  # a browser that left is not a fault
            super().handle_error(request, client_address)

    # ---- What is sent ---------------------------------------------------------------------------------------------

    def table_body(self, table: PageTable | None) -> bytes:
        signals = []
        for signal in table.signals if table else ():
            label = self.settings.signals.get(signal.name)
            signals.append({"name": signal.name, "label": label.label if label else signal.name,
                            "group": label.group if label else None})
        return _json({
            "table": json.loads(pack_table(table)) if table else None, "signals": signals,
            "gap_s": self.settings.gap_s, "live_after_s": self.settings.live_after_s,
            "display_floor": self.settings.display_floor, "keep_s": self.settings.keep_s,
        })

    def _publish(self, kind: str, what) -> None:
        """The store's listener, called under its lock: appends to queues and returns."""
        if not self._browsers:
            return
        data = (what if kind == "step" else self.table_body(what) if kind == "table" else _json(what.notice()))
        for browser in self._browsers:
            browser.put(kind, data)

    def join(self, browser: Browser) -> None:
        with self.store.lock:  # so the table sent first cannot be older than a change sent after it
            self._browsers.add(browser)
            table = self.store.table()
            if table is not None:
                browser.put("table", self.table_body(table))

    def leave(self, browser: Browser) -> None:
        with self.store.lock:
            self._browsers.discard(browser)

    def browsers(self) -> int:
        with self.store.lock:
            return len(self._browsers)


class _Handler(BaseHTTPRequestHandler):
    server: PageServer
    protocol_version = "HTTP/1.1"
    timeout = SOCKET_TIMEOUT_S
    server_version = "wl-xspectator"
    sys_version = ""

    def log_message(self, format, *args) -> None:
        pass  # a hundred pictures a second are not worth a line each

    def __getattr__(self, name: str):
        if name.startswith("do_"):  # every method but GET, known or not
            return self._not_get
        raise AttributeError(name)

    def _allowed_host(self) -> bool:
        hosts = self.headers.get_all("Host", [])
        match = _HOST.fullmatch(hosts[0].strip()) if len(hosts) == 1 else None
        return bool(match) and match[1].lower() in self.server.settings.host_names

    def _cors(self) -> None:
        origin = self.headers.get("Origin")
        if origin in self.server.settings.allow_origins:
            self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")

    def _send(self, status: HTTPStatus, body: bytes = b"", content: str = "application/json", **headers) -> None:
        self.send_response(status)
        self._cors()
        for name, value in headers.items():
            self.send_header(name, value)
        if body:
            self.send_header("Content-Type", content)
        self.send_header("Content-Length", str(len(body)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _throw_away(self) -> None:
        """Reads what came with the request: closing on unread bytes can lose the answer."""
        length = self.headers.get("Content-Length", "")
        if _LENGTH.fullmatch(length):
            self.rfile.read(min(int(length), BODY_MAX))

    def _not_get(self) -> None:
        self._throw_away()
        self.close_connection = True
        if not self._allowed_host():
            self._send(HTTPStatus.MISDIRECTED_REQUEST)
        else:
            self._send(HTTPStatus.METHOD_NOT_ALLOWED, Allow="GET")

    def do_GET(self) -> None:
        # A GET has nothing to bring. What comes with one is never read as the next request: the connection ends here.
        carries = "Content-Length" in self.headers or "Transfer-Encoding" in self.headers
        self.close_connection = self.close_connection or carries
        self._answer()
        if carries:
            self._throw_away()

    def _answer(self) -> None:
        if not self._allowed_host():
            self.close_connection = True
            self._send(HTTPStatus.MISDIRECTED_REQUEST)
            return
        path, _, query = self.path.partition("?")
        store = self.server.store
        if path == "/table":
            self._send(HTTPStatus.OK, self.server.table_body(store.table()))
        elif path == "/steps":
            self._send(HTTPStatus.OK, b"[" + b",".join(map(pack_step, store.steps(0))) + b"]")
        elif path == "/live":
            self._live()
        elif path == "/past":
            self._past(query)
        elif (match := _PICTURE.fullmatch(path)) and (jpeg := store.picture(int(match[1]), int(match[2]))):
            self._send(HTTPStatus.OK, jpeg, "image/jpeg")
        else:
            self._send(HTTPStatus.NOT_FOUND)

    def _past(self, query: str) -> None:
        asked = parse_qsl(query, keep_blank_values=True)
        if len(asked) != 1 or asked[0][0] != "lab_us" or not _LAB_US.fullmatch(asked[0][1]):
            self._send(HTTPStatus.BAD_REQUEST)
            return
        kept = self.server.store.past(int(asked[0][1]))
        self._send(HTTPStatus.OK, _json([k.notice() if k else None for k in kept]))

    def _live(self) -> None:
        connection = self.connection

        def drop() -> None:
            try:
                connection.shutdown(socket.SHUT_RDWR)  # wakes this stream's thread if it is stuck writing
            except OSError:
                pass

        browser = Browser(drop)
        self.close_connection = True
        # Joined before the headers go: a page that sees the stream open and then asks for /steps misses nothing.
        self.server.join(browser)
        try:
            self.send_response(HTTPStatus.OK)
            self._cors()
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            while (event := browser.take(KEEPALIVE_S)) is not None:
                self.wfile.write(b"event: %s\ndata: %s\n\n" % (event[0].encode(), event[1]) if event else b":\n\n")
        except OSError:
            pass  # the browser left, or takes nothing
        finally:
            self.server.leave(browser)
