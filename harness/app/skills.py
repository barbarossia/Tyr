from collections.abc import Awaitable, Callable
from pathlib import Path

import yaml

from app.models import Skill

ACTIONS = {"collect_fields", "catalog.search", "policy.search", "memory.upsert", "respond"}
RESERVED_INPUT_NAMES = {"state", "pending_question", "pendingQuestion"}


class Registry:
    def __init__(self, root: Path):
        if not root.is_dir():
            raise ValueError(f"Skills directory does not exist: {root}")
        paths = sorted(root.glob("*.yaml"))
        if not paths:
            raise ValueError(f"No skill manifests found in {root}")
        self.skills: dict[tuple[str, str], Skill] = {}
        for path in paths:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError(f"Invalid manifest mapping in {path.name}")
            skill = Skill.model_validate(data)
            key = (skill.id, skill.version)
            if key in self.skills:
                raise ValueError(f"Duplicate skill {key}")
            if any(inp.name in RESERVED_INPUT_NAMES for inp in skill.inputs):
                raise ValueError(f"Reserved input name in {path.name}")
            if any(step.action not in ACTIONS for step in skill.steps):
                raise ValueError(f"Unknown workflow action in {path.name}")
            self.skills[key] = skill
        for name in ("product-finder", "store-policy", "saved-preferences"):
            self.get(name, "1.0.0")

    def get(self, name, version):
        if (name, version) not in self.skills:
            raise ValueError(f"Unknown workflow version: {name}@{version}")
        return self.skills[name, version]

    async def execute(self, skill: Skill, actions: dict[str, Callable[[], Awaitable[bool]]]):
        for step in skill.steps:
            # False is a terminal ask/fallback result produced by the preceding step.
            if not await actions[step.action]():
                break

    def discovery(self):
        return [
            {"id": s.id, "version": s.version, "name": s.name, "description": s.description}
            for s in self.skills.values()
        ]
