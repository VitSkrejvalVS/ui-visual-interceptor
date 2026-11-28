#!/usr/bin/env python3
"""UI Interceptor v3.2 — Local visual context copy review server.

Python standard library only. Loopback-only binding, strict CSP, Origin/Host/CSRF
validation, safe local asset serving, and lazy on-demand layout generation.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

from copytool import load, safe, save
from direct import DIRECT_MODES, edit, undo
from preview.cache import CacheStore
from preview.design_tokens import DEFAULT_TOKENS
from preview.extractor import ASSET_DIR_HINTS, PreviewExtractor
from preview.html_replica import list_replicas, load_replica, save_replica
from preview.schema import SAFE_ASSET_EXTS, validate_screen_layout
from screens import build_screen_tree

WEB_DIR = Path(__file__).resolve().parent / "web"

ALLOWED_STATIC_FILES = {
    "/editor.css": ("editor.css", "text/css"),
    "/preview.css": ("preview.css", "text/css"),
    "/components.js": ("components.js", "application/javascript"),
    "/preview.js": ("preview.js", "application/javascript"),
    "/editor.js": ("editor.js", "application/javascript"),
}

MAX_POST_BYTES = 5_000_000
MAX_ASSET_BYTES = 10_000_000


def _is_loopback_host(host_header: Optional[str], port: int) -> bool:
    if not host_header:
        return True
    h = host_header.strip().lower()
    allowed = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}", "127.0.0.1", "localhost"}
    return h in allowed


def _is_allowed_origin(origin_header: Optional[str], port: int) -> bool:
    if not origin_header:
        return True
    o = origin_header.strip().lower()
    allowed = {f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"http://[::1]:{port}"}
    return o in allowed


def _is_permitted_asset_path(root: Path, rel: str) -> Optional[Path]:
    """Verify rel is a safe local image inside a permitted asset directory within root."""
    try:
        p = safe(root, rel)
    except ValueError:
        return None
    if not p.is_file():
        return None
    if p.suffix.lower() not in SAFE_ASSET_EXTS:
        return None
    rel_parts = [part.lower() for part in p.relative_to(root).parts[:-1]]
    if rel_parts and not any(
        part in ASSET_DIR_HINTS or part.endswith(".xcassets") or part.endswith(".imageset")
        for part in rel_parts
    ):
        return None
    try:
        if p.stat().st_size > MAX_ASSET_BYTES:
            return None
    except OSError:
        return None
    return p


class EditorApp:
    """Thread-safe server state container (testable without global side effects)."""

    def __init__(self, catalog_path: Path, root: Path):
        self.root = root.resolve()
        self.catalog_path = catalog_path.resolve()
        self.review = self.catalog_path.parent
        self.queue_path = self.catalog_path.with_name("changes.json")
        self.catalog = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        self.items = {x["id"]: x for x in self.catalog}
        if len(self.items) != len(self.catalog):
            raise ValueError("Duplicate IDs in catalog")
        self.lock = Lock()
        self.token = secrets.token_urlsafe(24)
        self.cache = CacheStore(self.review)
        self.extractor = PreviewExtractor(self.root, self.review)

    def read_queue(self) -> list:
        return json.loads(self.queue_path.read_text(encoding="utf-8")) if self.queue_path.exists() else []

    def load_tokens(self) -> Dict[str, Any]:
        tok = load(self.review / "design-tokens.json", None)
        return tok if isinstance(tok, dict) else DEFAULT_TOKENS

    def state(self) -> Dict[str, Any]:
        history = load(self.review / "history.json", [])
        undoable = sorted({h["id"] for h in history if not h.get("undone")})
        report = load(self.review / "preview-report.json", {})
        layouts_doc = load(self.review / "layouts.json", {"screens": []})
        screen_tree = build_screen_tree(self.catalog, layouts_doc.get("screens") or [])
        return {
            "catalog": self.catalog,
            "changes": self.read_queue(),
            "undoable": undoable,
            "screenTree": screen_tree,
            "tokens": self.load_tokens(),
            "previewReport": report,
            "replicas": list_replicas(self.review),
        }

    def get_layout(self, screen_id: str) -> Dict[str, Any]:
        try:
            screen_layout = self.extractor.get_screen_layout(screen_id, self.catalog)
            replica = load_replica(self.review, screen_id)
            if replica is None and screen_layout and screen_layout.get("id") and screen_layout["id"] != screen_id:
                replica = load_replica(self.review, screen_layout["id"])
            return {"ok": True, "screen": screen_layout, "replica": replica}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "screen": None, "replica": None}


def make_handler(app: EditorApp, port_box: list):
    """Create a request handler bound to `app`."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            # Keep stdout/stderr clean for scripted usage
            pass

        def _send_security_headers(self, *, is_svg: bool = False) -> None:
            if is_svg:
                self.send_header("Content-Security-Policy", "sandbox; default-src 'none'; img-src 'self' data:")
            else:
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
                )
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")

        def respond(self, status: int, body: Any, kind: str = "application/json", *, is_bytes: bool = False, is_svg: bool = False) -> None:
            if is_bytes:
                payload = body
                ctype = kind
            else:
                if not isinstance(body, str):
                    body = json.dumps(body, ensure_ascii=False)
                payload = body.encode("utf-8")
                ctype = f"{kind}; charset=utf-8"
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            self._send_security_headers(is_svg=is_svg)
            self.end_headers()
            self.wfile.write(payload)

        def _check_host(self) -> bool:
            port = port_box[0]
            if not _is_loopback_host(self.headers.get("Host"), port):
                self.respond(403, "Forbidden host", "text/plain")
                return False
            return True

        def do_GET(self) -> None:
            if not self._check_host():
                return
            parsed = urlparse(self.path)
            route = parsed.path

            if route == "/":
                html = (WEB_DIR / "editor.html").read_text(encoding="utf-8")
                html = html.replace("__TOKEN__", app.token)
                self.respond(200, html, "text/html")
                return

            if route in ALLOWED_STATIC_FILES:
                fname, mime = ALLOWED_STATIC_FILES[route]
                content = (WEB_DIR / fname).read_text(encoding="utf-8")
                self.respond(200, content, mime)
                return

            if route == "/catalog":
                with app.lock:
                    self.respond(200, app.state())
                return

            if route == "/layout":
                qs = parse_qs(parsed.query)
                screen_id = (qs.get("screen") or [""])[0].strip()
                if not screen_id or len(screen_id) > 160:
                    self.respond(400, {"ok": False, "error": "Missing or invalid screen parameter"})
                    return
                with app.lock:
                    self.respond(200, app.get_layout(screen_id))
                return

            if route == "/replica":
                qs = parse_qs(parsed.query)
                screen_id = (qs.get("screen") or [""])[0].strip()
                if not screen_id or len(screen_id) > 160:
                    self.respond(400, {"ok": False, "error": "Missing or invalid screen parameter"})
                    return
                with app.lock:
                    rep = load_replica(app.review, screen_id)
                    if rep is None:
                        self.respond(404, {"ok": False, "error": "Replica not found"})
                    else:
                        self.respond(200, {"ok": True, "replica": rep})
                return

            if route == "/asset":
                qs = parse_qs(parsed.query)
                rel = (qs.get("path") or [""])[0].strip()
                p = _is_permitted_asset_path(app.root, rel)
                if p is None:
                    self.respond(404, "Asset not found or denied", "text/plain")
                    return
                mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                try:
                    data = p.read_bytes()
                except OSError:
                    self.respond(404, "Asset unreadable", "text/plain")
                    return
                self.respond(200, data, mime, is_bytes=True, is_svg=(p.suffix.lower() == ".svg"))
                return

            self.respond(404, "Not found", "text/plain")

        def do_POST(self) -> None:
            if not self._check_host():
                return
            port = port_box[0]
            if not _is_allowed_origin(self.headers.get("Origin"), port):
                self.respond(403, "Cross-origin request denied", "text/plain")
                return
            if self.headers.get("X-Review-Token") != app.token:
                self.respond(403, "Forbidden", "text/plain")
                return

            parsed = urlparse(self.path)
            route = parsed.path
            if route not in ("/changes", "/undo", "/layout/manual", "/replica"):
                self.respond(404, "Not found", "text/plain")
                return

            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= MAX_POST_BYTES:
                    raise ValueError("Invalid payload size")
                payload = json.loads(self.rfile.read(size).decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                self.respond(400, str(exc), "text/plain")
                return

            try:
                with app.lock:
                    if route == "/undo":
                        if not isinstance(payload, dict) or not isinstance(payload.get("id"), str):
                            raise ValueError("Invalid undo payload")
                        undo(app.root, app.review, app.items, payload["id"])
                        save(app.catalog_path, app.catalog)
                        self.respond(200, app.state())
                        return

                    if route == "/replica":
                        if not isinstance(payload, dict) or not isinstance(payload.get("screenId"), str) or not isinstance(payload.get("html"), str):
                            raise ValueError("Invalid replica payload")
                        saved = save_replica(app.review, payload["screenId"], payload["html"])
                        self.respond(200, {"ok": True, "replica": saved})
                        return

                    if route == "/layout/manual":
                        clean, errs = validate_screen_layout(payload)
                        if clean is None:
                            raise ValueError("; ".join(errs) or "Invalid layout definition")
                        app.cache.save_manual_layout(clean["id"], clean)
                        self.respond(200, {"ok": True, "screen": clean, "warnings": errs})
                        return

                    if not isinstance(payload, list):
                        raise ValueError("Edits payload must be a list")
                    current = {x["id"]: x for x in app.read_queue()}
                    success = []
                    errors = []
                    for e in payload:
                        try:
                            if not isinstance(e, dict):
                                raise ValueError("Invalid edit entry")
                            x = app.items[e["id"]]
                            if e.get("original") != x["text"] or not isinstance(e.get("text"), str):
                                raise ValueError("Stale or invalid edit")
                            if x.get("mode") in DIRECT_MODES:
                                edit(app.root, app.review, x, e["text"])
                                current.pop(x["id"], None)
                            elif e["text"] == x["text"]:
                                current.pop(x["id"], None)
                            else:
                                current[x["id"]] = {"id": x["id"], "original": x["text"], "text": e["text"]}
                            success.append(x["id"])
                        except (ValueError, KeyError, TypeError, OSError) as exc:
                            errors.append(f"{e.get('id') if isinstance(e, dict) else 'unknown'}: {exc}")

                    save(app.catalog_path, app.catalog)
                    save(app.queue_path, list(current.values()))
                    self.respond(200, {**app.state(), "success": success, "errors": errors})
            except (ValueError, KeyError, TypeError, OSError) as exc:
                self.respond(400, str(exc), "text/plain")

    return Handler


def create_server(catalog_path: Path, root: Path, host: str = "127.0.0.1", port: int = 0):
    """Instantiate a configured ThreadingHTTPServer and EditorApp."""
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Refusing to bind outside loopback interface")
    app = EditorApp(catalog_path, root)
    port_box = [port]
    server = ThreadingHTTPServer((host, port), make_handler(app, port_box))
    port_box[0] = server.server_port
    return server, app


def main() -> None:
    parser = argparse.ArgumentParser(description="UI Interceptor v3.2 Local Review Editor")
    parser.add_argument("catalog", help="Path to generated catalog.json")
    parser.add_argument("--root", required=True, help="Path to target application project root")
    parser.add_argument("--host", default="127.0.0.1", help="Loopback bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=0, help="Port number (default: 0 for auto)")
    args = parser.parse_args()

    server, _ = create_server(Path(args.catalog), Path(args.root), host=args.host, port=args.port)
    print(f"UI Interceptor v3.2: http://{args.host}:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
