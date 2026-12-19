import { elements } from "../core/dom.js";
import { requestJson, showError } from "../core/api.js";
import { state } from "../core/state.js";

export function selectedModel() {
  return state.models.find((model) => model.name === state.model) || null;
}

export function modelSupports(capability) {
  return selectedModel()?.capabilities.includes(capability) || false;
}

export async function refreshModels() {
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

export function initializeModelPicker() {
  elements.modelSelect.addEventListener("change", () => {
    state.model = elements.modelSelect.value || null;
    if (state.model) localStorage.setItem("local-agent-studio:model", state.model);
  });
  elements.refreshModels.addEventListener("click", refreshModels);
}
