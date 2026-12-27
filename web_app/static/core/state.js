export const DEFAULT_INSTRUCTIONS =
  "You are a helpful assistant. Be clear, accurate, and concise.";

export const TEXT_FILE_EXTENSIONS = new Set([
  ".txt", ".md", ".csv", ".json", ".py", ".js", ".ts", ".html",
  ".css", ".xml", ".yaml", ".yml", ".toml", ".log", ".ini", ".sql",
  ".sh", ".ps1",
]);

export const MAX_IMAGE_COUNT = 4;
export const MAX_IMAGE_BYTES = 6_000_000;
export const MAX_TOTAL_IMAGE_BYTES = 12_000_000;

export const state = {
  agents: [],
  skills: [],
  models: [],
  runningModels: [],
  model: null,
  activeId: null,
  messagesByAgent: new Map(),
  pendingAttachments: [],
  busy: false,
};
