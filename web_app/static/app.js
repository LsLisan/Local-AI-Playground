const DEFAULT_INSTRUCTIONS =
  "You are a helpful assistant. Be clear, accurate, and concise.";
const TEXT_FILE_EXTENSIONS = new Set([
  ".txt", ".md", ".csv", ".json", ".py", ".js", ".ts", ".html",
  ".css", ".xml", ".yaml", ".yml", ".toml", ".log", ".ini", ".sql",
  ".sh", ".ps1",
]);
const MAX_IMAGE_COUNT = 4;
const MAX_IMAGE_BYTES = 6_000_000;
const MAX_TOTAL_IMAGE_BYTES = 12_000_000;

const state = {
  agents: [],
  skills: [],
  models: [],
  model: null,
  activeId: null,
  messagesByAgent: new Map(),
  pendingAttachments: [],
  busy: false,
  metricsBusy: false,
  sidebarVisible: true,
  agentPanelVisible: true,
};

const elements = {
  appShell: document.querySelector(".app-shell"),
  sidebarToggle: document.querySelector("#toggle-sidebar"),
  agentPanelToggle: document.querySelector("#toggle-agent-panel"),
  resourceStatus: document.querySelector("#resource-status"),
  resourceDetail: document.querySelector("#resource-detail"),
  cpuUsage: document.querySelector("#cpu-usage"),
  cpuTrack: document.querySelector("#cpu-track"),
  cpuMeter: document.querySelector("#cpu-meter"),
  gpuName: document.querySelector("#gpu-name"),
  gpuUsage: document.querySelector("#gpu-usage"),
  gpuTrack: document.querySelector("#gpu-track"),
  gpuMeter: document.querySelector("#gpu-meter"),
  ramUsage: document.querySelector("#ram-usage"),
  ramTrack: document.querySelector("#ram-track"),
  ramMeter: document.querySelector("#ram-meter"),
  vramUsage: document.querySelector("#vram-usage"),
  vramTrack: document.querySelector("#vram-track"),
  vramMeter: document.querySelector("#vram-meter"),
  agentSelect: document.querySelector("#agent-select"),
  newAgent: document.querySelector("#new-agent"),
  agentName: document.querySelector("#agent-name"),
  agentInstructions: document.querySelector("#agent-instructions"),
  skillsHint: document.querySelector("#skills-hint"),
  refreshSkills: document.querySelector("#refresh-skills"),
  skillsList: document.querySelector("#skills-list"),
  skillCount: document.querySelector("#skill-count"),
  saveAgent: document.querySelector("#save-agent"),
  saveStatus: document.querySelector("#save-status"),
  chatMessages: document.querySelector("#chat-messages"),
  chatForm: document.querySelector("#chat-form"),
  messageInput: document.querySelector("#message-input"),
  sendButton: document.querySelector("#send-button"),
  connectionDot: document.querySelector("#connection-dot"),
  connectionTitle: document.querySelector("#connection-title"),
  connectionDetail: document.querySelector("#connection-detail"),
  modelSelect: document.querySelector("#model-select"),
  refreshModels: document.querySelector("#refresh-models"),
  fileInput: document.querySelector("#file-input"),
  attachButton: document.querySelector("#attach-button"),
  attachmentList: document.querySelector("#attachment-list"),
  toast: document.querySelector("#toast"),
};

function setSidebarVisibility(visible, persist = true) {
  state.sidebarVisible = visible;
  elements.appShell.classList.toggle("sidebar-hidden", !visible);
  elements.sidebarToggle.textContent = visible ? "Hide workspace" : "Show workspace";
  elements.sidebarToggle.setAttribute("aria-expanded", String(visible));
  if (persist) {
    localStorage.setItem("local-agent-studio:sidebar", visible ? "visible" : "hidden");
  }
}

function setAgentPanelVisibility(visible, persist = true) {
  state.agentPanelVisible = visible;
  elements.appShell.classList.toggle("agent-panel-hidden", !visible);
  elements.agentPanelToggle.textContent = visible ? "Hide settings" : "Show settings";
  elements.agentPanelToggle.setAttribute("aria-expanded", String(visible));
  if (persist) {
    localStorage.setItem("local-agent-studio:agent-panel", visible ? "visible" : "hidden");
  }
}

function formatPercent(value) {
  return typeof value === "number" && Number.isFinite(value)
    ? `${Math.round(value)}%`
    : "N/A";
}

function formatMemory(usedBytes, totalBytes) {
  if (
    typeof usedBytes !== "number" ||
    typeof totalBytes !== "number" ||
    !Number.isFinite(usedBytes) ||
    !Number.isFinite(totalBytes) ||
    totalBytes <= 0
  ) {
    return "N/A";
  }
  const gib = 1024 ** 3;
  return `${(usedBytes / gib).toFixed(1)} / ${(totalBytes / gib).toFixed(1)} GiB`;
}

function updateResourceMeter(track, meter, value) {
  const available = typeof value === "number" && Number.isFinite(value);
  const boundedValue = available ? Math.max(0, Math.min(100, value)) : 0;
  meter.style.width = `${boundedValue}%`;
  track.setAttribute("aria-valuenow", String(Math.round(boundedValue)));
  track.setAttribute("aria-valuetext", available ? formatPercent(value) : "Unavailable");
}

function renderSystemMetrics(metrics) {
  const memoryPercent = metrics.memory.percent;
  const gpu = metrics.gpu;
  const vramPercent =
    gpu.memory_used_bytes !== null &&
    gpu.memory_total_bytes !== null &&
    gpu.memory_total_bytes > 0
      ? gpu.memory_used_bytes / gpu.memory_total_bytes * 100
      : null;

  elements.cpuUsage.textContent = formatPercent(metrics.cpu_percent);
  updateResourceMeter(elements.cpuTrack, elements.cpuMeter, metrics.cpu_percent);
  elements.ramUsage.textContent = formatMemory(
    metrics.memory.used_bytes,
    metrics.memory.total_bytes,
  );
  updateResourceMeter(elements.ramTrack, elements.ramMeter, memoryPercent);
  elements.gpuName.textContent = gpu.name || "GPU metrics unavailable";
  elements.gpuUsage.textContent = formatPercent(gpu.utilization_percent);
  updateResourceMeter(elements.gpuTrack, elements.gpuMeter, gpu.utilization_percent);
  elements.vramUsage.textContent = formatMemory(
    gpu.memory_used_bytes,
    gpu.memory_total_bytes,
  );
  updateResourceMeter(elements.vramTrack, elements.vramMeter, vramPercent);
  elements.resourceStatus.textContent = gpu.available ? "LIVE" : "PARTIAL";
  elements.resourceDetail.textContent = gpu.detail;
}

async function refreshSystemMetrics() {
  if (state.metricsBusy) return;
  state.metricsBusy = true;
  try {
    const metrics = await requestJson("/api/metrics");
    renderSystemMetrics(metrics);
  } catch (error) {
    elements.resourceStatus.textContent = "UNAVAILABLE";
    elements.resourceDetail.textContent = `Could not read system metrics: ${error.message}`;
  } finally {
    state.metricsBusy = false;
  }
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || `Request failed (${response.status}).`);
  }
  return data;
}

function showError(message) {
  elements.toast.textContent = message;
  elements.toast.classList.add("visible");
  window.clearTimeout(showError.timeout);
  showError.timeout = window.setTimeout(() => {
    elements.toast.classList.remove("visible");
  }, 6000);
}

function activeAgent() {
  return state.agents.find((agent) => agent.id === state.activeId) || null;
}

function selectedModel() {
  return state.models.find((model) => model.name === state.model) || null;
}

function modelSupports(capability) {
  return selectedModel()?.capabilities.includes(capability) || false;
}

function base64ByteSize(data) {
  const padding = data.endsWith("==") ? 2 : data.endsWith("=") ? 1 : 0;
  return Math.floor(data.length * 3 / 4) - padding;
}

function pendingImageBytes() {
  return state.pendingAttachments.reduce(
    (total, attachment) =>
      total + (attachment.images || []).reduce((size, image) => size + base64ByteSize(image), 0),
    0,
  );
}

function renderAgentOptions() {
  elements.agentSelect.replaceChildren();
  if (!state.activeId) {
    const option = document.createElement("option");
    option.value = "";
    option.textContent = "New agent (unsaved)";
    option.selected = true;
    elements.agentSelect.append(option);
  }
  for (const agent of state.agents) {
    const option = document.createElement("option");
    option.value = agent.id;
    option.textContent = agent.name;
    option.selected = agent.id === state.activeId;
    elements.agentSelect.append(option);
  }
}

function renderSkills(selectedPaths = []) {
  elements.skillsList.replaceChildren();
  elements.skillCount.textContent = String(state.skills.length);
  if (state.skills.length === 0) {
    const empty = document.createElement("p");
    empty.className = "empty-skills";
    empty.textContent = state.activeId
      ? "No skills in this agent's folder yet."
      : "Save this agent first to create its private skills folder.";
    elements.skillsList.append(empty);
    return;
  }

  for (const skill of state.skills) {
    const label = document.createElement("label");
    label.className = "skill-item";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.name = "skill";
    checkbox.value = skill.path;
    checkbox.checked = selectedPaths.includes(skill.path);
    const details = document.createElement("span");
    details.className = "skill-details";
    const name = document.createElement("strong");
    name.textContent = skill.name;
    const file = document.createElement("small");
    file.textContent = skill.path;
    details.append(name, file);
    const mark = document.createElement("span");
    mark.className = "skill-check";
    mark.setAttribute("aria-hidden", "true");
    label.append(checkbox, details, mark);
    elements.skillsList.append(label);
  }
}

function renderMessages() {
  const messages = state.messagesByAgent.get(state.activeId) || [];
  elements.chatMessages.replaceChildren();
  elements.chatMessages.setAttribute("aria-busy", String(state.busy));
  if (messages.length === 0) {
    const welcome = document.createElement("div");
    welcome.className = "welcome-card";
    const icon = document.createElement("span");
    icon.className = "welcome-icon";
    icon.textContent = "L";
    const heading = document.createElement("h2");
    heading.textContent = "Make it your own.";
    const text = document.createElement("p");
    text.textContent =
      "Chat with a local model, shape an agent's behavior, and give it skills you control.";
    const hint = document.createElement("span");
    hint.className = "welcome-hint";
    hint.textContent = "Start by sending a message below.";
    welcome.append(icon, heading, text, hint);
    elements.chatMessages.append(welcome);
    return;
  }

  for (const message of messages) {
    const article = document.createElement("article");
    article.className = `message ${message.role}`;
    if (message.animate) {
      article.classList.add("message-enter");
      article.addEventListener("animationend", () => {
        message.animate = false;
      }, { once: true });
    }
    const label = document.createElement("span");
    label.className = "message-label";
    label.textContent = message.role === "user" ? "YOU" : activeAgent()?.name || "AGENT";
    const content = document.createElement("p");
    content.textContent = message.content;
    article.append(label, content);
    elements.chatMessages.append(article);
  }
  if (state.busy) {
    const indicator = document.createElement("article");
    indicator.className = "message assistant message-pending";
    indicator.setAttribute("role", "status");
    indicator.setAttribute("aria-label", "Generating response");
    const label = document.createElement("span");
    label.className = "message-label";
    label.textContent = "GENERATING";
    const activity = document.createElement("div");
    activity.className = "generating-activity";
    const text = document.createElement("span");
    text.textContent = "Generating response";
    const dots = document.createElement("span");
    dots.className = "typing-dots";
    dots.setAttribute("aria-hidden", "true");
    for (let index = 0; index < 3; index += 1) {
      dots.append(document.createElement("span"));
    }
    activity.append(text, dots);
    indicator.append(label, activity);
    elements.chatMessages.append(indicator);
  }
  elements.chatMessages.scrollTop = elements.chatMessages.scrollHeight;
}

async function selectAgent(agent) {
  state.activeId = agent?.id || null;
  elements.agentName.value = agent?.name || "";
  elements.agentInstructions.value = agent?.instructions || DEFAULT_INSTRUCTIONS;
  elements.saveStatus.textContent = "";
  state.skills = [];
  elements.refreshSkills.disabled = !agent?.id;
  elements.skillsHint.textContent = agent?.id
    ? `Add Markdown files under web_app/data/agents/${agent.id}/skills/. Only this agent can use them.`
    : "Save this agent first to create its private skills folder.";
  renderAgentOptions();
  renderSkills(agent?.skill_paths || []);
  renderMessages();
  if (!agent?.id) return;

  try {
    const skills = await requestJson(`/api/skills?agent_id=${encodeURIComponent(agent.id)}`);
    if (state.activeId !== agent.id) return;
    state.skills = skills;
    renderSkills(agent.skill_paths || []);
  } catch (error) {
    if (state.activeId === agent.id) showError(error.message);
  }
}

async function refreshAgentSkills() {
  const agent = activeAgent();
  if (!agent) return;
  elements.refreshSkills.disabled = true;
  try {
    const skills = await requestJson(`/api/skills?agent_id=${encodeURIComponent(agent.id)}`);
    if (state.activeId !== agent.id) return;
    state.skills = skills;
    renderSkills(agent.skill_paths || []);
  } catch (error) {
    if (state.activeId === agent.id) showError(error.message);
  } finally {
    elements.refreshSkills.disabled = !state.activeId;
  }
}

async function refreshModels() {
  elements.refreshModels.disabled = true;
  try {
    const result = await requestJson("/api/models");
    state.models = result.models;
    const savedModel = localStorage.getItem("local-agent-studio:model");
    const modelNames = state.models.map((model) => model.name);
    state.model = modelNames.includes(state.model)
      ? state.model
      : modelNames.includes(savedModel)
        ? savedModel
        : modelNames.includes(result.default)
          ? result.default
          : state.models[0]?.name || null;

    elements.modelSelect.replaceChildren();
    if (state.models.length === 0) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "No local models found";
      elements.modelSelect.append(option);
    } else {
      for (const model of state.models) {
        const option = document.createElement("option");
        const modalities = model.capabilities.filter((capability) =>
          ["vision", "audio"].includes(capability),
        );
        option.value = model.name;
        option.textContent = modalities.length
          ? `${model.name} (${modalities.join(", ")})`
          : model.name;
        option.selected = model.name === state.model;
        elements.modelSelect.append(option);
      }
    }
    elements.modelSelect.disabled = state.models.length === 0;
    if (state.model) {
      localStorage.setItem("local-agent-studio:model", state.model);
      elements.connectionDot.classList.add("online");
      elements.connectionTitle.textContent = "Ollama connected";
      elements.connectionDetail.textContent =
        `${state.models.length} local model${state.models.length === 1 ? "" : "s"} available`;
    } else {
      localStorage.removeItem("local-agent-studio:model");
      elements.connectionDot.classList.remove("online");
      elements.connectionTitle.textContent = "No local models found";
      elements.connectionDetail.textContent = "Pull a model, then refresh";
      showError("No local models found. Run `ollama pull <model>` and refresh the list.");
    }
  } catch (error) {
    state.models = [];
    state.model = null;
    elements.modelSelect.replaceChildren();
    const option = document.createElement("option");
    option.value = "";
    option.textContent = "Ollama unavailable";
    elements.modelSelect.append(option);
    elements.modelSelect.disabled = true;
    elements.connectionDot.classList.remove("online");
    elements.connectionTitle.textContent = "Ollama offline";
    elements.connectionDetail.textContent = "Start Ollama to chat";
    showError(error.message);
  } finally {
    elements.refreshModels.disabled = false;
  }
}

async function loadWorkspace() {
  try {
    const agents = await requestJson("/api/agents");
    state.agents = agents;
    await selectAgent(state.agents[0] || null);
  } catch (error) {
    showError(error.message);
  }
  await refreshModels();
}

async function saveAgent() {
  const name = elements.agentName.value.trim();
  const instructions = elements.agentInstructions.value.trim();
  const skillPaths = [...elements.skillsList.querySelectorAll('input[name="skill"]:checked')]
    .map((checkbox) => checkbox.value);

  try {
    const result = await requestJson("/api/agents", {
      method: "POST",
      body: JSON.stringify({
        id: state.activeId,
        name,
        instructions,
        skill_paths: skillPaths,
      }),
    });
    state.agents = result.agents;
    await selectAgent(result.agent);
    elements.saveStatus.textContent = "Saved";
  } catch (error) {
    showError(error.message);
  }
}

function fileAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = reader.result;
      if (typeof result !== "string" || !result.includes(",")) {
        reject(new Error(`Could not read ${file.name}.`));
        return;
      }
      resolve(result.slice(result.indexOf(",") + 1));
    };
    reader.onerror = () => reject(new Error(`Could not read ${file.name}.`));
    reader.readAsDataURL(file);
  });
}

function waitForMediaEvent(media, eventName) {
  return new Promise((resolve, reject) => {
    const cleanup = () => {
      window.clearTimeout(timeout);
      media.removeEventListener(eventName, onEvent);
      media.removeEventListener("error", onError);
    };
    const onError = () => {
      cleanup();
      reject(new Error("This video could not be decoded by the browser."));
    };
    const onEvent = () => {
      cleanup();
      resolve();
    };
    const timeout = window.setTimeout(() => {
      cleanup();
      reject(new Error("Timed out while reading this video."));
    }, 10000);
    media.addEventListener(eventName, onEvent, { once: true });
    media.addEventListener("error", onError, { once: true });
  });
}

async function extractVideoFrames(file) {
  const url = URL.createObjectURL(file);
  const video = document.createElement("video");
  video.preload = "auto";
  video.muted = true;
  video.playsInline = true;
  try {
    const metadata = waitForMediaEvent(video, "loadedmetadata");
    video.src = url;
    await metadata;
    if (
      !Number.isFinite(video.duration)
      || video.duration <= 0
      || video.videoWidth <= 0
      || video.videoHeight <= 0
    ) {
      throw new Error("This video has no readable duration.");
    }

    const frames = [];
    for (let index = 0; index < 4; index += 1) {
      const time = video.duration * (index + 0.5) / 4;
      const seeked = waitForMediaEvent(video, "seeked");
      video.currentTime = time;
      await seeked;

      const scale = Math.min(1, 1024 / video.videoWidth, 1024 / video.videoHeight);
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
      canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Could not read a video frame.");
      context.drawImage(video, 0, 0, canvas.width, canvas.height);
      frames.push(canvas.toDataURL("image/jpeg", 0.78).split(",")[1]);
    }
    return frames;
  } finally {
    URL.revokeObjectURL(url);
  }
}

function renderPendingAttachments() {
  elements.attachmentList.replaceChildren();
  for (const [index, attachment] of state.pendingAttachments.entries()) {
    const chip = document.createElement("div");
    chip.className = "attachment-chip";
    const name = document.createElement("span");
    name.textContent = `${attachment.type}: ${attachment.name}`;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "remove-attachment";
    remove.textContent = "×";
    remove.setAttribute("aria-label", `Remove ${attachment.name}`);
    remove.addEventListener("click", () => {
      state.pendingAttachments.splice(index, 1);
      renderPendingAttachments();
    });
    chip.append(name, remove);
    elements.attachmentList.append(chip);
  }
}

async function addAttachments(files) {
  if (!state.model) {
    showError("Choose an available local model before attaching files.");
    return;
  }

  for (const file of files) {
    if (state.pendingAttachments.length >= 5) {
      showError("Attach up to five files per message.");
      break;
    }
    const lastDot = file.name.lastIndexOf(".");
    const extension = lastDot < 0 ? "" : file.name.slice(lastDot).toLowerCase();
    try {
      if (
        file.type.startsWith("image/")
        || [".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"].includes(extension)
      ) {
        if (!modelSupports("vision")) {
          throw new Error("The selected model does not support image input.");
        }
        if (file.size > 6_000_000) {
          throw new Error("Images must be 6 MB or smaller.");
        }
        const imageCount = state.pendingAttachments.reduce(
          (total, item) => total + (item.images?.length || 0),
          0,
        );
        if (imageCount >= MAX_IMAGE_COUNT) {
          throw new Error("Attach up to four images or video frames per message.");
        }
        const image = await fileAsBase64(file);
        if (
          base64ByteSize(image) > MAX_IMAGE_BYTES
          || pendingImageBytes() + base64ByteSize(image) > MAX_TOTAL_IMAGE_BYTES
        ) {
          throw new Error("Image attachments must be 6 MB each and 12 MB total or smaller.");
        }
        state.pendingAttachments.push({
          type: "image",
          name: file.name,
          images: [image],
        });
      } else if (
        file.type.startsWith("video/")
        || [".mp4", ".mov", ".webm", ".m4v"].includes(extension)
      ) {
        if (!modelSupports("vision")) {
          throw new Error("The selected model does not support video frame input.");
        }
        if (file.size > 100_000_000) {
          throw new Error("Videos must be 100 MB or smaller.");
        }
        const imageCount = state.pendingAttachments.reduce(
          (total, item) => total + (item.images?.length || 0),
          0,
        );
        if (imageCount + 4 > MAX_IMAGE_COUNT) {
          throw new Error("A video uses all four available image frames for this message.");
        }
        const frames = await extractVideoFrames(file);
        const frameBytes = frames.map(base64ByteSize);
        if (
          frameBytes.some((size) => size > MAX_IMAGE_BYTES)
          || pendingImageBytes() + frameBytes.reduce((total, size) => total + size, 0)
            > MAX_TOTAL_IMAGE_BYTES
        ) {
          throw new Error("Video frames exceed the image attachment size limit.");
        }
        state.pendingAttachments.push({
          type: "video",
          name: file.name,
          images: frames,
        });
      } else if (file.type.startsWith("audio/") || extension === ".wav") {
        if (!modelSupports("audio")) {
          throw new Error("The selected model does not support audio input.");
        }
        if (extension !== ".wav") {
          throw new Error("Audio transcription currently supports WAV files.");
        }
        if (file.size > 20_000_000) {
          throw new Error("WAV audio must be 20 MB or smaller.");
        }
        const result = await requestJson("/api/transcribe", {
          method: "POST",
          body: JSON.stringify({
            model: state.model,
            filename: file.name,
            audio_base64: await fileAsBase64(file),
          }),
        });
        state.pendingAttachments.push({
          type: "audio transcript",
          name: file.name,
          text: result.text,
        });
      } else if (extension === ".pdf" || extension === ".docx") {
        if (file.size > 20_000_000) {
          throw new Error("Documents must be 20 MB or smaller.");
        }
        const result = await requestJson("/api/extract", {
          method: "POST",
          body: JSON.stringify({
            filename: file.name,
            document_base64: await fileAsBase64(file),
          }),
        });
        const existingText = state.pendingAttachments.reduce(
          (total, item) => total + (item.text?.length || 0),
          0,
        );
        if (result.text.length + existingText > 80_000) {
          throw new Error("Attached text must total 80,000 characters or fewer.");
        }
        state.pendingAttachments.push({ type: "document", name: file.name, text: result.text });
      } else if (TEXT_FILE_EXTENSIONS.has(extension)) {
        if (file.size > 1_000_000) {
          throw new Error("Text files must be 1 MB or smaller.");
        }
        const text = await file.text();
        const existingText = state.pendingAttachments.reduce(
          (total, item) => total + (item.text?.length || 0),
          0,
        );
        if (text.length + existingText > 80_000) {
          throw new Error("Attached text must total 80,000 characters or fewer.");
        }
        state.pendingAttachments.push({ type: "file", name: file.name, text });
      } else {
        throw new Error(`Unsupported file type: ${file.name}`);
      }
    } catch (error) {
      showError(error.message);
    }
  }
  renderPendingAttachments();
}

async function sendMessage(event) {
  event.preventDefault();
  if (state.busy) return;
  const text = elements.messageInput.value.trim();
  if ((!text && state.pendingAttachments.length === 0) || !state.activeId) {
    if (!state.activeId) showError("Create or select an agent first.");
    return;
  }
  if (!state.model) {
    showError("Choose an available local model first.");
    return;
  }
  const attachments = [...state.pendingAttachments];
  const images = attachments.flatMap((attachment) => attachment.images || []);
  if (images.length > MAX_IMAGE_COUNT) {
    showError("Attach up to four images or video frames per message.");
    return;
  }
  if (images.reduce((total, image) => total + base64ByteSize(image), 0) > MAX_TOTAL_IMAGE_BYTES) {
    showError("Image attachments must total 12 MB or less per message.");
    return;
  }
  if (images.length && !modelSupports("vision")) {
    showError("The selected model does not support image input.");
    return;
  }

  let content = text;
  for (const attachment of attachments) {
    if (attachment.text) {
      content += `\n\n[${attachment.type}: ${attachment.name}]\n${attachment.text}`;
    } else {
      content += `\n\n[Attached ${attachment.type}: ${attachment.name}]`;
    }
  }
  if (!content.trim()) content = "Please analyze the attached files.";
  if (content.length > 100_000) {
    showError("Message and attached text must total 100,000 characters or fewer.");
    return;
  }

  const messages = state.messagesByAgent.get(state.activeId) || [];
  const message = { role: "user", content };
  if (images.length) message.images = images;
  messages.push(message);
  state.messagesByAgent.set(state.activeId, messages);
  elements.messageInput.value = "";
  state.pendingAttachments = [];
  renderPendingAttachments();
  state.busy = true;
  elements.sendButton.disabled = true;
  elements.sendButton.innerHTML = '<span class="button-spinner" aria-hidden="true"></span> Generating';
  renderMessages();

  try {
    const requestMessages = messages.map((item) => {
      if (!modelSupports("vision") && item.images) {
        return { role: item.role, content: item.content };
      }
      return item;
    });
    let requestImageBytes = requestMessages.reduce(
      (total, item) =>
        total + (item.images || []).reduce((size, image) => size + base64ByteSize(image), 0),
      0,
    );
    for (let index = 0; index < requestMessages.length - 1 && requestImageBytes > MAX_TOTAL_IMAGE_BYTES; index += 1) {
      const item = requestMessages[index];
      if (!item.images) continue;
      requestImageBytes -= item.images.reduce((size, image) => size + base64ByteSize(image), 0);
      delete item.images;
    }
    const result = await requestJson("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        agent_id: state.activeId,
        model: state.model,
        messages: requestMessages,
      }),
    });
    messages.push({ role: "assistant", content: result.text, animate: true });
  } catch (error) {
    messages.pop();
    state.pendingAttachments = attachments;
    renderPendingAttachments();
    if (!elements.messageInput.value) elements.messageInput.value = text;
    showError(error.message);
  } finally {
    state.busy = false;
    elements.sendButton.disabled = false;
    elements.sendButton.innerHTML = 'Send <span aria-hidden="true">↗</span>';
    renderMessages();
  }
}

setSidebarVisibility(localStorage.getItem("local-agent-studio:sidebar") !== "hidden", false);
setAgentPanelVisibility(localStorage.getItem("local-agent-studio:agent-panel") !== "hidden", false);

elements.sidebarToggle.addEventListener("click", () => {
  setSidebarVisibility(!state.sidebarVisible);
});
elements.agentPanelToggle.addEventListener("click", () => {
  setAgentPanelVisibility(!state.agentPanelVisible);
});
refreshSystemMetrics();
window.setInterval(refreshSystemMetrics, 3000);
elements.agentSelect.addEventListener("change", async () => {
  const agent = state.agents.find((item) => item.id === elements.agentSelect.value);
  await selectAgent(agent || null);
});

elements.newAgent.addEventListener("click", async () => {
  await selectAgent({
    id: null,
    name: "",
    instructions: DEFAULT_INSTRUCTIONS,
    skill_paths: [],
  });
  state.activeId = null;
  renderAgentOptions();
  elements.agentName.focus();
});

elements.saveAgent.addEventListener("click", saveAgent);
elements.refreshSkills.addEventListener("click", refreshAgentSkills);
elements.modelSelect.addEventListener("change", () => {
  state.model = elements.modelSelect.value || null;
  if (state.model) localStorage.setItem("local-agent-studio:model", state.model);
});
elements.refreshModels.addEventListener("click", refreshModels);
elements.attachButton.addEventListener("click", () => elements.fileInput.click());
elements.fileInput.addEventListener("change", async () => {
  await addAttachments([...elements.fileInput.files]);
  elements.fileInput.value = "";
});
elements.chatForm.addEventListener("submit", sendMessage);
elements.messageInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    elements.chatForm.requestSubmit();
  }
});

loadWorkspace();
