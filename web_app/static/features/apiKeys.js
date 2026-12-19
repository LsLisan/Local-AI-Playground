import { elements } from "../core/dom.js";
import { requestJson, showError } from "../core/api.js";

let keyConfigured = false;
let requestInProgress = false;

async function refreshStatus() {
  elements.apiKeyStatus.textContent = "Checking local API key status...";
  try {
    const result = await requestJson("/api/settings/api-key");
    keyConfigured = result.configured;
    elements.generateApiKey.textContent = keyConfigured
      ? "Generate replacement key"
      : "Generate local API key";
    elements.revokeApiKey.hidden = !keyConfigured;
    elements.apiKeyStatus.textContent = keyConfigured
      ? "A key is configured. Its value is never saved in the browser; generate a replacement if you no longer have it."
      : "No local API key has been generated.";
  } catch (error) {
    elements.apiKeyStatus.textContent = "Could not read the API key status.";
    showError(error.message);
  }
}

async function generateKey() {
  if (requestInProgress) return;
  requestInProgress = true;
  elements.generateApiKey.disabled = true;
  elements.revokeApiKey.disabled = true;
  try {
    const result = await requestJson("/api/settings/api-key", { method: "POST" });
    if (typeof result.api_key !== "string" || !result.api_key) {
      throw new Error("The server did not return an API key.");
    }
    keyConfigured = true;
    elements.apiKeyValue.value = result.api_key;
    elements.apiKeyDisplay.hidden = false;
    elements.apiKeyStatus.textContent = "Key generated. Copy it now; it will not be shown again.";
    elements.generateApiKey.textContent = "Generate replacement key";
    elements.revokeApiKey.hidden = false;
  } catch (error) {
    showError(error.message);
  } finally {
    requestInProgress = false;
    elements.generateApiKey.disabled = false;
    elements.revokeApiKey.disabled = false;
  }
}

async function copyKey() {
  if (!elements.apiKeyValue.value) return;
  try {
    await navigator.clipboard.writeText(elements.apiKeyValue.value);
    elements.apiKeyStatus.textContent = "API key copied to clipboard.";
  } catch (error) {
    showError(`Could not copy the API key: ${error.message}`);
  }
}

async function revokeKey() {
  if (requestInProgress || !keyConfigured) return;
  requestInProgress = true;
  elements.generateApiKey.disabled = true;
  elements.revokeApiKey.disabled = true;
  try {
    await requestJson("/api/settings/api-key", { method: "DELETE" });
    keyConfigured = false;
    elements.apiKeyValue.value = "";
    elements.apiKeyDisplay.hidden = true;
    elements.apiKeyStatus.textContent = "API key revoked.";
    elements.generateApiKey.textContent = "Generate local API key";
    elements.revokeApiKey.hidden = true;
  } catch (error) {
    showError(error.message);
  } finally {
    requestInProgress = false;
    elements.generateApiKey.disabled = false;
    elements.revokeApiKey.disabled = false;
  }
}

export function initializeApiKeySettings() {
  elements.openApiSettings.addEventListener("click", () => {
    elements.apiSettingsDialog.showModal();
    refreshStatus();
  });
  elements.closeApiSettings.addEventListener("click", () => {
    elements.apiSettingsDialog.close();
  });
  elements.apiSettingsDialog.addEventListener("close", () => {
    elements.apiKeyValue.value = "";
    elements.apiKeyDisplay.hidden = true;
  });
  elements.generateApiKey.addEventListener("click", generateKey);
  elements.copyApiKey.addEventListener("click", copyKey);
  elements.revokeApiKey.addEventListener("click", revokeKey);
}
