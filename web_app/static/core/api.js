import { elements } from "./dom.js";

export async function requestJson(url, options = {}) {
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

export function showError(message) {
  elements.toast.textContent = message;
  elements.toast.classList.add("visible");
  window.clearTimeout(showError.timeout);
  showError.timeout = window.setTimeout(() => {
    elements.toast.classList.remove("visible");
  }, 6000);
}
