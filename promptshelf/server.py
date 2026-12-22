"""HTTP layer for PromptShelf v2 (stdlib only).

Serves the static UI and a small JSON API. Binds to 127.0.0.1 only.
Root directory: $PROMPTSHELF_ROOT or the repository root (parent of this package).
"""
from __future__ import annotations

import json
import mimetypes
import os
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .store import Store

STATIC_DIR = Path(__file__).with_name("static")


def _root() -> Path:
    env = os.environ.get("PROMPTSHELF_ROOT")
    return Path(env).expanduser().resolve() if env else Path(__file__).resolve().parents[1]


def make_handler(store: Store):
    class Handler(BaseHTTPRequestHandler):
        server_version = "PromptShelf/2.0"

        def log_message(self, fmt, *args):
            pass

        def _send(self, status: int, body: bytes, ctype: str = "application/json"):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload):
            self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"))

        def _error(self, status: int, message: str):
            self._json(status, {"error": message})

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise ValueError("Invalid JSON body")
            return data if isinstance(data, dict) else {"_value": data}

        def _parts(self):
            parsed = urlparse(self.path)
            return parsed.path.rstrip("/") or "/", parse_qs(parsed.query)

        def do_GET(self):
            try:
                self._get()
            except FileNotFoundError:
                self._error(404, "Not found")
            except ValueError as exc:
                self._error(400, str(exc))
            except Exception as exc:
                self._error(500, f"Server error: {exc}")

        def do_POST(self):
            try:
                self._post()
            except FileNotFoundError:
                self._error(404, "Prompt not found")
            except ValueError as exc:
                self._error(400, str(exc))
            except Exception as exc:
                self._error(500, f"Server error: {exc}")

        def do_PUT(self):
            try:
                self._put()
            except FileNotFoundError:
                self._error(404, "Prompt not found")
            except ValueError as exc:
                self._error(400, str(exc))
            except Exception as exc:
                self._error(500, f"Server error: {exc}")

        def do_DELETE(self):
            try:
                self._delete()
            except FileNotFoundError:
                self._error(404, "Prompt not found")
            except ValueError as exc:
                self._error(400, str(exc))
            except Exception as exc:
                self._error(500, f"Server error: {exc}")

        def _serve_file(self, path: Path):
            if not path.is_file() or STATIC_DIR.resolve() not in path.resolve().parents:
                self._error(404, "Not found")
                return
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self._send(200, path.read_bytes(), ctype)

        def _get(self):
            path, query = self._parts()
            if path == "/":
                self._serve_file(STATIC_DIR / "index.html")
                return
            if path.startswith("/static/"):
                self._serve_file(STATIC_DIR / unquote(path[len("/static/"):]))
                return
            if path == "/api/health":
                self._json(200, {"ok": True, "version": "2.0.0"})
                return
            if path == "/api/collections":
                self._json(200, {"collections": store.collections()})
                return
            if path == "/api/tags":
                self._json(200, {"tags": store.load_tags()})
                return
            if path == "/api/stats":
                self._json(200, store.stats())
                return
            if path == "/api/config":
                self._json(200, store.load_config())
                return
            if path == "/api/prompts":
                items = store.list_prompts(query=query.get("q", [""])[0], collection=query.get("collection", ["all"])[0], tag=query.get("tag", [""])[0], favorites_only=query.get("favorites", [""])[0] in ("1", "true"), sort=query.get("sort", ["newest"])[0])
                self._json(200, {"prompts": items})
                return
            parts = [unquote(p) for p in path.split("/") if p]
            if len(parts) == 4 and parts[:2] == ["api", "prompts"]:
                if parts[3] == "export":
                    rec = store.get_prompt(parts[1], parts[2])
                    payload = {k: rec[k] for k in ("title", "positive", "negative", "notes", "tags", "steps", "sampler", "cfg", "seed", "size", "favorite", "kind", "created_at", "updated_at")}
                    data = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Disposition", f'Attachment; filename="{Path(parts[2]).stem}.json"')
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self._json(200, store.get_prompt(parts[1], parts[2]))
                return
            self._error(404, "Not found")

        def _post(self):
            path, _ = self._parts()
            if path == "/api/prompts":
                body = self._body()
                self._json(201, store.create_prompt(body.get("collection", "Default"), body))
                return
            if path == "/api/collections":
                body = self._body()
                self._json(201, store.create_collection(body.get("name", ""), body.get("kind", "custom")))
                return
            if path == "/api/scan":
                body = self._body()
                self._json(200, {"collections": store.scan_model_folder(body.get("path", ""), body.get("kind", "custom"))})
                return
            if path == "/api/import":
                body = self._body()
                self._json(201, {"imported": store.import_prompts(body.get("collection", "Default"), body.get("prompts"))})
                return
            parts = [unquote(p) for p in path.split("/") if p]
            if len(parts) == 5 and parts[:2] == ["api", "prompts"] and parts[3] in ("duplicate", "favorite"):
                if parts[3] == "duplicate":
                    self._json(201, store.duplicate_prompt(parts[1], parts[2]))
                else:
                    self._json(200, store.set_favorite(parts[1], parts[2], self._body().get("favorite", True)))
                return
            self._error(404, "Not found")

        def _put(self):
            path, _ = self._parts()
            parts = [unquote(p) for p in path.split("/") if p]
            if path == "/api/config":
                self._json(200, store.save_config(self._body()))
                return
            if len(parts) == 4 and parts[:2] == ["api", "prompts"]:
                self._json(200, store.update_prompt(parts[1], parts[2], self._body()))
                return
            self._error(404, "Not found")

        def _delete(self):
            path, _ = self._parts()
            parts = [unquote(p) for p in path.split("/") if p]
            if len(parts) == 4 and parts[:2] == ["api", "prompts"]:
                store.delete_prompt(parts[1], parts[2])
                self._json(200, {"deleted": True})
                return
            self._error(404, "Not found")

    return Handler


def serve(port: int = 8765, open_browser: bool = True, root: str | None = None) -> None:
    store = Store(Path(root).expanduser().resolve() if root else _root())
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(store))
    url = f"http://127.0.0.1:{port}/"
    print(f"PromptShelf v2 running at {url}")
    print(f"Data: {store.root}")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('Stopping PromptShelf.')
