import { elements } from "../core/dom.js";
import { requestJson, showError } from "../core/api.js";
import {
  MAX_IMAGE_COUNT,
  MAX_TOTAL_IMAGE_BYTES,
  state,
} from "../core/state.js";
import { modelSupports } from "./models.js";
import { addAttachments, renderPendingAttachments } from "./attachments.js";

function base64ByteSize(data) {
  const padding = data.endsWith("==") ? 2 : data.endsWith("=") ? 1 : 0;
  return Math.floor(data.length * 3 / 4) - padding;
}

export function renderMessages() {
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
    const agent = state.agents.find((item) => item.id === state.activeId);
    label.textContent = message.role === "user" ? "YOU" : agent?.name || "AGENT";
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
    for (
      let index = 0;
      index < requestMessages.length - 1 && requestImageBytes > MAX_TOTAL_IMAGE_BYTES;
      index += 1
    ) {
      const item = requestMessages[index];
      if (!item.images) continue;
      requestImageBytes -= item.images.reduce(
        (size, image) => size + base64ByteSize(image),
        0,
      );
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

export function initializeChat() {
  elements.chatForm.addEventListener("submit", sendMessage);
  elements.messageInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      elements.chatForm.requestSubmit();
    }
  });
  elements.attachButton.addEventListener("click", () => elements.fileInput.click());
}
