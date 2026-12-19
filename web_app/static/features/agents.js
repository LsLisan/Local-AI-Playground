import { elements } from "../core/dom.js";
import { requestJson, showError } from "../core/api.js";
import { DEFAULT_INSTRUCTIONS, state } from "../core/state.js";

let renderChatMessages = () => {};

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
  renderChatMessages();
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
  const agent = state.agents.find((item) => item.id === state.activeId);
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

export async function loadAgents() {
  try {
    state.agents = await requestJson("/api/agents");
    await selectAgent(state.agents[0] || null);
  } catch (error) {
    showError(error.message);
  }
}

export function initializeAgents(renderMessages) {
  renderChatMessages = renderMessages;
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
}
