import base64
import binascii
from typing import Any, Iterator

from web_app.core import ollama
from web_app.features.agents import service as agent_service
from web_app.features.models import service as models


MAX_MESSAGES = 50
MAX_MESSAGE_CHARS = 100_000
MAX_IMAGES_PER_MESSAGE = 4
MAX_IMAGE_BYTES = 6_000_000
MAX_TOTAL_IMAGE_BYTES = 12_000_000


def validate_messages(messages: Any) -> list[dict[str, Any]]:
    if not isinstance(messages, list) or not messages or len(messages) > MAX_MESSAGES:
        raise ValueError(f"Send between 1 and {MAX_MESSAGES} chat messages.")

    validated: list[dict[str, Any]] = []
    total_image_bytes = 0
    for message in messages:
        if (
            not isinstance(message, dict)
            or message.get("role") not in {"user", "assistant"}
            or not isinstance(message.get("content"), str)
            or not message["content"].strip()
            or len(message["content"]) > MAX_MESSAGE_CHARS
        ):
            raise ValueError(
                "Each message must have a user or assistant role and non-empty text."
            )
        item: dict[str, Any] = {
            "role": message["role"],
            "content": message["content"],
        }
        images = message.get("images", [])
        if not isinstance(images, list) or len(images) > MAX_IMAGES_PER_MESSAGE:
            raise ValueError(
                f"Attach no more than {MAX_IMAGES_PER_MESSAGE} images per message."
            )
        if images and message["role"] != "user":
            raise ValueError("Images can only be attached to user messages.")
        for image in images:
            if not isinstance(image, str):
                raise ValueError("Image attachments must be base64-encoded.")
            try:
                image_bytes = base64.b64decode(image, validate=True)
            except (binascii.Error, ValueError) as error:
                raise ValueError(
                    "An image attachment is not valid base64 data."
                ) from error
            if len(image_bytes) > MAX_IMAGE_BYTES:
                raise ValueError("Each image must be 6 MB or smaller.")
            total_image_bytes += len(image_bytes)
            if total_image_bytes > MAX_TOTAL_IMAGE_BYTES:
                raise ValueError(
                    "Image attachments must total 12 MB or less per chat request."
                )
        if images:
            item["images"] = images
        validated.append(item)

    if validated[-1]["role"] != "user":
        raise ValueError("The last chat message must be from the user.")
    return validated


def generate_response(
    agent_id: str, model_name: str, raw_messages: Any
) -> dict[str, str]:
    agent = next(
        (item for item in agent_service.load_agents() if item["id"] == agent_id),
        None,
    )
    if agent is None:
        raise ValueError("Agent not found. Refresh and try again.")

    messages = validate_messages(raw_messages)
    selected_model = models.validate_available_model(model_name)
    if (
        any(message.get("images") for message in messages)
        and "vision" not in selected_model["capabilities"]
    ):
        raise ValueError("The selected model does not support image input.")
    model_response = ollama.request(
        "/api/chat",
        {
            "model": selected_model["name"],
            "stream": False,
            "messages": [
                {"role": "system", "content": agent_service.build_system_prompt(agent)},
                *messages,
            ],
        },
    )
    message = model_response.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("content"), str):
        raise RuntimeError("Ollama returned a response without message text.")
    return {
        "text": message["content"],
        "model": model_response.get("model", selected_model["name"]),
    }


def generate_response_stream(
    agent_id: str, model_name: str, raw_messages: Any
) -> Iterator[dict[str, Any]]:
    agent = next(
        (item for item in agent_service.load_agents() if item["id"] == agent_id),
        None,
    )
    if agent is None:
        raise ValueError("Agent not found. Refresh and try again.")

    messages = validate_messages(raw_messages)
    selected_model = models.validate_available_model(model_name)
    if (
        any(message.get("images") for message in messages)
        and "vision" not in selected_model["capabilities"]
    ):
        raise ValueError("The selected model does not support image input.")
    return ollama.stream_request(
        "/api/chat",
        {
            "model": selected_model["name"],
            "stream": True,
            "messages": [
                {"role": "system", "content": agent_service.build_system_prompt(agent)},
                *messages,
            ],
        },
    )
