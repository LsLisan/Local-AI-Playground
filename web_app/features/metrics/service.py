from __future__ import annotations

import csv
import io
import subprocess
from typing import Any

import psutil


def unavailable_gpu_metrics(detail: str) -> dict[str, Any]:
    return {
        "available": False,
        "name": None,
        "utilization_percent": None,
        "memory_used_bytes": None,
        "memory_total_bytes": None,
        "detail": detail,
    }


def parse_nvidia_smi_output(output: str) -> dict[str, Any]:
    rows = [row for row in csv.reader(io.StringIO(output), skipinitialspace=True) if row]
    if not rows:
        return unavailable_gpu_metrics("nvidia-smi did not report a GPU.")

    fields = rows[0]
    if len(fields) != 4:
        raise RuntimeError("nvidia-smi returned an unexpected GPU metrics format.")

    name = fields[0].strip()
    if not name:
        return unavailable_gpu_metrics("nvidia-smi did not report a GPU name.")

    def parse_optional_number(value: str) -> float | None:
        if value.strip().upper() == "N/A":
            return None
        try:
            return float(value)
        except ValueError as error:
            raise RuntimeError("nvidia-smi returned a non-numeric GPU metric.") from error

    utilization = parse_optional_number(fields[1])
    memory_used_mib = parse_optional_number(fields[2])
    memory_total_mib = parse_optional_number(fields[3])
    if utilization is not None and not 0 <= utilization <= 100:
        raise RuntimeError("nvidia-smi returned an invalid GPU utilization value.")
    if any(value is not None and value < 0 for value in (memory_used_mib, memory_total_mib)):
        raise RuntimeError("nvidia-smi returned an invalid VRAM value.")

    return {
        "available": True,
        "name": name,
        "utilization_percent": utilization,
        "memory_used_bytes": (
            int(memory_used_mib * 1024 * 1024) if memory_used_mib is not None else None
        ),
        "memory_total_bytes": (
            int(memory_total_mib * 1024 * 1024) if memory_total_mib is not None else None
        ),
        "detail": "GPU metrics provided by nvidia-smi.",
    }


def read_gpu_metrics() -> dict[str, Any]:
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            text=True,
            timeout=2,
        )
    except FileNotFoundError:
        return unavailable_gpu_metrics(
            "nvidia-smi is not installed; GPU and VRAM metrics are unavailable."
        )
    except subprocess.TimeoutExpired:
        return unavailable_gpu_metrics("nvidia-smi did not respond before the timeout.")
    except OSError as error:
        return unavailable_gpu_metrics(f"Could not run nvidia-smi: {error}")

    if result.returncode != 0:
        detail = result.stderr.strip() or f"nvidia-smi exited with code {result.returncode}."
        return unavailable_gpu_metrics(detail[:240])
    try:
        return parse_nvidia_smi_output(result.stdout)
    except RuntimeError as error:
        return unavailable_gpu_metrics(str(error))


def read_system_metrics() -> dict[str, Any]:
    try:
        cpu_percent = psutil.cpu_percent(interval=0.1)
        memory = psutil.virtual_memory()
    except psutil.Error as error:
        raise RuntimeError(f"Could not read system CPU or memory usage: {error}") from error

    return {
        "cpu_percent": cpu_percent,
        "memory": {
            "percent": memory.percent,
            "used_bytes": memory.used,
            "total_bytes": memory.total,
        },
        "gpu": read_gpu_metrics(),
    }
