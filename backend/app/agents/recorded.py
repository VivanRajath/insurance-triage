"""Saved replies from earlier live agent runs, used in place of calling the agents.

Only the replies are saved. Everything the platform does with them (evidence checks, totals, rules, colours, authority)
runs again, and every run is labelled with the date of the live run it came from."""
import hashlib
import json
from datetime import datetime
from pathlib import Path

from .definitions import AgentDef
from .gateway import AgentResult, BadOutput, parse_strict


class SavedReplies:
    def __init__(self, path: Path):
        self.replies = {(r["agent_key"], r["target"]): r for r in json.loads(path.read_text(encoding="utf-8"))}

    def run(self, d: AgentDef, message: str, target: str = "") -> AgentResult:
        r = self.replies.get((d.key, target))
        if not r:
            return AgentResult(d.key, target, "failed", False, message, error="There is no saved reply for this agent and document.")
        res = AgentResult(d.key, target, "failed", True, message, r["platform"], raw_output=r["raw_output"], model=r["model"],
                          lyzr_agent_id=r["lyzr_agent_id"], session_id=r["session_id"], attempts=r["attempts"], duration_ms=r["duration_ms"],
                          recorded_at=datetime.fromisoformat(r["recorded_at"]), agent_version=r["agent_version"])
        if d.key == "extraction" and hashlib.sha256(message.encode()).hexdigest() != r["input_sha256"]:
            res.error = "The saved reply belongs to a different text of this document, so it was not used."
            return res
        try:
            res.output = parse_strict(r["raw_output"], d.output)
        except BadOutput as exc:
            res.error = f"The saved reply does not match the required structure: {exc}"
            return res
        if d.key == "summary":  # it cites findings by database id: translate the old ids to the same findings here
            here = {(f["criterion"], f["explanation"]): f["id"] for f in json.loads(message)["findings"]}
            new = {f["id"]: here.get((f["criterion"], f["explanation"])) for f in r["findings"]}
            for p in res.output.key_points:
                p.finding_ids = [new[i] for i in p.finding_ids if new.get(i)]
        res.status = "succeeded"
        return res
