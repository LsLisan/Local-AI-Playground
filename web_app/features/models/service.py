from typing import Any

from web_app.core import ollama


def validate_name(model: Any) -> str:
    if not isinstance(model, str) or not model.strip() or len(model) > 200:
        raise ValueError("Choose a local model from the model list.")
    return model.strip()


def parse_local_models(response: dict[str, Any]) -> list[dict[str, Any]]:
    models = response.get("models")
    if not isinstance(models, list):
        raise RuntimeError("Ollama returned an invalid model list.")

    available = []
    seen = set()
    for model in models:
        if not isinstance(model, dict) or not isinstance(model.get("name"), str):
            continue
        name = model["name"]
        if not name or name in seen:
            continue
        capabilities = model.get("capabilities", [])
        if not isinstance(capabilities, list):
            capabilities = []
        seen.add(name)
        available.append(
            {
                "name": name,
                "capabilities": [
                    capability
                    for capability in capabilities
                    if isinstance(capability, str)
                ],
            }
        )
    return available


def available_models() -> list[dict[str, Any]]:
    return parse_local_models(ollama.request("/api/tags"))


def running_models() -> list[str]:
    response = ollama.request("/api/ps")
    models = response.get("models")
    if not isinstance(models, list):
        raise RuntimeError("Ollama returned an invalid running model list.")
    return [
        model["name"]
        for model in models
        if isinstance(model, dict) and isinstance(model.get("name"), str)
    ]


def validate_available_model(model_name: str) -> dict[str, Any]:
    model_name = validate_name(model_name)
    selected_model = next(
        (model for model in available_models() if model["name"] == model_name),
        None,
    )
    if selected_model is None:
        raise ValueError(
            "That model is no longer installed. Refresh the model list and choose another."
        )
    return selected_model


def start_model(model_name: str) -> None:
    selected_model = validate_available_model(model_name)
    response = ollama.request(
        "/api/generate",
        {"model": selected_model["name"], "stream": False, "keep_alive": -1},
    )
    if isinstance(response.get("error"), str):
        raise RuntimeError(response["error"])


def stop_model(model_name: str) -> None:
    selected_model = validate_available_model(model_name)
    response = ollama.request(
        "/api/generate",
        {"model": selected_model["name"], "stream": False, "keep_alive": 0},
    )
    if isinstance(response.get("error"), str):
        raise RuntimeError(response["error"])
