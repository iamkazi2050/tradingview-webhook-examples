"""Receives TradingView alerts, checks them and prints the order. It does not trade.

Run:  WEBHOOK_SECRET=... python receiver.py [port] [host]
TRADINGVIEW_ONLY=1 also refuses every address that is not TradingView's. Leave it off behind a proxy."""
import hmac
import json
import os
import queue
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SENDERS = {"52.89.214.238", "34.212.75.30", "54.218.53.128", "52.32.178.7"}  # TradingView's help page, 23 December 2026
MAX_BODY = 4096  # bytes, an alert needs about 200
TYPES = ("buy", "sell", "buyclose", "sellclose")
NUMBERS = ("price", "sl", "tp", "sl_points", "tp_points")


def handle(order):
    """Your code goes here. TradingView already has its answer, so this may take its time."""
    print("order", json.dumps(order), flush=True)


class Refused(Exception):
    """Refused(status, reason)"""


def no_constant(name):
    raise ValueError(name + " is not JSON")  # Python would read NaN and Infinity as numbers


def read_alert(body, secret):
    """Returns the order in this message or raises Refused. The secret is checked before anything else is used."""
    try:
        msg = json.loads(body, parse_constant=no_constant)
    except (ValueError, RecursionError):
        raise Refused(400, "this is not valid JSON")
    given = msg.get("secret") if isinstance(msg, dict) else None
    if not isinstance(given, str) or not hmac.compare_digest(given.encode("utf-8", "replace"), secret.encode()):
        raise Refused(401, "wrong secret")
    order = {}
    for name in ("key", "type", "symbol", "id" if "id" in msg else "time"):
        if not isinstance(msg.get(name), str) or not 0 < len(msg[name]) <= 64:
            raise Refused(400, name + " is missing or is not a short text")
        order[name] = msg[name]
    if order["type"] not in TYPES:
        raise Refused(400, "type must be one of " + ", ".join(TYPES))
    for name in NUMBERS:
        if name in msg:
            value = msg[name]
            if isinstance(value, str) and re.fullmatch(r"\d+(\.\d+)?", value, re.A):
                value = float(value)  # a number may stand in quotes, because placeholders often do
            if type(value) not in (int, float) or not 0 < value < 1e12:
                raise Refused(400, name + " is not a positive number")
            order[name] = value
    return order


class Memory:
    """The accepted alerts, one per line in a file, so that a restart does not forget them."""

    def __init__(self, path):
        self.path, self.lock, self.seen = path, threading.Lock(), set()
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.seen = set(f.read().split("\n"))

    def is_new(self, order):
        mark = json.dumps([order["key"], order["type"], order["symbol"], order.get("id") or order["time"]])
        with self.lock:
            if mark in self.seen:
                return False
            with open(self.path, "a", encoding="utf-8") as f:  # saved first: what cannot be saved is not traded
                f.write(mark + "\n")
                f.flush()
                os.fsync(f.fileno())
            self.seen.add(mark)
            return True


class Hook(BaseHTTPRequestHandler):
    timeout = 5  # seconds that a silent sender may keep the line open

    def do_POST(self):
        s = self.server
        try:
            if s.only_tradingview and self.client_address[0] not in SENDERS:
                raise Refused(403, "this is not one of TradingView's addresses")
            try:
                size = int(self.headers["Content-Length"])
            except (TypeError, ValueError):
                size = -1
            if not 0 <= size <= MAX_BODY:
                raise Refused(413, "the message is too long or gives no length")
            order = read_alert(self.rfile.read(size), s.secret)
            if s.memory.is_new(order):
                s.jobs.put(order)
                self.answer(200, "accepted")
            else:
                self.answer(200, "seen before, ignored")
        except Refused as r:
            self.answer(*r.args)

    def answer(self, status, text):
        self.send_response(status)
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text.encode())
        self.log_message("%s", text)


def serve(port, host="127.0.0.1", secret="", only_tradingview=False, memory="seen_alerts.txt", work=handle):
    server = ThreadingHTTPServer((host, port), Hook)
    server.secret, server.only_tradingview, server.memory, server.jobs = secret, only_tradingview, Memory(memory), queue.Queue()

    def worker():
        while True:
            order = server.jobs.get()
            try:
                work(order)
            except Exception as e:  # one failed order must not stop the next one
                print("failed", json.dumps(order), repr(e), file=sys.stderr, flush=True)

    threading.Thread(target=worker, daemon=True).start()
    return server


if __name__ == "__main__":
    key = os.environ.get("WEBHOOK_SECRET", "")
    if len(key) < 16:
        sys.exit("Set WEBHOOK_SECRET to a random text of 16 characters or more.")
    where = sys.argv[1:3] + ["8080", "127.0.0.1"][len(sys.argv) - 1:]
    try:
        serve(int(where[0]), where[1], key, os.environ.get("TRADINGVIEW_ONLY") == "1").serve_forever()
    except KeyboardInterrupt:
        pass
