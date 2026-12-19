import { elements } from "../core/dom.js";

const state = {
  sidebarVisible: true,
  agentPanelVisible: true,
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

export function initializePanels() {
  setSidebarVisibility(localStorage.getItem("local-agent-studio:sidebar") !== "hidden", false);
  setAgentPanelVisibility(
    localStorage.getItem("local-agent-studio:agent-panel") !== "hidden",
    false,
  );
  elements.sidebarToggle.addEventListener("click", () => {
    setSidebarVisibility(!state.sidebarVisible);
  });
  elements.agentPanelToggle.addEventListener("click", () => {
    setAgentPanelVisibility(!state.agentPanelVisible);
  });
}
