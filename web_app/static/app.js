import { loadAgents, initializeAgents } from "./features/agents.js";
import { initializeApiKeySettings } from "./features/apiKeys.js";
import { initializeAttachments } from "./features/attachments.js";
import { initializeChat, renderMessages } from "./features/chat.js";
import { initializeModelPicker, modelSupports, refreshModels } from "./features/models.js";
import { initializePanels } from "./features/panels.js";
import { initializeSystemMetrics } from "./features/systemMetrics.js";

initializePanels();
initializeApiKeySettings();
initializeSystemMetrics();
initializeModelPicker();
initializeAttachments(modelSupports);
initializeChat();
initializeAgents(renderMessages);

await loadAgents();
await refreshModels();
