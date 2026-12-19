import os
from pathlib import Path


APP_DIR = Path(__file__).resolve().parents[1]
STATIC_DIR = APP_DIR / "static"
DATA_DIR = APP_DIR / "data"
AGENTS_DIR = DATA_DIR / "agents"
API_KEY_FILE = DATA_DIR / "api_key.json"
LEGACY_AGENTS_FILE = DATA_DIR / "agents.json"
LEGACY_SKILLS_DIR = APP_DIR / "skills"
OLLAMA_BASE_URL = os.environ.get(
    "OLLAMA_BASE_URL", "http://127.0.0.1:11434"
).rstrip("/")
DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3.5:4b")
MAX_REQUEST_BYTES = 32_000_000
