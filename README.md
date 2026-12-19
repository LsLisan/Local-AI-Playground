# Local Agent Studio

A Python browser app for chatting with local Ollama models and building
reusable agents. **Name: Ls Lisan** (author and maintainer).

## Requirements

- Python 3.9 or newer
- [Git](https://git-scm.com/downloads)
- [Ollama](https://ollama.com/download)
- At least one model installed in Ollama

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

Install the app's Python dependency (used to extract text from PDFs):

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

The model menu lists all models currently installed in your local Ollama
instance. Select a model to use it immediately; the selection is remembered in
your browser. If you install another model while the app is open, use the
refresh button beside the model menu. You can also see installed models with
`ollama list`.

Use **Hide workspace** and **Hide settings** to show or hide the left and right
panels independently. These preferences are remembered in your browser. Chat
history scrolls separately from the panels, and each panel scrolls on its own
when its content is taller than the available space.

The left panel shows live CPU, RAM, GPU, and VRAM usage, refreshed every three
seconds. CPU and RAM use `psutil`; NVIDIA GPU and VRAM readings use the local
`nvidia-smi` utility. If that utility is unavailable, CPU/RAM readings remain
available and the GPU/VRAM fields explain why they cannot be read. Metrics stay
on this computer and are not sent to Ollama.

The app connects to Ollama at `http://127.0.0.1:11434` and listens only on your
computer. If Ollama is not already running, start it before chatting. To use a
different Ollama endpoint, set `OLLAMA_BASE_URL` before starting the app.

## Attachments and model capabilities

The app reads each model's capabilities from Ollama and enables compatible
attachments:

- Images go to models marked with the `vision` capability.
- Videos are sampled into four image frames and sent to a vision model. The
  video's audio track is not included.
- WAV audio is transcribed locally through Ollama's audio transcription API,
  and is offered only for models marked with the `audio` capability.
- Text, Markdown, code, CSV, and JSON files are attached as text. PDF and DOCX
  files are text-extracted locally; PDF support uses the `pypdf` dependency.

Unsupported formats or model capabilities are reported in the interface.
Scanned PDFs do not include selectable text and are not OCR-processed.
Attachments are not executed. See Ollama's docs for
[vision](https://docs.ollama.com/capabilities/vision) and
[audio](https://docs.ollama.com/capabilities/audio).

## Agents and skills

Create agents in the **Agent setup** panel by writing instructions and saving
the profile. Each agent has its own profile file at
`web_app/data/agents/<agent-id>/agent.json` and its own skills folder at
`web_app/data/agents/<agent-id>/skills/`. Add Markdown files to that agent's
folder, select them in the setup panel, and save; use **Refresh** to discover
new or edited skill files. Skills are only listed for and loaded by their
owning agent. Skill edits apply to its next chat request without restarting the
server. Existing profiles and shared skills from earlier versions are copied
into the separate folders on first load; the original files are kept. Agent
data is local and excluded from Git.

This first version uses skills as model instructions; it does not execute code
or tools from skill files. See [web_app/skills/README.md](web_app/skills/README.md)
for file naming conventions.

Run the focused tests:

```powershell
python -m unittest discover -s web_app\tests
```
