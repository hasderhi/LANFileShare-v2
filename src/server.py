#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ipaddress
import json
import mimetypes
import os
import secrets
import socket
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit


BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
ASSETS_DIR = BASE_DIR / "assets"

DEFAULT_PORT = 8765  # 5000 is taken by AirPlay Receiver on recent macOS versions, don't ask me how I found out...
COOKIE_NAME = "lanshare_session"
TEMP_PREFIX = ".upload-"
TEMP_SUFFIX = ".part"

STATIC_ROUTES: dict[str, Path] = {
    "/": WEB_DIR / "index.html",
    "/style.css": WEB_DIR / "style.css",
    "/app.js": WEB_DIR / "app.js",
    "/assets/logo_dark.png": ASSETS_DIR / "logo_dark.png",
    "/assets/logo_light.png": ASSETS_DIR / "logo_light.png",
    "/assets/icon.png": ASSETS_DIR / "icon.png",
}

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; "
    "script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)

INVALID_NAME_CHARS = set('<>:"|?*')
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL",
                  *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def lan_addresses() -> list[str]:
    primary: str | None = None
    others: set[str] = set()

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 1))
            address = probe.getsockname()[0]
            if not address.startswith(("127.", "169.254.")):
                primary = address
    except OSError:
        pass

    try:
        for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = item[4][0]
            if not address.startswith(("127.", "169.254.")):
                others.add(address)
    except OSError:
        pass

    others.discard(primary or "")
    return ([primary] if primary else []) + sorted(others)


def is_local_client(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not ip.is_global


def sanitize_filename(name: str) -> str | None:
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join("_" if (ord(c) < 32 or c in INVALID_NAME_CHARS) else c for c in name)
    name = name.strip().rstrip(". ")
    if not name or name in {".", ".."}:
        return None
    if name.startswith(TEMP_PREFIX) and name.endswith(TEMP_SUFFIX):
        name = "_" + name
    if name.split(".", 1)[0].upper() in RESERVED_NAMES:
        name = "_" + name
    encoded = name.encode("utf-8")
    if len(encoded) > 240:
        stem, dot, ext = name.rpartition(".")
        if not dot or len(ext) > 16:
            stem, ext = name, ""
        else:
            ext = "." + ext
        while len((stem + ext).encode("utf-8")) > 240:
            stem = stem[:-1]
        name = stem + ext
    return name or None


class LANShareServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def __init__(self, address, handler, *, storage: Path, token: str, max_upload: int,
                 verbose: bool = True):
        super().__init__(address, handler)
        self.storage = storage.resolve()
        self.token = token
        self.max_upload = max_upload
        self.verbose = verbose


class RequestHandler(BaseHTTPRequestHandler):
    server: LANShareServer
    protocol_version = "HTTP/1.1"
    timeout = 60

    def handle(self) -> None:
        if not is_local_client(self.client_address[0]):
            return # drop non locals
        super().handle()

    def log_message(self, fmt: str, *args) -> None:
        if self.server.verbose:
            print(f"[{self.log_date_time_string()}] {self.address_string()} {fmt % args}")

    def _send(self, status: int, body: bytes = b"", content_type: str = "text/plain; charset=utf-8",
              extra_headers: dict[str, str] | None = None) -> None:
        headers = {"Cache-Control": "no-store", **(extra_headers or {})}
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload: dict, extra_headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8", extra_headers)

    def _reject(self, status: int, message: str) -> None:
        self.close_connection = True
        self._json(status, {"error": message}, {"Connection": "close"})

    def _token_matches(self, supplied: str) -> bool:
        return secrets.compare_digest(supplied.encode("utf-8"), self.server.token.encode("utf-8"))

    def _authorized(self, *, allow_cookie: bool = False, close: bool = False) -> bool:
        header = self.headers.get("Authorization", "")
        if header.startswith("Bearer ") and self._token_matches(header[7:]):
            return True
        if allow_cookie:
            try:
                morsel = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE_NAME)
            except CookieError:
                morsel = None
            if morsel is not None and self._token_matches(morsel.value):
                return True
        if close:
            self._reject(401, "Unauthorized")
        else:
            self._json(401, {"error": "Unauthorized"})
        return False

    def _file_path(self, name: str) -> Path | None:
        name = unquote(name)
        if not name or name in {".", ".."} or "/" in name or "\\" in name:
            return None
        if any(ord(char) < 32 for char in name):
            return None
        if name.startswith(TEMP_PREFIX) and name.endswith(TEMP_SUFFIX):
            return None
        try:
            candidate = (self.server.storage / name).resolve()
        except (OSError, ValueError):
            return None
        if candidate.parent != self.server.storage:
            return None
        return candidate

    def do_GET(self) -> None:
        route = urlsplit(self.path).path

        if route in STATIC_ROUTES:
            self._serve_static(route)
            return

        if route == "/api/files":
            if not self._authorized(allow_cookie=True):
                return
            self._list_files()
            return

        if route.startswith("/api/download/"):
            if not self._authorized(allow_cookie=True):
                return
            self._download(route[len("/api/download/"):])
            return

        self._json(404, {"error": "Not found"})

    do_HEAD = do_GET

    def _serve_static(self, route: str) -> None:
        path = STATIC_ROUTES[route]
        try:
            body = path.read_bytes()
        except OSError:
            self._json(404, {"error": "Not found"})
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        headers: dict[str, str] = {}
        if content_type.startswith("text/") or content_type.endswith("javascript"):
            content_type += "; charset=utf-8"
        if path.suffix == ".html":
            headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        if path.suffix == ".png":
            headers["Cache-Control"] = "public, max-age=3600"
        self._send(200, body, content_type, headers)

    def _list_files(self) -> None:
        files = []
        try:
            entries = list(self.server.storage.iterdir())
        except OSError:
            self._json(500, {"error": "Could not read the shared folder"})
            return
        for item in entries:
            if item.name.startswith(TEMP_PREFIX) and item.name.endswith(TEMP_SUFFIX):
                continue
            try:
                if item.is_symlink() or not item.is_file():
                    continue
                stat = item.stat()
            except OSError:
                continue
            files.append({"name": item.name, "size": stat.st_size, "modified": stat.st_mtime})
        files.sort(key=lambda entry: entry["modified"], reverse=True)
        self._json(200, {"files": files, "max_upload": self.server.max_upload})

    def _download(self, name: str) -> None:
        path = self._file_path(name)
        if path is None or path.is_symlink() or not path.is_file():
            self._json(404, {"error": "File not found"})
            return
        try:
            size = path.stat().st_size
            content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            ascii_name = path.name.encode("ascii", "replace").decode().replace('"', "_").replace("?", "_")
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(size))
            self.send_header(
                "Content-Disposition",
                f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(path.name, safe='')}",
            )
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command == "HEAD":
                return
            with path.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    self.wfile.write(chunk)
        except OSError:
            self.close_connection = True

    def do_POST(self) -> None:
        route = urlsplit(self.path).path

        if route == "/api/session":
            if not self._authorized(close=True):
                return
            self._json(200, {"ok": True}, {
                "Set-Cookie": f"{COOKIE_NAME}={self.server.token}; Path=/; HttpOnly; SameSite=Strict",
            })
            return

        if route == "/api/upload":
            self._upload()
            return

        self._reject(404, "Not found")

    def _upload(self) -> None:
        if not self._authorized(close=True):
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self._reject(411, "A valid Content-Length header is required")
            return
        if length < 0:
            self._reject(400, "Invalid content length")
            return
        if length > self.server.max_upload:
            self._reject(413, "File exceeds the upload limit")
            return

        try:
            raw_name = unquote(self.headers.get("X-Filename", ""))
        except Exception:
            raw_name = ""
        name = sanitize_filename(raw_name)
        if name is None:
            self._reject(400, "Invalid filename")
            return

        storage = self.server.storage
        temp = storage / f"{TEMP_PREFIX}{secrets.token_hex(8)}{TEMP_SUFFIX}"
        try:
            with temp.open("xb") as destination:
                remaining = length
                while remaining:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ConnectionError("Upload ended unexpectedly")
                    destination.write(chunk)
                    remaining -= len(chunk)
            final = self._place(temp, name)
        except (OSError, ConnectionError):
            self.close_connection = True
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
            self._json(400, {"error": "Upload failed or connection was interrupted"},
                       {"Connection": "close"})
            return

        if final is None:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
            self._json(500, {"error": "Could not store the file"})
            return
        self._json(201, {"name": final.name, "size": length})

    def _place(self, temp: Path, name: str) -> Path | None:
        stem, dot, ext = name.rpartition(".")
        if not dot or not stem:
            stem, ext = name, ""
        else:
            ext = "." + ext
        for index in range(1000):
            candidate_name = name if index == 0 else f"{stem} ({index}){ext}"
            candidate = self.server.storage / candidate_name
            try:
                os.link(temp, candidate)
            except FileExistsError:
                continue
            except OSError:
                if candidate.exists():
                    continue
                os.replace(temp, candidate)
                return candidate
            temp.unlink(missing_ok=True)
            return candidate
        return None

    def do_DELETE(self) -> None:
        route = urlsplit(self.path).path
        prefix = "/api/files/"
        if not route.startswith(prefix):
            self._json(404, {"error": "Not found"})
            return
        if not self._authorized():
            return
        path = self._file_path(route[len(prefix):])
        if path is None or path.is_symlink() or not path.is_file():
            self._json(404, {"error": "File not found"})
            return
        try:
            path.unlink()
        except OSError:
            self._json(500, {"error": "Could not delete file"})
            return
        self._json(200, {"deleted": path.name})


def create_server(host: str = "0.0.0.0", port: int = DEFAULT_PORT,
                  directory: Path | str | None = None,
                  max_upload_mb: int = 2048, verbose: bool = True) -> tuple[LANShareServer, str]:
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535")
    if max_upload_mb < 1:
        raise ValueError("Maximum upload size must be at least 1 MiB")

    storage = Path(directory or (Path.home() / "LANFileShare")).expanduser().resolve()
    storage.mkdir(parents=True, exist_ok=True)
    if not storage.is_dir():
        raise ValueError("Storage path is not a directory")

    for leftover in storage.glob(f"{TEMP_PREFIX}*{TEMP_SUFFIX}"):
        try:
            leftover.unlink()
        except OSError:
            pass

    token = secrets.token_urlsafe(32)
    server = LANShareServer(
        (host, port), RequestHandler, storage=storage, token=token,
        max_upload=max_upload_mb * 1024 * 1024, verbose=verbose,
    )
    return server, token


def main() -> None:
    parser = argparse.ArgumentParser(description="Simple LAN file-sharing server")
    parser.add_argument("--host", default="0.0.0.0", help="Listening interface (default: all interfaces)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--directory", type=Path, default=Path.home() / "LANFileShare")
    parser.add_argument("--max-upload-mb", type=int, default=2048)
    args = parser.parse_args()

    try:
        server, token = create_server(args.host, args.port, args.directory, args.max_upload_mb)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    print("\nLANFileShare server started")
    print(f"Storage: {server.storage}")
    print(f"Listening: {args.host}:{args.port}")
    print(f"Upload limit: {args.max_upload_mb} MiB")
    addresses = lan_addresses()
    if addresses:
        for address in addresses:
            print(f"Open: http://{address}:{args.port}/#token={token}")
    else:
        print(f"Open locally: http://127.0.0.1:{args.port}/#token={token}")
    print("\nPress Ctrl+C to stop.\n")

    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nStopping server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
