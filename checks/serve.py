"""Loopback-only offline review. No provider or repository access."""
import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
import signal
import sqlite3
from tempfile import TemporaryDirectory

from model import (EXAMPLES, PLANS, attempt, canonical, content, defaults,
                   digest, fields, plan, require, verify, workspace)

FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css")}


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "Duplicate field.")
    return dict(pairs)


def parse(data):
    return json.loads(data, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, "Invalid number."))


class Ledger:
    def __init__(self, folder):
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = folder / "workflow.sqlite"
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS applied (key TEXT PRIMARY KEY, receipt TEXT NOT NULL)")

    def current(self, key, request=None):
        blobs = workspace(key)
        token = digest(canonical(key))
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT receipt FROM applied WHERE key=?", (token,)).fetchone()
            saved = None
            if row:
                saved = verify(parse(row[0]))
                require(saved["status"] == "APPLIED" and saved["workspace"] == key,
                        "Invalid saved state. Inspect the local copy.")
            if request is None:
                return {"workspace": key, "saved": saved,
                        "current": saved["after"] if saved else content(blobs, key["initial"])}
            receipt = attempt(key, saved["request"] if saved else None, request)
            if receipt["status"] == "APPLIED":
                db.execute("INSERT INTO applied VALUES (?,?)", (token, canonical(receipt)))
            return receipt

    def action(self, body):
        require(type(body) is dict)
        op = body.get("op")
        if op == "plan":
            fields(body, ("op", "case", "inputs"))
            return plan(body["case"], body["inputs"])
        if op == "start":
            fields(body, ("op", "case", "initial"))
            return self.current({"case": body["case"], "initial": body["initial"],
                                 "copy": secrets.token_hex(8)})
        if op == "submit":
            fields(body, ("op", "workspace", "request"))
            require(body["request"] is not None)
            return self.current(body["workspace"], body["request"])
        if op == "open":
            fields(body, ("op", "file"))
            require(type(body["file"]) is str)
            result = verify(parse(body["file"]))
            if result["kind"] == "plan":
                return result
            # Reopening is read-only. Never initialize a new history from an import.
            state = self.current(result["workspace"])
            return {"receipt": result, "state": state}
        raise ValueError("Unknown action.")


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, *args):
        pass

    def send(self, status, obj, mime="application/json"):
        data = obj if isinstance(obj, bytes) else canonical(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(data)

    def local(self, writing=False):
        host = f"127.0.0.1:{self.server.server_port}"
        origins = self.headers.get_all("Origin", [])
        return (self.headers.get_all("Host") == [host] and
                (origins == ["http://" + host] or (not writing and not origins)))

    def do_GET(self):
        if not self.local():
            return self.send(403, {"error": "Open the printed local URL."})
        if self.path == "/examples":
            return self.send(200, {"examples": EXAMPLES, "persistent": self.server.persistent,
                                   "plans": {k: defaults(v) for k, v in PLANS.items()}})
        if self.path not in FILES:
            return self.send(404, {"error": "Unknown route."})
        filename, mime = FILES[self.path]
        self.send(200, Path(__file__).with_name(filename).read_bytes(), mime)

    def do_POST(self):
        if not self.local(True):
            return self.send(403, {"error": "Use the printed local URL."})
        if self.path != "/action":
            return self.send(404, {"error": "Unknown route."})
        if self.headers.get_all("Content-Type") != ["application/json"]:
            return self.send(415, {"error": "Use application/json."})
        sizes = self.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in self.headers or len(sizes) != 1 or
                len(sizes[0]) > 6 or not sizes[0].isascii() or not sizes[0].isdigit()
                or not 0 < int(sizes[0]) <= 262144):
            return self.send(413, {"error": "Use a file below 256 KiB."})
        try:
            data = self.rfile.read(int(sizes[0]))
            require(len(data) == int(sizes[0]))
            result = self.server.ledger.action(parse(data.decode("utf-8")))
        except (RecursionError, UnicodeError, json.JSONDecodeError):
            return self.send(400, {"error": "Check that the JSON file is complete and uses UTF-8."})
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        except sqlite3.Error:
            return self.send(409, {"error": "Cannot verify the local database. Check the state directory."})
        self.send(200, result)


def create(port, folder):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.persistent = True
    server.ledger = Ledger(folder)
    return server


def stop(*_):
    raise KeyboardInterrupt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--state", type=Path, help="Dedicated folder to keep applied receipts across restarts")
    args = parser.parse_args()
    os.umask(0o077)
    signal.signal(signal.SIGTERM, stop)
    with TemporaryDirectory() as temp, create(args.port, args.state or Path(temp)) as http:
        http.persistent = args.state is not None
        print(f"http://127.0.0.1:{http.server_port}/", flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
