"""The six specialised agents. One coordinated workflow; none of them talks to a user.

They are defined as GitAgent (OpenGAP) files in backend/gitagent, so a change to an agent is a reviewed git commit:
agent.yaml (name, version, output schema), SOUL.md (role and goal) and RULES.md (instructions).
"""
import hashlib
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel

from . import schemas

ROOT = Path(__file__).resolve().parents[2] / "gitagent"


@dataclass(frozen=True)
class AgentDef:
    key: str
    name: str
    role: str
    goal: str
    instructions: str
    output: type[BaseModel]
    version: str = ""  # version in agent.yaml plus a fingerprint of the text the agent receives


def _body(path: Path) -> str:
    """The text of a Markdown file below its title."""
    title, _, body = path.read_text(encoding="utf-8").partition("\n")
    if not title.startswith("# ") or not body.strip():
        raise ValueError(f"{path} needs a title line and some text.")
    return body.strip()


def _section(path: Path, heading: str) -> str:
    for part in _body(path).split("## ")[1:]:
        title, _, text = part.partition("\n")
        if title.strip() == heading and text.strip():
            return text.strip()
    raise ValueError(f"{path} has no '## {heading}' section.")


def _manifest(folder: Path) -> dict:
    return yaml.safe_load((folder / "agent.yaml").read_text(encoding="utf-8"))


def load(root: Path = ROOT) -> tuple[dict[str, AgentDef], str]:
    """A mistake in the files stops the application at start, not in the middle of an assessment."""
    common, agents = "\n" + _body(root / "RULES.md"), {}
    for key in _manifest(root)["agents"]:
        folder = root / "agents" / key
        manifest = _manifest(folder)
        meta, role, goal = manifest["metadata"], _section(folder / "SOUL.md", "Core Identity"), _section(folder / "SOUL.md", "Goal")
        output, instructions = getattr(schemas, meta["output_schema"]), _body(folder / "RULES.md")
        digest = hashlib.sha256("\n".join([role, goal, instructions, common]).encode()).hexdigest()[:12]
        agents[key] = AgentDef(key, meta["display_name"], role, goal, instructions, output, f"{manifest['version']}+{digest}")
    return agents, common


AGENTS, COMMON = load()
