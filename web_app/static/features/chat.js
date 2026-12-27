import { elements } from "../core/dom.js";
import { showError } from "../core/api.js";
import {
  MAX_IMAGE_COUNT,
  MAX_TOTAL_IMAGE_BYTES,
  state,
} from "../core/state.js";
import {
  modelSupports,
  refreshModelStatus,
  updateModelControls,
} from "./models.js";
import { addAttachments, renderPendingAttachments } from "./attachments.js";

function base64ByteSize(data) {
  const padding = data.endsWith("==") ? 2 : data.endsWith("=") ? 1 : 0;
  return Math.floor(data.length * 3 / 4) - padding;
}

function appendPlainText(container, text) {
  if (!text.trim()) return;
  const paragraph = document.createElement("p");
  paragraph.className = "message-text";
  paragraph.textContent = text;
  container.append(paragraph);
}

function renderAssistantContent(container, text) {
  const codeFence = /^```([^\r\n`]*)\r?\n([\s\S]*?)^```[ \t]*$/gm;
  let cursor = 0;
  let match;
  while ((match = codeFence.exec(text)) !== null) {
    appendPlainText(container, text.slice(cursor, match.index));
    const code = match[2].replace(/\r?\n$/, "");
    const block = document.createElement("section");
    block.className = "code-block";
    const toolbar = document.createElement("div");
    toolbar.className = "code-toolbar";
    const language = document.createElement("span");
    language.className = "code-language";
    language.textContent = match[1].trim() || "CODE";
    const copyButton = document.createElement("button");
    copyButton.className = "code-copy";
    copyButton.type = "button";
    copyButton.textContent = "Copy";
    copyButton.setAttribute("aria-label", "Copy code");
    copyButton.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(code);
        copyButton.textContent = "Copied!";
      } catch (error) {
        showError(`Could not copy code: ${error.message}`);
      }
    });
    toolbar.append(language, copyButton);
    const pre = document.createElement("pre");
    const codeElement = document.createElement("code");
    codeElement.textContent = code;
    pre.append(codeElement);
    block.append(toolbar, pre);
    container.append(block);
    cursor = codeFence.lastIndex;
  }
  appendPlainText(container, text.slice(cursor));
}

async function streamChatResponse(payload, onText) {
  const response = await fetch("/api/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const data = await response.json();
    throw new Error(data.error || `Request failed (${response.status}).`);
  }
  if (!response.body) throw new Error("The browser could not read the response stream.");

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let completed = false;
  const processLine = (line) => {
    if (!line.trim()) return;
    const event = JSON.parse(line);
    if (typeof event.error === "string") throw new Error(event.error);
    if (typeof event.text === "string") onText(event.text);
    if (event.done === true) completed = true;
  };
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) processLine(line);
      if (done) break;
    }
    if (buffer.trim()) processLine(buffer);
  } finally {
    reader.releaseLock();
  }
  if (!completed) throw new Error("The response stream ended before generation finished.");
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

  let streamingContent = null;
  for (const message of messages) {
    const article = document.createElement("article");
    article.className = `message ${message.role}`;
    if (message.streaming) article.classList.add("message-streaming");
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
    const content = document.createElement("div");
    content.className = "message-content";
    if (message.role === "assistant" && !message.streaming) {
      renderAssistantContent(content, message.content);
    } else {
      content.textContent = message.content;
    }
    if (message.streaming) streamingContent = content;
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
  return streamingContent;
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
  updateModelControls();
  elements.sendButton.disabled = true;
  elements.sendButton.innerHTML = '<span class="button-spinner" aria-hidden="true"></span> Generating';
  renderMessages();

  let assistantMessage;
  try {
    const requestModel = state.model;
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
    assistantMessage = { role: "assistant", content: "", animate: true, streaming: true };
    messages.push(assistantMessage);
    const assistantContent = renderMessages();
    const streamingText = document.createTextNode("");
    if (assistantContent) assistantContent.append(streamingText);
    await streamChatResponse(
      {
        agent_id: state.activeId,
        model: requestModel,
        messages: requestMessages,
      },
      (text) => {
        assistantMessage.content += text;
        elements.chatMessages.querySelector(".message-pending")?.remove();
        streamingText.appendData(text);
        elements.chatMessages.scrollTop = elements.chatMessages.scrollHeight;
      },
    );
    assistantMessage.streaming = false;
    if (!state.runningModels.includes(requestModel)) {
      state.runningModels.push(requestModel);
    }
  } catch (error) {
    if (assistantMessage) messages.pop();
    messages.pop();
    state.pendingAttachments = attachments;
    renderPendingAttachments();
    if (!elements.messageInput.value) elements.messageInput.value = text;
    showError(error.message);
  } finally {
    state.busy = false;
    updateModelControls();
    elements.sendButton.disabled = false;
    elements.sendButton.innerHTML = 'Send <span aria-hidden="true">↗</span>';
    renderMessages();
    if (assistantMessage && !assistantMessage.streaming) {
      void refreshModelStatus();
    }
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
