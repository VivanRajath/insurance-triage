"""Saves the agent replies behind samples 1 to 5 in samples/recorded, so a demo can show them without new agent calls.

Reads the local database: for each sample, the newest complete assessment made by live agents. Changes nothing in it."""
import json
import re

from sqlalchemy import select

from app.agents.definitions import AGENTS
from app.db import SessionLocal
from app.demo import RECORDED, SAMPLES, file_hashes
from app.models import AgentExecution, Assessment, Document


def main() -> None:
    RECORDED.mkdir(exist_ok=True)
    with SessionLocal() as db:
        for folder in sorted(p for p in SAMPLES.iterdir() if p.is_dir() and re.match("[1-5]-", p.name)):
            sids = select(Document.submission_id).where(Document.sha256 == file_hashes(folder)[0])
            for a in db.scalars(select(Assessment).where(Assessment.submission_id.in_(sids), Assessment.status == "complete")
                                .order_by(Assessment.id.desc())):
                runs = db.scalars(select(AgentExecution).where(AgentExecution.assessment_id == a.id).order_by(AgentExecution.id)).all()
                if {d["sha256"] for d in a.documents_used} == set(file_hashes(folder)) and all(r.live and not r.recorded_at for r in runs):
                    break
            else:
                raise SystemExit(f"No complete live assessment of {folder.name} in this database")
            replies = [{"agent_key": r.agent_key, "target": r.target, "agent_version": AGENTS[r.agent_key].version, "platform": r.platform,
                        "model": r.model, "lyzr_agent_id": r.lyzr_agent_id, "session_id": r.session_id,
                        "recorded_at": r.started_at.isoformat(), "duration_ms": r.duration_ms, "attempts": r.attempts,
                        "input_sha256": r.input_sha256, "raw_output": r.raw_output,
                        # The summary cites findings by database id, so a replay needs to know what each id meant.
                        **({"findings": json.loads(r.input_text)["findings"]} if r.agent_key == "summary" else {})} for r in runs]
            path = RECORDED / f"{folder.name}.json"
            path.write_text(json.dumps(replies, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
            print(path.name, len(replies), "replies, assessment", a.id)


if __name__ == "__main__":
    main()
