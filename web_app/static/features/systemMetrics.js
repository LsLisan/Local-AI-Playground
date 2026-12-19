import { elements } from "../core/dom.js";
import { requestJson } from "../core/api.js";

let refreshInProgress = false;

function formatPercent(value) {
  return typeof value === "number" && Number.isFinite(value)
    ? `${Math.round(value)}%`
    : "N/A";
}

function formatMemory(usedBytes, totalBytes) {
  if (
    typeof usedBytes !== "number" ||
    typeof totalBytes !== "number" ||
    !Number.isFinite(usedBytes) ||
    !Number.isFinite(totalBytes) ||
    totalBytes <= 0
  ) {
    return "N/A";
  }
  const gib = 1024 ** 3;
  return `${(usedBytes / gib).toFixed(1)} / ${(totalBytes / gib).toFixed(1)} GiB`;
}

function updateMeter(track, meter, value) {
  const available = typeof value === "number" && Number.isFinite(value);
  const boundedValue = available ? Math.max(0, Math.min(100, value)) : 0;
  meter.style.width = `${boundedValue}%`;
  track.setAttribute("aria-valuenow", String(Math.round(boundedValue)));
  track.setAttribute("aria-valuetext", available ? formatPercent(value) : "Unavailable");
}

function renderMetrics(metrics) {
  const memoryPercent = metrics.memory.percent;
  const gpu = metrics.gpu;
  const vramPercent =
    gpu.memory_used_bytes !== null &&
    gpu.memory_total_bytes !== null &&
    gpu.memory_total_bytes > 0
      ? gpu.memory_used_bytes / gpu.memory_total_bytes * 100
      : null;

  elements.cpuUsage.textContent = formatPercent(metrics.cpu_percent);
  updateMeter(elements.cpuTrack, elements.cpuMeter, metrics.cpu_percent);
  elements.ramUsage.textContent = formatMemory(
    metrics.memory.used_bytes,
    metrics.memory.total_bytes,
  );
  updateMeter(elements.ramTrack, elements.ramMeter, memoryPercent);
  elements.gpuName.textContent = gpu.name || "GPU metrics unavailable";
  elements.gpuUsage.textContent = formatPercent(gpu.utilization_percent);
  updateMeter(elements.gpuTrack, elements.gpuMeter, gpu.utilization_percent);
  elements.vramUsage.textContent = formatMemory(
    gpu.memory_used_bytes,
    gpu.memory_total_bytes,
  );
  updateMeter(elements.vramTrack, elements.vramMeter, vramPercent);
  elements.resourceStatus.textContent = gpu.available ? "LIVE" : "PARTIAL";
  elements.resourceDetail.textContent = gpu.detail;
}

async function refreshMetrics() {
  if (refreshInProgress) return;
  refreshInProgress = true;
  try {
    renderMetrics(await requestJson("/api/metrics"));
  } catch (error) {
    elements.resourceStatus.textContent = "UNAVAILABLE";
    elements.resourceDetail.textContent = `Could not read system metrics: ${error.message}`;
  } finally {
    refreshInProgress = false;
  }
}

export function initializeSystemMetrics() {
  refreshMetrics();
  window.setInterval(refreshMetrics, 3000);
}
