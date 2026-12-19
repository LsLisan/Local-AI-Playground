from __future__ import annotations

import base64
import binascii
import csv
import io
import json
import os
import re
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

import psutil


APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
DATA_DIR = APP_DIR / "data"
AGENTS_DIR = DATA_DIR / "agents"
LEGACY_AGENTS_FILE = DATA_DIR / "agents.json"
LEGACY_SKILLS_DIR = APP_DIR / "skills"
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3.5:4b")
MAX_REQUEST_BYTES = 32_000_000
MAX_MESSAGES = 50
MAX_MESSAGE_CHARS = 100_000
MAX_IMAGES_PER_MESSAGE = 4
MAX_IMAGE_BYTES = 6_000_000
MAX_TOTAL_IMAGE_BYTES = 12_000_000
MAX_AUDIO_BYTES = 20_000_000
MAX_DOCUMENT_BYTES = 20_000_000
MAX_DOCUMENT_CHARS = 100_000
MAX_PDF_PAGES = 100


def default_agents() -> list[dict[str, Any]]:
    return [
        {
            "id": "general",
            "name": "General Assistant",
            "instructions": "You are a helpful assistant. Be clear, accurate, and concise.",
            "skill_paths": [],
        }
    ]


def validate_agent_id(agent_id: Any) -> str:
    if not isinstance(agent_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", agent_id):
        raise ValueError("Agent ID contains unsupported characters.")
    return agent_id


def validate_agents(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        raise ValueError("The saved agents data must contain a JSON list.")

    agents: list[dict[str, Any]] = []
    seen_ids = set()
    for item in data:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("name"), str)
            or not isinstance(item.get("instructions"), str)
            or not isinstance(item.get("skill_paths"), list)
            or not all(isinstance(path, str) for path in item["skill_paths"])
        ):
            raise ValueError("The saved agents file contains an invalid agent.")
        agent_id = validate_agent_id(item.get("id"))
        if agent_id in seen_ids:
            raise ValueError("The saved agents data contains duplicate agent IDs.")
        seen_ids.add(agent_id)
        agents.append(item)
    return agents


def agent_data_directory(agent_id: str) -> Path:
    agent_id = validate_agent_id(agent_id)
    root = AGENTS_DIR.resolve()
    directory = (root / agent_id).resolve()
    try:
        directory.relative_to(root)
    except ValueError as error:
        raise ValueError("Agent data must stay inside the agents folder.") from error
    return directory


def agent_profile_path(agent_id: str) -> Path:
    return agent_data_directory(agent_id) / "agent.json"


def agent_skills_directory(agent_id: str) -> Path:
    agent_root = agent_data_directory(agent_id)
    skills_root = (agent_root / "skills").resolve()
    try:
        skills_root.relative_to(agent_root)
    except ValueError as error:
        raise ValueError("Agent skills must stay inside the agent folder.") from error
    return skills_root


def save_agent_profile(agent: dict[str, Any]) -> None:
    agent = validate_agents([agent])[0]
    profile_path = agent_profile_path(agent["id"])
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    agent_skills_directory(agent["id"]).mkdir(parents=True, exist_ok=True)
    temporary_path = profile_path.with_name(f".{uuid.uuid4().hex}.tmp")
    temporary_path.write_text(
        json.dumps(agent, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(profile_path)


def agent_skill_path(agent_id: str, relative_path: str) -> Path:
    if not relative_path or Path(relative_path).is_absolute():
        raise ValueError("Skill paths must be relative to this agent's skills folder.")

    root = agent_skills_directory(agent_id)
    candidate = (root / relative_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as error:
        raise ValueError("Skill paths must stay inside this agent's skills folder.") from error
    return candidate


def resolve_skill_path(agent_id: str, relative_path: str) -> Path:
    candidate = agent_skill_path(agent_id, relative_path)
    if candidate.suffix.lower() != ".md" or not candidate.is_file():
        raise ValueError(f"Skill file not found: {relative_path}")
    return candidate


def list_skills(agent_id: str) -> list[dict[str, str]]:
    root = agent_skills_directory(agent_id)
    if not root.exists():
        return []

    skills = []
    for path in sorted(root.rglob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        try:
            relative_path = path.resolve().relative_to(root).as_posix()
        except ValueError:
            continue
        if not path.is_file():
            continue
        name = path.parent.name if path.name.lower() == "skill.md" else path.stem
        skills.append({"path": relative_path, "name": name})
    return skills


def migrate_legacy_skills(agent_id: str) -> None:
    marker = agent_data_directory(agent_id) / ".legacy-skills-migrated"
    if marker.exists():
        return

    if LEGACY_SKILLS_DIR.exists():
        legacy_root = LEGACY_SKILLS_DIR.resolve()
        for source in sorted(LEGACY_SKILLS_DIR.rglob("*.md")):
            if source.name.lower() == "readme.md" or not source.is_file():
                continue
            try:
                relative_path = source.resolve().relative_to(legacy_root).as_posix()
            except ValueError:
                continue
            destination = agent_skill_path(agent_id, relative_path)
            if destination.exists():
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    marker.write_text("done\n", encoding="utf-8")


def load_agents() -> list[dict[str, Any]]:
    if LEGACY_AGENTS_FILE.exists():
        legacy_agents = validate_agents(
            json.loads(LEGACY_AGENTS_FILE.read_text(encoding="utf-8"))
        )
        for agent in legacy_agents:
            profile_path = agent_profile_path(agent["id"])
            if not profile_path.exists():
                save_agent_profile(agent)
            migrate_legacy_skills(agent["id"])

    profile_paths = sorted(AGENTS_DIR.glob("*/agent.json")) if AGENTS_DIR.exists() else []
    if not profile_paths:
        for agent in default_agents():
            save_agent_profile(agent)
        profile_paths = sorted(AGENTS_DIR.glob("*/agent.json"))

    agents = []
    for profile_path in profile_paths:
        agent = validate_agents([json.loads(profile_path.read_text(encoding="utf-8"))])[0]
        if profile_path.parent.name != agent["id"]:
            raise ValueError("An agent profile is stored in the wrong agent folder.")
        agents.append(agent)
    return agents


def build_system_prompt(agent: dict[str, Any]) -> str:
    sections = [agent["instructions"].strip()]
    for relative_path in agent["skill_paths"]:
        skill_path = resolve_skill_path(agent["id"], relative_path)
        name = skill_path.parent.name if skill_path.name.lower() == "skill.md" else skill_path.stem
        content = skill_path.read_text(encoding="utf-8").strip()
        sections.append(f"## Skill: {name}\n\n{content}")
    return "\n\n".join(section for section in sections if section)


def validate_messages(messages: Any) -> list[dict[str, Any]]:
    if not isinstance(messages, list) or not messages or len(messages) > MAX_MESSAGES:
        raise ValueError(f"Send between 1 and {MAX_MESSAGES} chat messages.")

    validated: list[dict[str, Any]] = []
    total_image_bytes = 0
    for message in messages:
        if (
            not isinstance(message, dict)
            or message.get("role") not in {"user", "assistant"}
            or not isinstance(message.get("content"), str)
            or not message["content"].strip()
            or len(message["content"]) > MAX_MESSAGE_CHARS
        ):
            raise ValueError("Each message must have a user or assistant role and non-empty text.")
        item: dict[str, Any] = {"role": message["role"], "content": message["content"]}
        images = message.get("images", [])
        if not isinstance(images, list) or len(images) > MAX_IMAGES_PER_MESSAGE:
            raise ValueError(f"Attach no more than {MAX_IMAGES_PER_MESSAGE} images per message.")
        if images and message["role"] != "user":
            raise ValueError("Images can only be attached to user messages.")
        for image in images:
            if not isinstance(image, str):
                raise ValueError("Image attachments must be base64-encoded.")
            try:
                image_bytes = base64.b64decode(image, validate=True)
            except (binascii.Error, ValueError) as error:
                raise ValueError("An image attachment is not valid base64 data.") from error
            if len(image_bytes) > MAX_IMAGE_BYTES:
                raise ValueError("Each image must be 6 MB or smaller.")
            total_image_bytes += len(image_bytes)
            if total_image_bytes > MAX_TOTAL_IMAGE_BYTES:
                raise ValueError("Image attachments must total 12 MB or less per chat request.")
        if images:
            item["images"] = images
        validated.append(item)

    if validated[-1]["role"] != "user":
        raise ValueError("The last chat message must be from the user.")
    return validated


def validate_model_name(model: Any) -> str:
    if not isinstance(model, str) or not model.strip() or len(model) > 200:
        raise ValueError("Choose a local model from the model list.")
    return model.strip()


def parse_local_models(response: dict[str, Any]) -> list[dict[str, Any]]:
    models = response.get("models")
    if not isinstance(models, list):
        raise RuntimeError("Ollama returned an invalid model list.")

    available = []
    seen = set()
    for model in models:
        if not isinstance(model, dict) or not isinstance(model.get("name"), str):
            continue
        name = model["name"]
        if not name or name in seen:
            continue
        capabilities = model.get("capabilities", [])
        if not isinstance(capabilities, list):
            capabilities = []
        seen.add(name)
        available.append(
            {
                "name": name,
                "capabilities": [capability for capability in capabilities if isinstance(capability, str)],
            }
        )
    return available


def unavailable_gpu_metrics(detail: str) -> dict[str, Any]:
    return {
        "available": False,
        "name": None,
        "utilization_percent": None,
        "memory_used_bytes": None,
        "memory_total_bytes": None,
        "detail": detail,
    }


def parse_nvidia_smi_output(output: str) -> dict[str, Any]:
    rows = [row for row in csv.reader(io.StringIO(output), skipinitialspace=True) if row]
    if not rows:
        return unavailable_gpu_metrics("nvidia-smi did not report a GPU.")

    fields = rows[0]
    if len(fields) != 4:
        raise RuntimeError("nvidia-smi returned an unexpected GPU metrics format.")

    name = fields[0].strip()
    if not name:
        return unavailable_gpu_metrics("nvidia-smi did not report a GPU name.")

    def parse_optional_number(value: str) -> float | None:
        if value.strip().upper() == "N/A":
            return None
        try:
            return float(value)
        except ValueError as error:
            raise RuntimeError("nvidia-smi returned a non-numeric GPU metric.") from error

    utilization = parse_optional_number(fields[1])
    memory_used_mib = parse_optional_number(fields[2])
    memory_total_mib = parse_optional_number(fields[3])
    if utilization is not None and not 0 <= utilization <= 100:
        raise RuntimeError("nvidia-smi returned an invalid GPU utilization value.")
    if any(value is not None and value < 0 for value in (memory_used_mib, memory_total_mib)):
        raise RuntimeError("nvidia-smi returned an invalid VRAM value.")

    return {
        "available": True,
        "name": name,
        "utilization_percent": utilization,
        "memory_used_bytes": (
            int(memory_used_mib * 1024 * 1024) if memory_used_mib is not None else None
        ),
        "memory_total_bytes": (
            int(memory_total_mib * 1024 * 1024) if memory_total_mib is not None else None
        ),
        "detail": "GPU metrics provided by nvidia-smi.",
    }


def read_gpu_metrics() -> dict[str, Any]:
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            text=True,
            timeout=2,
        )
    except FileNotFoundError:
        return unavailable_gpu_metrics(
            "nvidia-smi is not installed; GPU and VRAM metrics are unavailable."
        )
    except subprocess.TimeoutExpired:
        return unavailable_gpu_metrics("nvidia-smi did not respond before the timeout.")
    except OSError as error:
        return unavailable_gpu_metrics(f"Could not run nvidia-smi: {error}")

    if result.returncode != 0:
        detail = result.stderr.strip() or f"nvidia-smi exited with code {result.returncode}."
        return unavailable_gpu_metrics(detail[:240])
    try:
        return parse_nvidia_smi_output(result.stdout)
    except RuntimeError as error:
        return unavailable_gpu_metrics(str(error))


def read_system_metrics() -> dict[str, Any]:
    try:
        cpu_percent = psutil.cpu_percent(interval=0.1)
        memory = psutil.virtual_memory()
    except psutil.Error as error:
        raise RuntimeError(f"Could not read system CPU or memory usage: {error}") from error

    return {
        "cpu_percent": cpu_percent,
        "memory": {
            "percent": memory.percent,
            "used_bytes": memory.used,
            "total_bytes": memory.total,
        },
        "gpu": read_gpu_metrics(),
    }


def transcribe_wav(model: str, filename: str, audio: bytes) -> str:
    boundary = f"----LocalAgentStudio{uuid.uuid4().hex}"
    safe_filename = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name)
    fields = [
        (b'model', model.encode("utf-8")),
        (b'response_format', b'text'),
    ]
    body = bytearray()
    for name, value in fields:
        body.extend(f"--{boundary}\r\n".encode("ascii"))
        body.extend(f'Content-Disposition: form-data; name="{name.decode("ascii")}"\r\n\r\n'.encode("ascii"))
        body.extend(value)
        body.extend(b"\r\n")
    body.extend(f"--{boundary}\r\n".encode("ascii"))
    body.extend(
        f'Content-Disposition: form-data; name="file"; filename="{safe_filename}"\r\n'.encode("ascii")
    )
    body.extend(b"Content-Type: audio/wav\r\n\r\n")
    body.extend(audio)
    body.extend(f"\r\n--{boundary}--\r\n".encode("ascii"))
    request = Request(
        f"{OLLAMA_BASE_URL}/v1/audio/transcriptions",
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=300) as response:
            transcript = response.read().decode("utf-8").strip()
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Ollama returned HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise RuntimeError(f"Cannot reach Ollama at {OLLAMA_BASE_URL}. {error.reason}") from error
    if not transcript:
        raise RuntimeError("Ollama returned an empty audio transcript.")
    return transcript


def extract_document_text(filename: str, document: bytes) -> str:
    extension = Path(filename).suffix.lower()
    if extension == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(document)) as archive:
                document_xml = archive.getinfo("word/document.xml")
                if document_xml.file_size > MAX_DOCUMENT_BYTES:
                    raise ValueError("The uncompressed DOCX document is too large.")
                root = ET.fromstring(archive.read(document_xml))
        except (KeyError, ET.ParseError, zipfile.BadZipFile) as error:
            raise ValueError("This DOCX file is invalid or could not be read.") from error
        namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paragraphs = [
            "".join(node.text or "" for node in paragraph.iter(f"{namespace}t"))
            for paragraph in root.iter(f"{namespace}p")
        ]
        text = "\n".join(paragraph for paragraph in paragraphs if paragraph)
    elif extension == ".pdf":
        try:
            from pypdf import PdfReader
            from pypdf.errors import PdfReadError
        except ImportError as error:
            raise RuntimeError("Install the app dependencies with `python -m pip install -r requirements.txt`.") from error
        try:
            reader = PdfReader(io.BytesIO(document))
            if reader.is_encrypted:
                raise ValueError("Password-protected PDF files are not supported.")
            if len(reader.pages) > MAX_PDF_PAGES:
                raise ValueError(f"PDF files are limited to {MAX_PDF_PAGES} pages.")
            page_text = []
            total_characters = 0
            for page in reader.pages:
                extracted = page.extract_text() or ""
                total_characters += len(extracted)
                if total_characters > MAX_DOCUMENT_CHARS:
                    raise ValueError(
                        f"Extracted document text is limited to {MAX_DOCUMENT_CHARS} characters."
                    )
                page_text.append(extracted)
            text = "\n\n".join(page_text)
        except (PdfReadError, OSError) as error:
            raise ValueError("This PDF file is invalid or could not be read.") from error
    else:
        raise ValueError("Only PDF and DOCX files can be extracted by the server.")

    text = text.strip()
    if not text:
        raise ValueError("No readable text was found in the document.")
    if len(text) > MAX_DOCUMENT_CHARS:
        raise ValueError(f"Extracted document text is limited to {MAX_DOCUMENT_CHARS} characters.")
    return text


def ollama_request(path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        f"{OLLAMA_BASE_URL}{path}",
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
            f"Cannot reach Ollama at {OLLAMA_BASE_URL}. Start Ollama and try again. {error.reason}"
        ) from error

    if not isinstance(result, dict):
        raise RuntimeError("Ollama returned an unexpected response.")
    return result


class StudioHandler(BaseHTTPRequestHandler):
    server_version = "LocalAgentWeb/1.0"

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/agents":
            self._handle_api(self._get_agents)
        elif path == "/api/skills":
            self._handle_api(self._get_skills)
        elif path == "/api/models":
            self._handle_api(self._get_models)
        elif path == "/api/metrics":
            self._handle_api(self._get_metrics)
        elif path in {"/", "/index.html"}:
            self._send_file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
        elif path == "/static/app.js":
            self._send_file(STATIC_DIR / "app.js", "text/javascript; charset=utf-8")
        elif path == "/static/style.css":
            self._send_file(STATIC_DIR / "style.css", "text/css; charset=utf-8")
        else:
            self._send_json(404, {"error": "Not found."})

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/agents":
            self._handle_api(self._save_agent)
        elif path == "/api/chat":
            self._handle_api(self._chat)
        elif path == "/api/transcribe":
            self._handle_api(self._transcribe_audio)
        elif path == "/api/extract":
            self._handle_api(self._extract_document)
        else:
            self._send_json(404, {"error": "Not found."})

    def _handle_api(self, action: Callable[[], None]) -> None:
        try:
            action()
        except (ValueError, json.JSONDecodeError) as error:
            self._send_json(400, {"error": str(error)})
        except (OSError, RuntimeError) as error:
            self._send_json(502, {"error": str(error)})

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValueError("Invalid request body size.") from error
        if length < 1 or length > MAX_REQUEST_BYTES:
            raise ValueError("Request body must be between 1 byte and 32 MB.")

        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")
        return payload

    def _get_agents(self) -> None:
        self._send_json(200, load_agents())

    def _get_skills(self) -> None:
        agent_ids = parse_qs(urlsplit(self.path).query).get("agent_id", [])
        if len(agent_ids) != 1:
            raise ValueError("Choose an agent to load its skills.")
        agent_id = validate_agent_id(agent_ids[0])
        if not any(agent["id"] == agent_id for agent in load_agents()):
            raise ValueError("Agent not found. Refresh and try again.")
        self._send_json(200, list_skills(agent_id))

    def _get_models(self) -> None:
        models = parse_local_models(ollama_request("/api/tags"))
        self._send_json(
            200,
            {
                "models": models,
                "default": DEFAULT_MODEL,
            },
        )

    def _get_metrics(self) -> None:
        self._send_json(200, read_system_metrics())

    def _save_agent(self) -> None:
        payload = self._read_json()
        name = payload.get("name")
        instructions = payload.get("instructions")
        skill_paths = payload.get("skill_paths", [])
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            raise ValueError("Agent name must be between 1 and 80 characters.")
        if not isinstance(instructions, str) or len(instructions) > 20_000:
            raise ValueError("Agent instructions must be text no longer than 20,000 characters.")
        if (
            not isinstance(skill_paths, list)
            or not all(isinstance(path, str) for path in skill_paths)
            or len(skill_paths) > 100
        ):
            raise ValueError("Choose valid skill files.")

        agents = load_agents()
        agent_id = payload.get("id")
        if agent_id is not None and (
            not isinstance(agent_id, str)
            or not any(agent["id"] == agent_id for agent in agents)
        ):
            raise ValueError("Agent not found. Refresh and try again.")

        agent = {
            "id": agent_id or str(uuid.uuid4()),
            "name": name.strip(),
            "instructions": instructions.strip(),
            "skill_paths": list(dict.fromkeys(skill_paths)),
        }
        validate_agent_id(agent["id"])
        for path in agent["skill_paths"]:
            resolve_skill_path(agent["id"], path)
        save_agent_profile(agent)
        agents = [agent if current["id"] == agent["id"] else current for current in agents]
        if not any(current["id"] == agent["id"] for current in agents):
            agents.append(agent)
        self._send_json(200, {"agent": agent, "agents": agents})

    def _chat(self) -> None:
        payload = self._read_json()
        agent_id = payload.get("agent_id")
        if not isinstance(agent_id, str):
            raise ValueError("Choose an agent before starting a chat.")

        agent = next((item for item in load_agents() if item["id"] == agent_id), None)
        if agent is None:
            raise ValueError("Agent not found. Refresh and try again.")

        messages = validate_messages(payload.get("messages"))
        model = validate_model_name(payload.get("model", DEFAULT_MODEL))
        available_models = parse_local_models(ollama_request("/api/tags"))
        selected_model = next((item for item in available_models if item["name"] == model), None)
        if selected_model is None:
            raise ValueError("That model is no longer installed. Refresh the model list and choose another.")
        if any(message.get("images") for message in messages) and "vision" not in selected_model["capabilities"]:
            raise ValueError("The selected model does not support image input.")
        model_response = ollama_request(
            "/api/chat",
            {
                "model": model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": build_system_prompt(agent)},
                    *messages,
                ],
            },
        )
        message = model_response.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise RuntimeError("Ollama returned a response without message text.")
        self._send_json(
            200,
            {"text": message["content"], "model": model_response.get("model", model)},
        )

    def _transcribe_audio(self) -> None:
        payload = self._read_json()
        model = validate_model_name(payload.get("model"))
        filename = payload.get("filename")
        audio_base64 = payload.get("audio_base64")
        if not isinstance(filename, str) or Path(filename).suffix.lower() != ".wav":
            raise ValueError("Only WAV audio files are supported.")
        if not isinstance(audio_base64, str):
            raise ValueError("Audio must be sent as base64 data.")
        try:
            audio = base64.b64decode(audio_base64, validate=True)
        except (binascii.Error, ValueError) as error:
            raise ValueError("The audio attachment is not valid base64 data.") from error
        if not audio or len(audio) > MAX_AUDIO_BYTES:
            raise ValueError("WAV audio must be between 1 byte and 20 MB.")

        available_models = parse_local_models(ollama_request("/api/tags"))
        selected_model = next((item for item in available_models if item["name"] == model), None)
        if selected_model is None:
            raise ValueError("That model is no longer installed. Refresh the model list and choose another.")
        if "audio" not in selected_model["capabilities"]:
            raise ValueError("The selected model does not support audio input.")

        transcript = transcribe_wav(model, filename, audio)
        self._send_json(200, {"text": transcript})

    def _extract_document(self) -> None:
        payload = self._read_json()
        filename = payload.get("filename")
        document_base64 = payload.get("document_base64")
        if not isinstance(filename, str):
            raise ValueError("Choose a PDF or DOCX file.")
        if not isinstance(document_base64, str):
            raise ValueError("The document must be sent as base64 data.")
        try:
            document = base64.b64decode(document_base64, validate=True)
        except (binascii.Error, ValueError) as error:
            raise ValueError("The document attachment is not valid base64 data.") from error
        if not document or len(document) > MAX_DOCUMENT_BYTES:
            raise ValueError("Documents must be between 1 byte and 20 MB.")
        self._send_json(200, {"text": extract_document_text(filename, document)})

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
