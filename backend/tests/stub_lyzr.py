"""TEST DOUBLE. Not Lyzr, not AI. Never used by the application unless LYZR_AGENT_API_URL points here,
and then every execution is stored with live = false and the UI shows a warning.

It speaks the wire format lyzr-adk uses, so tests run the real SDK, and answers with a simple parser that
only understands this repository's own sample documents.
"""
import json
import re
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LABELS = {"Applicant name": "company_name", "Mailing address": "mailing_address", "FEIN": "fein", "Years in business": "years_in_business",
          "Employees": "employees", "Annual revenue": "annual_revenue", "Proposed effective date": "effective_date", "Industry": "industry",
          "NAICS code": "naics_code", "Description of operations": "operations", "Hazardous materials stored or used": "hazardous_materials",
          "GL each occurrence limit": "gl_occurrence_limit", "GL general aggregate limit": "gl_aggregate_limit",
          "Property valuation basis": "valuation_basis", "Total insured value (TIV)": "total_insured_value", "Reporting period": "loss_period"}
COLUMNS = dict(zip("BCDEFGHIJKL", ["address", "city", "state", "occupancy", "construction", "year_built", "sprinklered", "building_value",
                                   "contents_value", "business_income_value", "stated_total"]))


def item(name, value, ref):
    return {"name": name, "value": value, "source_ref": ref, "confidence": 0.95}


def extraction(msg):
    segs = re.findall(r"\[(D\d+:[^\]]+)\] (.*?)(?= \| \[D\d+:|\n|$)", msg)
    out = {"document_type": "unknown", "document_type_reason": "stub", "fields": [], "locations": [], "claims": [], "missing_fields": []}
    text = " ".join(t for _, t in segs)
    for key, kind in (("Commercial Insurance Application", "application"), ("Statement of Values", "property_schedule"),
                      ("Loss Run Report", "loss_history"), ("Broker Covering Note", "broker_note")):
        if key in text[:400]:
            out["document_type"] = kind
            break
    rows = {}
    for ref, t in segs:
        cell = re.fullmatch(r"D\d+:.*!([A-Z]+)(\d+)", ref)
        if cell:
            rows.setdefault(int(cell[2]), {})[cell[1]] = (ref, t)
            continue
        label, _, value = t.partition(": ")
        if label in LABELS and value:
            out["fields"].append(item(LABELS[label], value, ref))
        m = re.fullmatch(r"Premises (\d+) address", label)
        if m:
            out["locations"].append({"location_no": m[1], "attributes": [item("address", value, ref)]})
        m = re.fullmatch(r"([A-Z]{2}-\d+) (\S+) (GL|Property) (.+) (Open|Closed) (\S+) (\S+) (\S+)", t)
        if m:
            names = ["date_of_loss", "line", "description", "status", "paid", "reserved", "incurred"]
            out["claims"].append({"claim_no": m[1], "attributes": [item(n, v, ref) for n, v in zip(names, m.groups()[1:])]})
        if t.startswith("No claims reported"):
            out["fields"].append(item("no_claims_statement", t, ref))
        if t.startswith("Fire protection: Automatic") or t.startswith("Fire protection: Both"):
            out["fields"].append(item("fire_protection", value, ref))
    for r in rows.values():
        if "A" in r and r["A"][1].isdigit():
            loc = {"location_no": r["A"][1], "attributes": [item(COLUMNS[c], v, ref) for c, (ref, v) in r.items() if c in COLUMNS]}
            out["locations"].append(loc)
            if "H" not in r:
                out["missing_fields"].append({"field": f"sprinkler protection for location {r['A'][1]}", "reason": "The cell is empty."})
        elif r.get("K", ("", ""))[1] == "Schedule TIV":
            out["fields"].append(item("total_insured_value", r["L"][1], r["L"][0]))
    return out


def facts_of(msg):
    return json.loads(msg.split("EXTRACTED FACTS:\n", 1)[1])


def appetite(msg):
    facts = facts_of(msg)
    biz = next((d["business"] for d in facts.values() if d.get("document_type") == "application"), {})
    op = biz.get("operations", biz.get("industry", [{"value": "", "ref": ""}]))[0]
    industry = biz.get("industry", [{"value": ""}])[0]["value"].lower()
    code = next((c for w, c in (("coating", "chemical_processing"), ("office", "offices"), ("warehous", "warehousing"), ("restaurant", "restaurants"),
                                ("retail", "retail"), ("manufactur", "standard_manufacturing")) if w in industry), "unclear")
    haz = biz.get("hazardous_materials", [None])[0]
    locs = []
    for d in facts.values():
        for key, g in d.get("locations", {}).items():
            build = g.get("construction", {}).get("value", "").lower()
            c = next((c for w, c in (("reinforced", "reinforced_concrete"), ("joisted", "joisted_masonry"), ("masonry", "masonry"),
                                     ("steel", "steel_frame"), ("frame", "frame")) if w in build), "unclear")
            locs.append({"location_key": key, "state_code": g.get("state", {}).get("value", ""), "construction_code": c,
                         "sprinklered": g.get("sprinklered", {}).get("value", "not_stated").lower(),
                         "evidence_refs": [v["ref"] for v in g.values()], "confidence": 0.9, "reasoning": "stub"})
    asked = {x["location_key"] for x in json.loads(re.search(r"LOCATIONS TO MAP: (.*)", msg)[1])}
    return {"operations": [{"description": industry.capitalize() or "Unknown", "industry_code": code, "evidence_refs": [op["ref"]], "confidence": 0.9, "reasoning": "stub"}],
            "locations": [x for x in locs if x["location_key"] in asked],
            "hazardous_materials": ("yes" if haz["value"].lower().startswith("yes") else "no") if haz else "not_stated",
            "hazardous_materials_refs": [haz["ref"]] if haz else [], "hazardous_materials_reasoning": "stub", "triggered_rules": []}


def summary(msg):
    d = json.loads(msg)
    red = [f for f in d["findings"] if f["colour"] == "RED"]
    yellow = [f for f in d["findings"] if f["colour"] == "YELLOW"]
    action = "mandatory_referral" if d["appetite_exception_exists"] else "verify_tiv" if d["tiv"]["status"] != "reconciled" else \
        "request_broker_clarification" if yellow else "underwriter_review"
    ask = "\n".join(f"- {f['criterion']}: {f['explanation']}" for f in yellow)
    return {"headline": f"[Test stub] {d['business_name']}: {len(red)} critical and {len(yellow)} open points.",
            "executive_summary": "[Test stub output, not written by an AI agent.] " + " ".join(f["explanation"] for f in (red + yellow)[:4]),
            "key_points": [{"text": f["criterion"], "finding_ids": [f["id"]]} for f in (red + yellow)[:6]] + [{"text": "bogus", "finding_ids": [-1]}],
            "missing_information": [{"item": f["criterion"], "why_it_matters": f["explanation"]} for f in yellow], "recommended_action": action,
            "rationale": "stub", "clarification_needed": bool(yellow), "clarification_subject": "Information needed" if yellow else "",
            "clarification_body": f"[Test stub draft]\nPlease confirm:\n{ask}\n\nTarnfield Submissions Team" if yellow else ""}


def question(msg):
    """Repeats the first records that contain a word of the question."""
    asked, records = msg.split("\n")[1].lower(), re.findall(r"^\[(R\d+)\] (.*)$", msg, re.M)
    hits = [(i, t) for i, t in records if any(w in t.lower() for w in re.findall(r"[a-z]{5,}", asked))][:2]
    return {"found": bool(hits), "paragraphs": [{"text": f"[Test stub] {t}", "sources": [i]} for i, t in hits] or [{"text": "[Test stub] Not recorded.", "sources": []}]}


ANSWERS = {
    "Question": question,
    "Extraction": extraction, "Appetite": appetite, "Summary": summary,
    "Validation": lambda m: {"discrepancies": [], "overall_comment": "stub"},
    "TIV": lambda m: {"explanation": "stub", "observations": []},
    "Risk": lambda m: {"claims_summary": "[Test stub] See the claims table.", "risk_factors": []}}


class Stub:
    """override: {agent word: function(message) -> dict | str | int}. An int is returned as an HTTP error."""

    def __init__(self, port=0):
        self.agents, self.override, self.calls, self.keys = {}, {}, [], []
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if "wrong" in self.headers.get("x-api-key", ""):
                    return self.reply(403, {"detail": "Invalid API key"})
                a = stub.agents.get(self.path.strip("/").split("/")[-1])
                self.reply(200, a) if a else self.reply(404, {"detail": "no such agent"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if "inference" not in self.path:
                    aid = uuid.uuid4().hex[:24]
                    stub.agents[aid] = {**body, "_id": aid}
                    return self.reply(200, {"agent_id": aid})
                stub.keys.append(self.headers.get("x-api-key"))
                name = stub.agents.get(body["agent_id"], {}).get("name", "")
                key = next((k for k in ANSWERS if k in name), None)
                if not key:
                    return self.reply(404, {"detail": "no such agent"})
                stub.calls.append((key, body["message"]))
                out = stub.override.get(key, ANSWERS[key])(body["message"])
                if isinstance(out, int):
                    return self.reply(out, {"detail": "stub error"})
                self.reply(200, {"response": out if isinstance(out, str) else json.dumps(out)})

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def start(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self


if __name__ == "__main__":
    s = Stub(8899)
    print("Test stub (NOT Lyzr) on", s.url, flush=True)
    s.server.serve_forever()
