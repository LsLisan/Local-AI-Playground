import { elements } from "../core/dom.js";
import { requestJson, showError } from "../core/api.js";
import { state } from "../core/state.js";

let modelActionBusy = false;
let pendingModelAction = null;

export function selectedModel() {
  return state.models.find((model) => model.name === state.model) || null;
}

export function modelSupports(capability) {
  return selectedModel()?.capabilities.includes(capability) || false;
}

export function updateModelControls() {
  const hasModel = Boolean(state.model);
  const busy = modelActionBusy || state.busy;
  const running = state.runningModels.includes(state.model);
  elements.modelStatus.textContent = pendingModelAction
    ? pendingModelAction === "start"
      ? "Starting..."
      : "Stopping..."
    : !hasModel
      ? "No model"
      : running
        ? "Running"
        : "Stopped";
  elements.modelToggle.textContent = pendingModelAction
    ? pendingModelAction === "start"
      ? "Starting..."
      : "Stopping..."
    : running
      ? "Stop model"
      : "Start model";
  elements.modelToggle.title = running
    ? "Unload the selected model and free memory"
    : "Keep the selected model loaded until stopped";
  elements.modelToggle.disabled = !hasModel || busy;
}

export async function refreshModelStatus() {
  try {
    const result = await requestJson("/api/models/status");
    if (!Array.isArray(result.running_models)) {
      throw new Error("Ollama returned an invalid running model list.");
    }
    state.runningModels = result.running_models;
    updateModelControls();
  } catch (error) {
    showError(error.message);
  }
}

export async function refreshModels() {
  elements.refreshModels.disabled = true;
  try {
    const result = await requestJson("/api/models");
    if (!Array.isArray(result.running_models)) {
      throw new Error("Ollama returned an invalid running model list.");
    }
    state.models = result.models;
    state.runningModels = result.running_models;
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
    updateModelControls();
  } catch (error) {
    state.models = [];
    state.runningModels = [];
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
    updateModelControls();
    showError(error.message);
  } finally {
    elements.refreshModels.disabled = false;
  }
}

async function setModelRunning(action) {
  if (!state.model || modelActionBusy) return;
  const modelName = state.model;
  modelActionBusy = true;
  pendingModelAction = action;
  updateModelControls();
  try {
    await requestJson(`/api/models/${action}`, {
      method: "POST",
      body: JSON.stringify({ model: modelName }),
    });
    if (action === "start" && !state.runningModels.includes(modelName)) {
      state.runningModels.push(modelName);
    } else if (action === "stop") {
      state.runningModels = state.runningModels.filter((name) => name !== modelName);
    }
  } catch (error) {
    showError(error.message);
  } finally {
    modelActionBusy = false;
    pendingModelAction = null;
    updateModelControls();
  }
}

export function initializeModelPicker() {
  elements.modelSelect.addEventListener("change", () => {
    state.model = elements.modelSelect.value || null;
    if (state.model) localStorage.setItem("local-agent-studio:model", state.model);
    updateModelControls();
    void refreshModelStatus();
  });
  elements.refreshModels.addEventListener("click", refreshModels);
  elements.modelToggle.addEventListener("click", () => {
    const action = state.runningModels.includes(state.model) ? "stop" : "start";
    void setModelRunning(action);
  });
  window.addEventListener("focus", refreshModelStatus);
}
