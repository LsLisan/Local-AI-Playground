import { elements } from "../core/dom.js";
import { requestJson, showError } from "../core/api.js";
import {
  MAX_IMAGE_COUNT,
  MAX_IMAGE_BYTES,
  MAX_TOTAL_IMAGE_BYTES,
  TEXT_FILE_EXTENSIONS,
  state,
} from "../core/state.js";

let supportsCapability = () => false;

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

export function renderPendingAttachments() {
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

export async function addAttachments(files) {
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
        if (!supportsCapability("vision")) {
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
        if (!supportsCapability("vision")) {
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
        if (!supportsCapability("audio")) {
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

export function initializeAttachments(modelSupports) {
  supportsCapability = modelSupports;
  elements.fileInput.addEventListener("change", async () => {
    await addAttachments([...elements.fileInput.files]);
    elements.fileInput.value = "";
  });
}
