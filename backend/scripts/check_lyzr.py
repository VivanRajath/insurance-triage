"""Proves the Lyzr connection with one real call: python -m scripts.check_lyzr"""
import sys

from app.agents.definitions import AGENTS
from app.agents.gateway import LyzrGateway

DOC = """DOCUMENT D1: "check.pdf"
<document>
[D1:p1:l1] Commercial Insurance Application
[D1:p1:l2] Applicant name: Example Bakery Supply LLC
[D1:p1:l3] Total insured value (TIV): $2,400,000
</document>"""

gateway = LyzrGateway()
print("Service:", gateway.cfg.lyzr_agent_api_url, "(live)" if gateway.cfg.lyzr_is_live else "(NOT LIVE: test address)")
r = gateway.run(AGENTS["extraction"], DOC, "D1")
print("Status:", r.status, "| agent:", r.lyzr_agent_id, "| session:", r.session_id, "| ms:", r.duration_ms)
if not r.output:
    sys.exit(f"Failed: {r.error}")
print(r.output.model_dump_json(indent=1))
