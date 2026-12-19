import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any

from web_app.core import config


def default_agents() -> list[dict[str, Any]]:
    return [
        {
            "id": "general",
            "name": "General Assistant",
            "instructions": "You are a helpful assistant. Be clear, accurate, and concise.",
            "skill_paths": [],
        }
    ]


def validate_agent_id(agent_id: Any) -> str:
    if not isinstance(agent_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", agent_id):
        raise ValueError("Agent ID contains unsupported characters.")
    return agent_id


def validate_agents(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        raise ValueError("The saved agents data must contain a JSON list.")

    agents: list[dict[str, Any]] = []
    seen_ids = set()
    for item in data:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("name"), str)
            or not isinstance(item.get("instructions"), str)
            or not isinstance(item.get("skill_paths"), list)
            or not all(isinstance(path, str) for path in item["skill_paths"])
        ):
            raise ValueError("The saved agents file contains an invalid agent.")
        agent_id = validate_agent_id(item.get("id"))
        if agent_id in seen_ids:
            raise ValueError("The saved agents data contains duplicate agent IDs.")
        seen_ids.add(agent_id)
        agents.append(item)
    return agents


def agent_data_directory(agent_id: str) -> Path:
    agent_id = validate_agent_id(agent_id)
    root = config.AGENTS_DIR.resolve()
    directory = (root / agent_id).resolve()
    try:
        directory.relative_to(root)
    except ValueError as error:
        raise ValueError("Agent data must stay inside the agents folder.") from error
    return directory


def agent_profile_path(agent_id: str) -> Path:
    return agent_data_directory(agent_id) / "agent.json"


def agent_skills_directory(agent_id: str) -> Path:
    agent_root = agent_data_directory(agent_id)
    skills_root = (agent_root / "skills").resolve()
    try:
        skills_root.relative_to(agent_root)
    except ValueError as error:
        raise ValueError("Agent skills must stay inside the agent folder.") from error
    return skills_root


def save_agent_profile(agent: dict[str, Any]) -> None:
    agent = validate_agents([agent])[0]
    profile_path = agent_profile_path(agent["id"])
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    agent_skills_directory(agent["id"]).mkdir(parents=True, exist_ok=True)
    temporary_path = profile_path.with_name(f".{uuid.uuid4().hex}.tmp")
    temporary_path.write_text(
        json.dumps(agent, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(profile_path)


def agent_skill_path(agent_id: str, relative_path: str) -> Path:
    if not relative_path or Path(relative_path).is_absolute():
        raise ValueError("Skill paths must be relative to this agent's skills folder.")

    root = agent_skills_directory(agent_id)
    candidate = (root / relative_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as error:
        raise ValueError("Skill paths must stay inside this agent's skills folder.") from error
    return candidate


def resolve_skill_path(agent_id: str, relative_path: str) -> Path:
    candidate = agent_skill_path(agent_id, relative_path)
    if candidate.suffix.lower() != ".md" or not candidate.is_file():
        raise ValueError(f"Skill file not found: {relative_path}")
    return candidate


def list_skills(agent_id: str) -> list[dict[str, str]]:
    root = agent_skills_directory(agent_id)
    if not root.exists():
        return []

    skills = []
    for path in sorted(root.rglob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        try:
            relative_path = path.resolve().relative_to(root).as_posix()
        except ValueError:
            continue
        if not path.is_file():
            continue
        name = path.parent.name if path.name.lower() == "skill.md" else path.stem
        skills.append({"path": relative_path, "name": name})
    return skills


def migrate_legacy_skills(agent_id: str) -> None:
    marker = agent_data_directory(agent_id) / ".legacy-skills-migrated"
    if marker.exists():
        return

    if config.LEGACY_SKILLS_DIR.exists():
        legacy_root = config.LEGACY_SKILLS_DIR.resolve()
        for source in sorted(config.LEGACY_SKILLS_DIR.rglob("*.md")):
            if source.name.lower() == "readme.md" or not source.is_file():
                continue
            try:
                relative_path = source.resolve().relative_to(legacy_root).as_posix()
            except ValueError:
                continue
            destination = agent_skill_path(agent_id, relative_path)
            if destination.exists():
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    marker.write_text("done\n", encoding="utf-8")


def load_agents() -> list[dict[str, Any]]:
    if config.LEGACY_AGENTS_FILE.exists():
        legacy_agents = validate_agents(
            json.loads(config.LEGACY_AGENTS_FILE.read_text(encoding="utf-8"))
        )
        for agent in legacy_agents:
            profile_path = agent_profile_path(agent["id"])
            if not profile_path.exists():
                save_agent_profile(agent)
            migrate_legacy_skills(agent["id"])

    profile_paths = (
        sorted(config.AGENTS_DIR.glob("*/agent.json"))
        if config.AGENTS_DIR.exists()
        else []
    )
    if not profile_paths:
        for agent in default_agents():
            save_agent_profile(agent)
        profile_paths = sorted(config.AGENTS_DIR.glob("*/agent.json"))

    agents = []
    for profile_path in profile_paths:
        agent = validate_agents(
            [json.loads(profile_path.read_text(encoding="utf-8"))]
        )[0]
        if profile_path.parent.name != agent["id"]:
            raise ValueError("An agent profile is stored in the wrong agent folder.")
        agents.append(agent)
    return agents


def save_agent(payload: dict[str, Any]) -> dict[str, Any]:
    name = payload.get("name")
    instructions = payload.get("instructions")
    skill_paths = payload.get("skill_paths", [])
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        raise ValueError("Agent name must be between 1 and 80 characters.")
    if not isinstance(instructions, str) or len(instructions) > 20_000:
        raise ValueError("Agent instructions must be text no longer than 20,000 characters.")
    if (
        not isinstance(skill_paths, list)
        or not all(isinstance(path, str) for path in skill_paths)
        or len(skill_paths) > 100
    ):
        raise ValueError("Choose valid skill files.")

    current_agents = load_agents()
    agent_id = payload.get("id")
    if agent_id is not None and (
        not isinstance(agent_id, str)
        or not any(agent["id"] == agent_id for agent in current_agents)
    ):
        raise ValueError("Agent not found. Refresh and try again.")

    agent = {
        "id": agent_id or str(uuid.uuid4()),
        "name": name.strip(),
        "instructions": instructions.strip(),
        "skill_paths": list(dict.fromkeys(skill_paths)),
    }
    validate_agent_id(agent["id"])
    for path in agent["skill_paths"]:
        resolve_skill_path(agent["id"], path)
    save_agent_profile(agent)
    updated_agents = [
        agent if current["id"] == agent["id"] else current
        for current in current_agents
    ]
    if not any(current["id"] == agent["id"] for current in current_agents):
        updated_agents.append(agent)
    return {"agent": agent, "agents": updated_agents}


def build_system_prompt(agent: dict[str, Any]) -> str:
    sections = [agent["instructions"].strip()]
    for relative_path in agent["skill_paths"]:
        skill_path = resolve_skill_path(agent["id"], relative_path)
        name = (
            skill_path.parent.name
            if skill_path.name.lower() == "skill.md"
            else skill_path.stem
        )
        content = skill_path.read_text(encoding="utf-8").strip()
        sections.append(f"## Skill: {name}\n\n{content}")
    return "\n\n".join(section for section in sections if section)
