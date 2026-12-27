from __future__ import annotations

import json
from typing import Any, Iterator
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from web_app.core import config


def request(path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        f"{config.OLLAMA_BASE_URL}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="GET" if data is None else "POST",
    )
    try:
        with urlopen(request, timeout=300) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Ollama returned HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise RuntimeError(
            f"Cannot reach Ollama at {config.OLLAMA_BASE_URL}. "
            f"Start Ollama and try again. {error.reason}"
        ) from error

    if not isinstance(result, dict):
        raise RuntimeError("Ollama returned an unexpected response.")
    return result


def stream_request(
    path: str, payload: dict[str, Any]
) -> Iterator[dict[str, Any]]:
    request = Request(
        f"{config.OLLAMA_BASE_URL}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=300) as response:
            for line in response:
                if not line.strip():
                    continue
                try:
                    result = json.loads(line.decode("utf-8"))
                except json.JSONDecodeError as error:
                    raise RuntimeError(
                        "Ollama returned an invalid streaming response."
                    ) from error
                if not isinstance(result, dict):
                    raise RuntimeError("Ollama returned an unexpected response.")
                if isinstance(result.get("error"), str):
                    raise RuntimeError(result["error"])
                yield result
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Ollama returned HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise RuntimeError(
            f"Cannot reach Ollama at {config.OLLAMA_BASE_URL}. "
            f"Start Ollama and try again. {error.reason}"
        ) from error
