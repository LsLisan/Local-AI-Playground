# Local Agent Studio

A Python browser app for chatting with local Ollama models and building
reusable agents. **Name: Ls Lisan** (author and maintainer).

![Local Agent Studio chat, agent setup, model picker, and system monitor](docs/screenshots/local-agent-studio.png)

## Project architecture

The app is organized by feature, with small entry points that connect shared
utilities to each feature:

| Location | Responsibility |
| --- | --- |
| `web_app/server.py` | HTTP entry point, API routing, static assets, and startup |
| `web_app/core/config.py` | Shared file locations, defaults, and server limits |
| `web_app/core/ollama.py` | Shared HTTP client for the local Ollama service |
| `web_app/features/agents/service.py` | Agent profiles, private skills, and migration |
| `web_app/features/api_keys/service.py` | Local API key generation, hashing, and revocation |
| `web_app/features/attachments/service.py` | Audio transcription and document text extraction |
| `web_app/features/chat/service.py` | Chat message validation and response generation |
| `web_app/features/metrics/service.py` | CPU, memory, GPU, and VRAM readings |
| `web_app/features/models/service.py` | Local model discovery and validation |
| `web_app/static/app.js` | Browser app composition and feature initialization |
| `web_app/static/core/` | Shared browser state, DOM references, and HTTP helpers |
| `web_app/static/features/` | Feature-specific browser interactions |
| `web_app/tests/test_server.py` | Focused tests grouped by feature |

When adding functionality, put backend logic in a dedicated feature package
and browser behavior in a matching feature module. Keep shared code in `core/`
and leave routing and startup wiring in the entry points.

## Requirements

- Python 3.9 or newer
- [Git](https://git-scm.com/downloads)
- [Ollama](https://ollama.com/download)
- At least one model installed in Ollama

The Python requirements install `pypdf` for PDF text extraction and `psutil`
for CPU/RAM metrics. NVIDIA GPU/VRAM metrics additionally use the local
`nvidia-smi` command-line tool when available.

## Clone and run

Clone your GitHub repository and enter its folder:

```powershell
git clone https://github.com/YOUR-GITHUB-NAME/YOUR-REPOSITORY.git
Set-Location YOUR-REPOSITORY
```

Check that Python 3.9 or newer and Ollama are available:

```powershell
python --version
ollama --version
```

Install the app's Python dependencies:

```powershell
python -m pip install -r requirements.txt
```

Install at least one Ollama model if you do not have one yet. For example:

```powershell
ollama pull qwen3.5:4b
```

Keep Ollama running while you use the app. If it is not already running, start
it in a separate terminal with `ollama serve`.

Start the app:

```powershell
python -m web_app.server
```

Open <http://127.0.0.1:7860> in your browser. If `python` is not found on
Windows, use `py -3 -m pip install -r requirements.txt` and
`py -3 -m web_app.server`; on macOS or Linux, use `python3` instead of
`python`.

## Using the interface

| Area | What it does |
| --- | --- |
| Left workspace | Choose or create an agent, see Ollama connection status, and monitor local system usage |
| Top bar | Choose an installed model, refresh the model list, toggle either side panel, or open API settings |
| Chat | Send messages, see responses as they are generated, copy code blocks, and attach supported files |
| Agent setup | Edit an agent's name and instructions, select its private skills, and save changes |

### Models and panels

The model menu lists models currently installed in the local Ollama instance.
Choose a model to use it immediately; the selection is remembered in this
browser. After installing another model, use the refresh button beside the
menu. The **Start model** button toggles to **Stop model** when the selected
model is loaded. Starting keeps it in memory until you stop it; stopping
unloads it to free memory. The top bar also shows whether the selected model
is currently running. You can also list installed models with `ollama list`.

**Hide workspace** and **Hide settings** independently show and hide the left
workspace and right agent-setup panels. Their preferences are remembered in
this browser. The chat, workspace, and setup panel scroll independently.

### Local system monitor

The left panel refreshes CPU, RAM, GPU, and VRAM metrics every three seconds.
CPU and RAM readings use `psutil`. NVIDIA GPU and VRAM readings use the local
`nvidia-smi` utility; AMD and Intel GPU metrics are not currently reported. If
`nvidia-smi` is missing or unavailable, CPU and RAM remain available and the
GPU fields explain why they could not be read. Metrics stay on this computer
and are not sent to Ollama.

### Conversation storage

Chat messages live in browser memory for the current page and are not saved to
the agent profile or server. Reloading the page clears the visible conversation.
The selected model and panel visibility are stored in browser local storage.
Each request can contain up to 50 messages; individual message text is limited
to 100,000 characters, and the HTTP request body is limited to 32 MB.

### Local services and configuration

The app connects to Ollama at `http://127.0.0.1:11434` and listens only on
`127.0.0.1` (this computer). Keep Ollama running while you use the app. If it
is not already running, start it in a separate terminal with `ollama serve`.

| Environment variable | Purpose | Default |
| --- | --- | --- |
| `OLLAMA_BASE_URL` | Ollama server URL | `http://127.0.0.1:11434` |
| `OLLAMA_MODEL` | Preferred default model when available | `qwen3.5:4b` |
| `PORT` | Local browser app port | `7860` |

Set these variables before starting the app. For example, in PowerShell:

```powershell
$env:PORT = "7861"
$env:OLLAMA_BASE_URL = "http://127.0.0.1:11434"
python -m web_app.server
```

On macOS or Linux, set variables inline when starting the app:

```sh
PORT=7861 OLLAMA_BASE_URL=http://127.0.0.1:11434 python3 -m web_app.server
```

## Local API key

Open **API settings** in the top bar and generate a key. The key is shown once;
the app stores only its SHA-256 hash in `web_app/data/api_key.json`, which is
excluded from Git. The plaintext key is not saved in browser storage. Copy it
when generated; closing the settings panel clears it from the page. If you lose
the key, generate a replacement to invalidate the old one, or revoke it to
disable key-authenticated API access.

Use the key as a Bearer token with `POST /api/v1/chat`. This example works with
Python 3.9+ and the local app running:

```python
import json
from urllib.request import Request, urlopen

api_key = "PASTE_YOUR_LOCAL_KEY_HERE"
payload = {
    "agent_id": "general",
    "model": "qwen3.5:4b",
    "messages": [{"role": "user", "content": "Hello from my API client"}],
}
request = Request(
    "http://127.0.0.1:7860/api/v1/chat",
    data=json.dumps(payload).encode("utf-8"),
    headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    },
)
with urlopen(request) as response:
    print(json.load(response))
```

The response is JSON containing `text` and `model`. The endpoint accepts the
same `agent_id`, `model`, and `messages` fields as the browser chat API. The
`messages` array must contain user/assistant messages and end with a user
message; `model` must name an installed local model. For vision models, a user
message may also include an `images` array of base64-encoded images. The
browser UI itself continues to work without a key. The key is checked only by
`/api/v1/chat`; the app's other local UI endpoints do not require it.

If you start the app on a different port, update the URL in the example. This
is a local learning API over HTTP, not an HTTPS or network-accessible service.
Do not share the key or expose the app to your network.

### HTTP endpoints

| Method and path | Purpose | Key required |
| --- | --- | --- |
| `GET /api/models` | List installed local models and capabilities | No |
| `GET /api/agents` | List agent profiles | No |
| `GET /api/skills?agent_id=<id>` | List Markdown skills for one agent | No |
| `GET /api/metrics` | Read local system metrics | No |
| `GET /api/models/status` | List models currently loaded in memory | No |
| `POST /api/agents` | Create or update an agent | No |
| `POST /api/chat/stream` | Streaming browser chat request | No |
| `POST /api/chat` | Non-streaming chat request | No |
| `POST /api/models/start` | Load a selected model and keep it resident | No |
| `POST /api/models/stop` | Unload a selected model | No |
| `POST /api/v1/chat` | Client chat request | Bearer API key |
| `POST /api/transcribe` | Transcribe supported WAV audio | No |
| `POST /api/extract` | Extract text from PDF or DOCX | No |
| `GET /api/settings/api-key` | Check whether a key is configured | No |
| `POST /api/settings/api-key` | Generate or replace a key | No; local origin only in browsers |
| `DELETE /api/settings/api-key` | Revoke the configured key | No; local origin only in browsers |

These endpoints are intended for the local app and local development. The
service binds to loopback; the key does not turn it into a network-hosted API.

## Attachments and model capabilities

The app reads each model's capabilities from Ollama and enables compatible
attachments:

- **Images:** PNG, JPG/JPEG, GIF, WebP, or BMP files are sent only to models
  marked with the `vision` capability. Each image is limited to 6 MB; a chat
  request can include up to four images and 12 MB of image data.
- **Videos:** MP4, MOV, WebM, or M4V files are sampled into four image frames
  and sent to a vision model. The video's audio track is not included. A video
  file is limited to 100 MB.
- **Audio:** WAV files are transcribed locally through Ollama's audio
  transcription API and are offered only for models marked with the `audio`
  capability. Each file is limited to 20 MB.
- **Text and source files:** TXT, Markdown, CSV, JSON, Python, JavaScript,
  TypeScript, HTML, CSS, XML, YAML, TOML, LOG, INI, SQL, SH, and PS1 files are
  attached as text. Each is limited to 1 MB.
- **Documents:** PDF and DOCX files are text-extracted locally. Files are
  limited to 20 MB; PDFs are limited to 100 pages and extracted text to
  100,000 characters. PDF support uses the `pypdf` dependency.

Unsupported formats or model capabilities are reported in the interface.
Scanned PDFs do not include selectable text and are not OCR-processed.
You can attach up to five files to a message. Attachments are not executed.
See Ollama's docs for
[vision](https://docs.ollama.com/capabilities/vision) and
[audio](https://docs.ollama.com/capabilities/audio).

## Agents and skills

Create agents in the **Agent setup** panel by writing instructions and saving
the profile. Chat requests combine the agent's instructions and selected skills
into the system prompt sent to the chosen model. Each agent has its own profile
file at
`web_app/data/agents/<agent-id>/agent.json` and its own skills folder at
`web_app/data/agents/<agent-id>/skills/`.

To add a skill:

1. Select or create an agent and save it once to create its folder.
2. Add a Markdown file inside that agent's `skills/` folder. For example:

   ```text
   web_app/data/agents/general/skills/writing/SKILL.md
   ```

3. Click **Refresh** in the Skills section, select the skill, and save the
   agent.

The app shows the selected agent's exact skill folder in the setup panel.
`SKILL.md` is displayed using its parent folder name; other Markdown files use
their file name. Skills are only listed for and loaded by their owning agent.
The app reads the selected skill files for each chat request, so edits apply
without restarting the server.

This first version uses skills as model instructions; it does not execute code
or tools from skill files. See [web_app/skills/README.md](web_app/skills/README.md)
for additional naming details. Existing profiles and shared skills from
earlier versions are copied into separate agent folders on first load; the
original files are kept.

## Local data and privacy

| Data | Location | Behavior |
| --- | --- | --- |
| Agent profiles | `web_app/data/agents/<agent-id>/agent.json` | Saved locally, one file per agent |
| Agent skills | `web_app/data/agents/<agent-id>/skills/` | Private to that agent |
| API key hash | `web_app/data/api_key.json` | SHA-256 hash only; plaintext key is shown once |
| Model and panel preferences | Browser local storage | Saved in the current browser |
| Chat messages | Browser memory | Not saved after the page is reloaded |

`web_app/data/` is excluded from Git so local profiles, skills, and API key
data are not accidentally committed. Prompts and supported attachments are
sent to the Ollama endpoint configured by `OLLAMA_BASE_URL` (local by
default). If you configure a remote endpoint, that service receives the
requests. System metrics are read locally and are not sent to Ollama.

## Troubleshooting

- **Ollama is offline:** Start it with `ollama serve`, then refresh the model
  list. If Ollama uses a different address, set `OLLAMA_BASE_URL` before
  starting the app.
- **No models appear:** Run `ollama list` and install a model with
  `ollama pull <model-name>`. Use the refresh button next to the model picker.
- **Image or audio input is unavailable:** Choose a model that lists the needed
  `vision` or `audio` capability. Audio input currently accepts WAV only.
- **PDF support is unavailable:** Install app dependencies with
  `python -m pip install -r requirements.txt` using the same interpreter that
  starts the app.
- **GPU/VRAM metrics are unavailable:** These readings require a supported
  NVIDIA GPU and working `nvidia-smi`; CPU and RAM metrics can still work.
- **The API returns `401`:** Generate a key in **API settings**, send it as
  `Authorization: Bearer <key>`, and make sure it has not been replaced or
  revoked.
- **The API returns `400`:** Check that the request has a valid agent ID, an
  installed model name, and a non-empty `messages` array ending with a user
  message.

The app intentionally listens only on `127.0.0.1`; it is not available from
other devices on your network.

## Tests

Run the feature-focused backend tests from the project root:

```powershell
python -m unittest discover -s web_app\tests
```
