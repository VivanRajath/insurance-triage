"""The six specialised agents. One coordinated workflow; none of them talks to a user. ASSISTANT answers questions about
the results and is not part of that workflow.

They are defined as GitAgent (OpenGAP) files in backend/gitagent, so a change to an agent is a reviewed git commit:
agent.yaml (name, version, model, output schema), SOUL.md (role and goal) and RULES.md (instructions).
"""
import hashlib
from dataclasses import dataclass
from pathlib import Path

import yaml
from lyzr.providers import parse_model
from pydantic import BaseModel

from . import schemas

ROOT = Path(__file__).resolve().parents[2] / "gitagent"
PLATFORM_NAMES = ("lyzr", "openai", "google", "claude")


@dataclass(frozen=True)
class AgentDef:
    key: str
    name: str
    role: str
    goal: str
    instructions: str
    output: type[BaseModel]
    models: tuple[str, ...]  # "platform:model", the preferred one first, then any fallbacks
    version: str = ""  # version in agent.yaml plus a fingerprint of the text the agent receives


def split_model(spec: str) -> tuple[str, str]:
    """"lyzr:openai/gpt-5.2" -> ("lyzr", "openai/gpt-5.2"). Raises when the platform or Lyzr's model name is unknown."""
    platform, _, model = str(spec).partition(":")
    if platform not in PLATFORM_NAMES or not model.strip():
        raise ValueError(f'"{spec}" is not a model. Write platform:model, where platform is one of {", ".join(PLATFORM_NAMES)}.')
    if platform == "lyzr":
        parse_model(model)  # the SDK knows which models Lyzr serves
    return platform, model


def _models(manifest: dict) -> tuple[str, ...]:
    m = manifest.get("model") or {}
    specs = tuple([m["preferred"], *m.get("fallback", [])]) if m else ()
    for s in specs:
        split_model(s)
    return specs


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


def load_agent(root: Path, key: str, team: dict, common: str) -> AgentDef:
    folder = root / "agents" / key
    manifest = _manifest(folder)
    meta, role, goal = manifest["metadata"], _section(folder / "SOUL.md", "Core Identity"), _section(folder / "SOUL.md", "Goal")
    output, instructions = getattr(schemas, meta["output_schema"]), _body(folder / "RULES.md")
    digest = hashlib.sha256("\n".join([role, goal, instructions, common]).encode()).hexdigest()[:12]
    return AgentDef(key, meta["display_name"], role, goal, instructions, output, _models(manifest) or _models(team),
                    f"{manifest['version']}+{digest}")


def load(root: Path = ROOT) -> tuple[dict[str, AgentDef], str]:
    """A mistake in the files stops the application at start, not in the middle of an assessment."""
    team, common = _manifest(root), "\n" + _body(root / "RULES.md")
    return {key: load_agent(root, key, team, common) for key in team["agents"]}, common


AGENTS, COMMON = load()
ASSISTANT = load_agent(ROOT, "ask", _manifest(ROOT), COMMON)
