"""Proves the connection with one real call: python -m scripts.check_agents [platform:model]

Without a model it uses the one in gitagent/agent.yaml."""
import sys

from app.agents.definitions import AGENTS
from app.agents.gateway import AgentGateway

DOC = """DOCUMENT D1: "check.pdf"
<document>
[D1:p1:l1] Commercial Insurance Application
[D1:p1:l2] Applicant name: Example Bakery Supply LLC
[D1:p1:l3] Total insured value (TIV): $2,400,000
</document>"""


def main(model: str = "") -> None:
    gateway = AgentGateway(model)
    p = gateway.platform
    print("Platform:", p.label, "| model:", p.model, "|", "live" if p.live else "NOT LIVE: test address")
    r = gateway.run(AGENTS["extraction"], DOC, "D1")
    print("Status:", r.status, "| answered by:", r.model, "| session:", r.session_id, "| ms:", r.duration_ms)
    if not r.output:
        sys.exit(f"Failed: {r.error}")
    print(r.output.model_dump_json(indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:2])
