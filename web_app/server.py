from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlsplit

from web_app.core import config
from web_app.features.agents import service as agents
from web_app.features.api_keys import service as api_keys
from web_app.features.attachments import service as attachments
from web_app.features.chat import service as chat
from web_app.features.metrics import service as metrics
from web_app.features.models import service as models


class StudioHandler(BaseHTTPRequestHandler):
    server_version = "LocalAgentWeb/1.0"

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/settings/api-key":
            self._handle_api(self._get_api_key_status)
        elif path == "/api/agents":
            self._handle_api(self._get_agents)
        elif path == "/api/skills":
            self._handle_api(self._get_skills)
        elif path == "/api/models":
            self._handle_api(self._get_models)
        elif path == "/api/models/status":
            self._handle_api(self._get_model_status)
        elif path == "/api/metrics":
            self._handle_api(self._get_metrics)
        elif path in {"/", "/index.html"}:
            self._send_file(config.STATIC_DIR / "index.html", "text/html; charset=utf-8")
        elif path.startswith("/static/"):
            self._send_static_asset(path)
        else:
            self._send_json(404, {"error": "Not found."})

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/settings/api-key":
            self._handle_api(self._generate_api_key)
        elif path == "/api/v1/chat":
            self._handle_api(self._authenticated_chat)
        elif path == "/api/chat/stream":
            self._handle_api(self._stream_chat)
        elif path == "/api/models/start":
            self._handle_api(self._start_model)
        elif path == "/api/models/stop":
            self._handle_api(self._stop_model)
        elif path == "/api/agents":
            self._handle_api(self._save_agent)
        elif path == "/api/chat":
            self._handle_api(self._chat)
        elif path == "/api/transcribe":
            self._handle_api(self._transcribe_audio)
        elif path == "/api/extract":
            self._handle_api(self._extract_document)
        else:
            self._send_json(404, {"error": "Not found."})

    def do_DELETE(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/settings/api-key":
            self._handle_api(self._revoke_api_key)
        else:
            self._send_json(404, {"error": "Not found."})

    def _handle_api(self, action: Callable[[], None]) -> None:
        try:
            action()
        except (ValueError, json.JSONDecodeError) as error:
            self._send_json(400, {"error": str(error)})
        except (OSError, RuntimeError) as error:
            self._send_json(502, {"error": str(error)})

    def _local_origin_is_allowed(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        parsed_origin = urlsplit(origin)
        bound_port = self.server.server_address[1]
        return (
            parsed_origin.scheme == "http"
            and parsed_origin.hostname in {"127.0.0.1", "localhost"}
            and parsed_origin.port == bound_port
        )

    def _get_api_key_status(self) -> None:
        self._send_json(200, {"configured": api_keys.is_configured()})

    def _generate_api_key(self) -> None:
        if not self._local_origin_is_allowed():
            self._send_json(403, {"error": "API key settings are only available locally."})
            return
        self._send_json(200, {"api_key": api_keys.generate()})

    def _revoke_api_key(self) -> None:
        if not self._local_origin_is_allowed():
            self._send_json(403, {"error": "API key settings are only available locally."})
            return
        api_keys.revoke()
        self._send_json(200, {"configured": False})

    def _authenticated_chat(self) -> None:
        authorization = self.headers.get("Authorization", "")
        scheme, separator, key = authorization.partition(" ")
        if not separator or scheme.lower() != "bearer" or not api_keys.matches(key):
            self._send_json(
                401,
                {"error": "A valid API key is required. Generate one in Settings."},
            )
            return
        self._chat()

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValueError("Invalid request body size.") from error
        if length < 1 or length > config.MAX_REQUEST_BYTES:
            raise ValueError("Request body must be between 1 byte and 32 MB.")

        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")
        return payload

    def _get_agents(self) -> None:
        self._send_json(200, agents.load_agents())

    def _get_skills(self) -> None:
        agent_ids = parse_qs(urlsplit(self.path).query).get("agent_id", [])
        if len(agent_ids) != 1:
            raise ValueError("Choose an agent to load its skills.")
        agent_id = agents.validate_agent_id(agent_ids[0])
        if not any(agent["id"] == agent_id for agent in agents.load_agents()):
            raise ValueError("Agent not found. Refresh and try again.")
        self._send_json(200, agents.list_skills(agent_id))

    def _get_models(self) -> None:
        self._send_json(
            200,
            {
                "models": models.available_models(),
                "running_models": models.running_models(),
                "default": config.DEFAULT_MODEL,
            },
        )

    def _get_model_status(self) -> None:
        self._send_json(200, {"running_models": models.running_models()})

    def _start_model(self) -> None:
        payload = self._read_json()
        model_name = payload.get("model")
        if not isinstance(model_name, str):
            raise ValueError("Choose a model before starting it.")
        models.start_model(model_name)
        self._send_json(200, {"model": model_name, "running": True})

    def _stop_model(self) -> None:
        payload = self._read_json()
        model_name = payload.get("model")
        if not isinstance(model_name, str):
            raise ValueError("Choose a model before stopping it.")
        models.stop_model(model_name)
        self._send_json(200, {"model": model_name, "running": False})

    def _get_metrics(self) -> None:
        self._send_json(200, metrics.read_system_metrics())

    def _save_agent(self) -> None:
        self._send_json(200, agents.save_agent(self._read_json()))

    def _chat(self) -> None:
        payload = self._read_json()
        agent_id = payload.get("agent_id")
        if not isinstance(agent_id, str):
            raise ValueError("Choose an agent before starting a chat.")
        model_name = payload.get("model", config.DEFAULT_MODEL)
        response = chat.generate_response(agent_id, model_name, payload.get("messages"))
        self._send_json(200, response)

    def _stream_chat(self) -> None:
        payload = self._read_json()
        agent_id = payload.get("agent_id")
        if not isinstance(agent_id, str):
            raise ValueError("Choose an agent before starting a chat.")
        model_name = payload.get("model", config.DEFAULT_MODEL)
        chunks = chat.generate_response_stream(
            agent_id, model_name, payload.get("messages")
        )

        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        iterator = iter(chunks)
        while True:
            try:
                chunk = next(iterator)
            except StopIteration:
                break
            except (OSError, RuntimeError, ValueError) as error:
                self._send_stream_event({"error": str(error)})
                break
            if isinstance(chunk.get("message"), dict):
                text = chunk["message"].get("content")
                if isinstance(text, str) and text:
                    self._send_stream_event({"text": text})
            if chunk.get("done") is True:
                self._send_stream_event(
                    {"done": True, "model": chunk.get("model")}
                )
                break
        self.close_connection = True

    def _send_stream_event(self, payload: dict[str, Any]) -> None:
        content = json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n"
        self.wfile.write(content)
        self.wfile.flush()

    def _transcribe_audio(self) -> None:
        result = attachments.transcribe_audio(self._read_json())
        self._send_json(200, {"text": result})

    def _extract_document(self) -> None:
        result = attachments.extract_document(self._read_json())
        self._send_json(200, {"text": result})

    def _send_static_asset(self, request_path: str) -> None:
        relative_path = unquote(request_path[len("/static/"):])
        root = config.STATIC_DIR.resolve()
        path = (root / relative_path).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            self._send_json(404, {"error": "Not found."})
            return
        content_type = {
            ".css": "text/css",
            ".js": "text/javascript",
        }.get(path.suffix.lower())
        if content_type is None or not path.is_file():
            self._send_json(404, {"error": "Not found."})
            return
        charset = "; charset=utf-8" if content_type.startswith("text/") else ""
        self._send_file(path, f"{content_type}{charset}")

    def _send_file(self, path: Path, content_type: str) -> None:
        try:
            content = path.read_bytes()
        except OSError:
            self._send_json(404, {"error": "The web app file could not be found."})
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def _send_json(self, status: int, payload: Any) -> None:
        content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format_string: str, *args: Any) -> None:
        print(f"{self.address_string()} - {format_string % args}")


def main() -> None:
    host = "127.0.0.1"
    port = int(os.environ.get("PORT", "7860"))
    server = ThreadingHTTPServer((host, port), StudioHandler)
    print(f"Local Agent Studio is ready at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Local Agent Studio.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
