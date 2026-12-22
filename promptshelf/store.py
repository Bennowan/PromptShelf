"""Data layer for PromptShelf v2.

Storage layout (unchanged from v1, so existing libraries keep working):
    model_sessions/<collection>/<timestamp>.json
    tags.json   (global list of known tags)
    config.json (model/lora paths, theme, plugins)

Old v1 files used ``positive_prompt``/``negative_prompt`` and sometimes
``positive``/``negative`` without generation parameters. Both spellings are
read; files are written in the canonical schema.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path

MODEL_EXTS = {".ckpt", ".safetensors", ".dduf", ".pt"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ts_name() -> str:
    return datetime.now().strftime("%Y.%m.%d_%H-%M-%S")


def sanitize_collection(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._\- ]+", "_", str(name or "")).strip(" .")
    cleaned = re.sub(r"\s+", "_", cleaned).strip("_")
    if cleaned in ("", ".", ".."):
        raise ValueError("Invalid collection name")
    return cleaned[:80]


def parse_tags(value) -> list[str]:
    if isinstance(value, list):
        raw = value
    elif isinstance(value, str):
        raw = re.split(r"[,\n]", value)
    else:
        raw = []
    tags, seen = [], set()
    for item in raw:
        tag = str(item).strip().strip("#")
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            tags.append(tag)
    return tags


def _to_int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _to_float(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def normalize_record(raw: dict, collection: str, filename: str) -> dict:
    stem = Path(filename).stem
    return {
        "id": stem,
        "filename": filename,
        "collection": collection,
        "title": str(raw.get("title") or "").strip(),
        "positive": str(raw.get("positive", raw.get("positive_prompt", "")) or ""),
        "negative": str(raw.get("negative", raw.get("negative_prompt", "")) or ""),
        "notes": str(raw.get("notes") or ""),
        "tags": parse_tags(raw.get("tags", [])),
        "steps": _to_int(raw.get("steps")),
        "sampler": str(raw.get("sampler") or ""),
        "cfg": _to_float(raw.get("cfg")),
        "seed": _to_int(raw.get("seed")),
        "size": str(raw.get("size") or ""),
        "favorite": bool(raw.get("favorite", False)),
        "kind": str(raw.get("kind") or "custom"),
        "created_at": str(raw.get("created_at") or ""),
        "updated_at": str(raw.get("updated_at") or ""),
    }


class Store:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.sessions_dir = self.root / "model_sessions"
        self.tags_file = self.root / "tags.json"
        self.config_file = self.root / "config.json"
        self._lock = threading.RLock()
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

    def load_config(self) -> dict:
        try:
            data = json.loads(self.config_file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {"plugins": [], "model_path": "", "lora_path": "", "theme": "system", **data}
        except (OSError, ValueError):
            pass
        return {"plugins": [], "model_path": "", "lora_path": "", "theme": "system"}

    def save_config(self, patch: dict) -> dict:
        with self._lock:
            config = self.load_config()
            config.update(patch or {})
            self._atomic_write(self.config_file, json.dumps(config, indent=2, ensure_ascii=False))
            return config

    def load_tags(self) -> list[str]:
        try:
            data = json.loads(self.tags_file.read_text(encoding="utf-8"))
            return parse_tags(data) if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _register_tags(self, tags: list[str]) -> None:
        known = self.load_tags()
        seen = {t.lower() for t in known}
        for tag in tags:
            if tag.lower() not in seen:
                known.append(tag)
                seen.add(tag.lower())
        self._atomic_write(self.tags_file, json.dumps(sorted(known, key=str.lower), indent=2, ensure_ascii=False))

    def collections(self) -> list[dict]:
        out = []
        if not self.sessions_dir.is_dir():
            return out
        for path in sorted(self.sessions_dir.iterdir(), key=lambda p: p.name.lower()):
            if path.is_dir():
                count = sum(1 for f in path.iterdir() if f.suffix.lower() == ".json" and f.is_file())
                out.append({"name": path.name, "count": count})
        return out

    def create_collection(self, name: str, kind: str = "custom") -> dict:
        safe = sanitize_collection(name)
        path = self.sessions_dir / safe
        path.mkdir(parents=True, exist_ok=True)
        return {"name": safe, "kind": kind if kind in ("base", "lora", "custom") else "custom", "count": 0}

    def scan_model_folder(self, folder: str, kind: str = "custom") -> list[str]:
        path = Path(folder)
        if not path.is_dir():
            raise ValueError(f"Folder not found: {folder}")
        created = []
        for entry in sorted(path.iterdir(), key=lambda p: p.name.lower()):
            if entry.is_file() and entry.suffix.lower() in MODEL_EXTS:
                name = sanitize_collection(entry.stem)
                (self.sessions_dir / name).mkdir(parents=True, exist_ok=True)
                created.append(name)
        return created

    def _path(self, collection: str, filename: str) -> Path:
        safe = sanitize_collection(collection)
        if Path(filename).name != filename or not filename.lower().endswith(".json"):
            raise ValueError("Invalid filename")
        return self.sessions_dir / safe / filename

    def _read_file(self, path: Path, collection: str) -> dict | None:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(raw, dict):
            return None
        return normalize_record(raw, collection, path.name)

    def list_prompts(self, query: str = "", collection: str = "all", tag: str = "", favorites_only: bool = False, sort: str = "newest") -> list[dict]:
        cols = [collection] if collection not in ("all", "") else [c["name"] for c in self.collections()]
        items: list[dict] = []
        for col in cols:
            folder = self.sessions_dir / col
            if not folder.is_dir():
                continue
            for path in folder.iterdir():
                if path.suffix.lower() != ".json" or not path.is_file():
                    continue
                rec = self._read_file(path, col)
                if rec:
                    items.append(rec)
        q = (query or "").strip().lower()
        if q:
            hay = lambda r: " ".join([r["title"], r["positive"], r["negative"], r["notes"], r["sampler"], r["size"], r["collection"], " ".join(r["tags"])]).lower()
            items = [r for r in items if q in hay(r)]
        if tag:
            items = [r for r in items if tag.lower() in {t.lower() for t in r["tags"]}]
        if favorites_only:
            items = [r for r in items if r["favorite"]]
        if sort == "oldest":
            items.sort(key=lambda r: (r["updated_at"] or r["created_at"] or r["filename"]), reverse=False)
        elif sort == "title":
            items.sort(key=lambda r: (r["title"] or r["positive"][:40] or r["id"]).lower())
        else:
            items.sort(key=lambda r: (r["updated_at"] or r["created_at"] or r["filename"]), reverse=True)
        return items

    def get_prompt(self, collection: str, filename: str) -> dict:
        rec = self._read_file(self._path(collection, filename), sanitize_collection(collection))
        if rec is None:
            raise FileNotFoundError("Prompt not found")
        return rec

    def _clean_payload(self, payload: dict, existing: dict | None = None) -> dict:
        data = {
            "title": str(payload.get("title") or "").strip(),
            "positive": str(payload.get("positive", payload.get("positive_prompt", "")) or ""),
            "negative": str(payload.get("negative", payload.get("negative_prompt", "")) or ""),
            "notes": str(payload.get("notes") or ""),
            "tags": parse_tags(payload.get("tags", [])),
            "steps": _to_int(payload.get("steps")),
            "sampler": str(payload.get("sampler") or ""),
            "cfg": _to_float(payload.get("cfg")),
            "seed": _to_int(payload.get("seed")),
            "size": str(payload.get("size") or ""),
            "favorite": bool(payload.get("favorite", existing["favorite"] if existing else False)),
            "kind": str(payload.get("kind") or (existing["kind"] if existing else "custom")),
            "created_at": str(payload.get("created_at") or (existing["created_at"] if existing else _now_iso())),
            "updated_at": _now_iso(),
        }
        if not data["positive"] and not data["title"]:
            raise ValueError("A prompt needs at least a title or a positive prompt")
        return data

    def create_prompt(self, collection: str, payload: dict) -> dict:
        with self._lock:
            safe = sanitize_collection(collection)
            (self.sessions_dir / safe).mkdir(parents=True, exist_ok=True)
            data = self._clean_payload(payload)
            stem, n = _ts_name(), 2
            filename = f"{stem}.json"
            while (self.sessions_dir / safe / filename).exists():
                filename = f"{stem}-{n}.json"
                n += 1
            self._atomic_write(self.sessions_dir / safe / filename, json.dumps(data, indent=2, ensure_ascii=False))
            self._register_tags(data["tags"])
            return normalize_record(data, safe, filename)

    def update_prompt(self, collection: str, filename: str, payload: dict) -> dict:
        with self._lock:
            old_path = self._path(collection, filename)
            existing = self.get_prompt(collection, filename)
            data = self._clean_payload(payload, existing)
            new_collection = sanitize_collection(payload.get("collection") or collection)
            new_path = self._path(new_collection, filename)
            if new_path != old_path:
                new_path.parent.mkdir(parents=True, exist_ok=True)
            self._atomic_write(new_path, json.dumps(data, indent=2, ensure_ascii=False))
            if new_path != old_path and old_path.exists():
                old_path.unlink()
            self._register_tags(data["tags"])
            return normalize_record(data, new_collection, filename)

    def delete_prompt(self, collection: str, filename: str) -> None:
        path = self._path(collection, filename)
        if not path.exists():
            raise FileNotFoundError("Prompt not found")
        with self._lock:
            path.unlink()

    def duplicate_prompt(self, collection: str, filename: str) -> dict:
        existing = self.get_prompt(collection, filename)
        payload = {k: existing[k] for k in ("title", "positive", "negative", "notes", "tags", "steps", "sampler", "cfg", "seed", "size", "favorite", "kind")}
        payload["title"] = (existing["title"] + " (copy)").strip() if existing["title"] else ""
        return self.create_prompt(collection, payload)

    def set_favorite(self, collection: str, filename: str, favorite: bool) -> dict:
        existing = self.get_prompt(collection, filename)
        payload = {k: existing[k] for k in ("title", "positive", "negative", "notes", "tags", "steps", "sampler", "cfg", "seed", "size", "kind")}
        payload["favorite"] = bool(favorite)
        return self.update_prompt(collection, filename, payload)

    def import_prompts(self, collection: str, items: list) -> int:
        if not isinstance(items, list):
            raise ValueError("Expected a JSON array of prompts")
        count = 0
        for item in items:
            if isinstance(item, dict) and (item.get("positive") or item.get("positive_prompt") or item.get("title")):
                self.create_prompt(collection, item)
                count += 1
        if not count:
            raise ValueError("No importable prompts found")
        return count

    def stats(self) -> dict:
        items = self.list_prompts()
        tag_counts: dict[str, int] = {}
        for rec in items:
            for tag in rec["tags"]:
                tag_counts[tag] = tag_counts.get(tag, 0) + 1
        top_tags = sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:10]
        return {
            "total": len(items),
            "favorites": sum(1 for r in items if r["favorite"]),
            "collections": len(self.collections()),
            "tags": len(self.load_tags()),
            "top_tags": [{"tag": t, "count": c} for t, c in top_tags],
        }

    @staticmethod
    def _atomic_write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
