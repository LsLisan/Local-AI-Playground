from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
import uuid

from web_app.core import config


_API_KEY_LOCK = threading.Lock()


def _read_key_hash() -> str | None:
    if not config.API_KEY_FILE.exists():
        return None
    try:
        payload = json.loads(config.API_KEY_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise RuntimeError("Saved local API key data is invalid.") from error
    key_hash = payload.get("key_hash") if isinstance(payload, dict) else None
    if not isinstance(key_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", key_hash):
        raise RuntimeError("Saved local API key data is invalid.")
    return key_hash


def is_configured() -> bool:
    with _API_KEY_LOCK:
        return _read_key_hash() is not None


def generate() -> str:
    key = f"las_{secrets.token_urlsafe(32)}"
    key_hash = hashlib.sha256(key.encode("utf-8")).hexdigest()
    with _API_KEY_LOCK:
        config.API_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = config.API_KEY_FILE.with_name(
            f".{config.API_KEY_FILE.name}.{uuid.uuid4().hex}.tmp"
        )
        try:
            temporary_path.write_text(
                json.dumps({"key_hash": key_hash}) + "\n", encoding="utf-8"
            )
            temporary_path.replace(config.API_KEY_FILE)
        finally:
            if temporary_path.exists():
                temporary_path.unlink()
    return key


def revoke() -> None:
    with _API_KEY_LOCK:
        if config.API_KEY_FILE.exists():
            config.API_KEY_FILE.unlink()


def matches(key: str) -> bool:
    if not key:
        return False
    with _API_KEY_LOCK:
        key_hash = _read_key_hash()
    if key_hash is None:
        return False
    candidate_hash = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return hmac.compare_digest(candidate_hash, key_hash)
