"""One coordinated run over a submission.

extraction (per document) -> evidence check -> TIV arithmetic
   -> validation, TIV, appetite and risk agents in parallel, each fed by the same checked facts
   -> rules engine and colours -> summary agent -> deterministic next action

Agents read and explain. Everything that has consequences is computed here in Python.
"""
import hashlib
import json
import logging
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, clients
from ..db import SessionLocal
from ..documents.evidence import check, read_date, read_money, read_year, valid_refs
from ..documents.parse import agent_chunks
from ..models import (AgentExecution, Assessment, Broker, Claim, ClarificationRequest, ClarificationRevision, Document,
                      ExtractedField, Finding, HumanReview, Location, PropertySchedule, Recommendation,
                      SourceReference, Submission, TivCalculation, now)
from ..rules import tiv as tiv_engine
from ..rules.appetite import EXCEPTION_OUTCOMES, Fact, evaluate
from ..rules.guide_data import CONSTRUCTION, INDUSTRIES
from ..workflow import refresh_stage
from .definitions import AGENTS
from .gateway import AgentResult, AgentGateway

log = logging.getLogger(__name__)
runner = ThreadPoolExecutor(max_workers=2, thread_name_prefix="assessment")
PENDING_NAME = "Name pending extraction"
MONEY_COLUMNS = ("building_value", "contents_value", "business_income_value", "stated_total")
# What a submission must state somewhere. Limits, claims, locations, values and documents have their own rules.
REQUIRED_FACTS = {"company_name": "Business name", "mailing_address": "Mailing address", "fein": "FEIN",
                  "operations": "Description of operations", "years_in_business": "Years in business",
                  "employees": "Number of employees", "annual_revenue": "Annual revenue",
                  "effective_date": "Proposed effective date", "valuation_basis": "Property valuation basis"}
NUMERIC_OPS = {"gt", "gte", "lt", "lte", "between"}
AGENT_TITLES = {k: a.name.removeprefix("Tarnfield ").removesuffix(" Agent") for k, a in AGENTS.items()}


def start(assessment_id: int, gateway=None) -> None:
    runner.submit(run, assessment_id, gateway)


def run(assessment_id: int, gateway: AgentGateway | None = None) -> None:
    with SessionLocal() as db:
        try:
            Pipeline(db, assessment_id, gateway or AgentGateway()).execute()
        except Exception as exc:
            log.exception("Assessment %s failed", assessment_id)
            db.rollback()
            a = db.get(Assessment, assessment_id)
            a.status, a.error, a.finished_at = "failed", f"{type(exc).__name__}: {exc}", now()
            sub = db.get(Submission, a.submission_id)
            earlier = sub.current_assessment_id and db.get(Assessment, sub.current_assessment_id)
            if not earlier or earlier.status in ("failed", "wrong_documents"):  # otherwise keep showing the last good assessment
                sub.current_assessment_id = a.id
                sub.appetite_status, sub.priority = "not_assessed", "high"
            refresh_stage(db, sub)
            audit.record(db, "assessment.failed", f"Assessment v{a.version} stopped with an error",
                         submission_id=sub.id, data={"assessment_id": a.id, "error": a.error})
            db.commit()


def field_key(name: str) -> str:
    return re.sub(r"[^a-z]+", "_", name.lower()).strip("_")


def separate_rows(groups: list[tuple[str, list]]) -> list[tuple[str, str, object]]:
    """Gives every row its own number: two buildings at location 1 become 1 and 1.2. Returns (number, number as written, item).

    A row is a different one when it gives the same attribute from a different line or cell. That holds whether the
    agent returned the rows apart or merged them."""
    taken = {str(no).strip()[:32] for no, _ in groups}
    rows: dict[str, list[tuple[str, dict]]] = {}  # number as written -> [(its own number, {attribute: ref})]
    out = []

    def line(ref):
        return re.sub(r"(![A-Z]+)(?=\d+$)", "!", ref)  # D2:Schedule!F7 -> D2:Schedule!7

    def fits(held, item):
        return held.get(item.name) in (None, item.source_ref)

    def new_row(written):
        n = len(rows[written]) + 1
        while n > 1 and f"{written}.{n}" in taken:
            n += 1
        number = written if n == 1 else f"{written}.{n}"
        taken.add(number)
        rows[written].append((number, {}))
        return rows[written][-1]
    for no, items in groups:
        written = str(no).strip()[:32]
        rows.setdefault(written, [])
        home = next((r for r in rows[written] if all(fits(r[1], i) for i in items)), None) or new_row(written)
        for i in items:
            row = home
            if not fits(home[1], i):
                free = [r for r in rows[written] if fits(r[1], i)]
                same_line = [r for r in free if line(i.source_ref) in {line(x) for x in r[1].values()}]
                row = next(iter(same_line or free), None) or new_row(written)
            row[1][i.name] = i.source_ref
            out.append((row[0], written, i))
    return out


class Pipeline:
    def __init__(self, db: Session, assessment_id: int, gateway: AgentGateway):
        self.db, self.gateway = db, gateway
        self.a = db.get(Assessment, assessment_id)
        self.sub = db.get(Submission, self.a.submission_id)
        used = {d["label"] for d in self.a.documents_used}
        self.docs = {d.label: d for d in self.sub.documents if d.label in used}
        self.guide = self.a.guide_version
        self.settings = self.guide.settings
        refs = db.scalars(select(SourceReference).where(
            SourceReference.document_id.in_([d.id for d in self.docs.values()]))).all()
        self.ref_ids = {r.ref: r.id for r in refs}
        self.index = {r.ref: r.text for r in refs}
        self.failures: list[str] = []
        self.agent_failed = False  # running again can cure this; a damaged file it cannot
        self.not_read: list[str] = []  # labels of files with a part that no agent has read
        self.findings: list[Finding] = []
        self.client_note = ""

    # ---------- helpers ----------
    def step(self, name: str):
        self.a.step = name
        self.db.commit()

    def call(self, jobs: list[tuple[str, str, str]]) -> list[AgentResult]:
        """jobs: (agent key, message, target). Calls run in parallel; rows are written by this thread."""
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda j: self.gateway.run(AGENTS[j[0]], j[1], j[2]), jobs))
        for r in results:
            self.db.add(AgentExecution(
                assessment_id=self.a.id, agent_key=r.agent_key, target=r.target, status=r.status, platform=r.platform, live=r.live,
                lyzr_agent_id=r.lyzr_agent_id, session_id=r.session_id, model=r.model, attempts=r.attempts,
                input_sha256=hashlib.sha256(r.input_text.encode()).hexdigest(), input_text=r.input_text,
                raw_output=r.raw_output, output=r.output.model_dump(mode="json") if r.output else None,
                error=r.error, duration_ms=r.duration_ms, recorded_at=r.recorded_at,
                started_at=r.recorded_at or now() - timedelta(milliseconds=r.duration_ms)))
            title = AGENT_TITLES[r.agent_key] + (f" on {r.target}" if r.target else "")
            if r.status != "succeeded":
                self.failures.append(f"{title}: {r.error}")
                self.agent_failed = True
            audit.record(self.db, f"agent.{r.status}", f"{title}: {r.status.replace('_', ' ')}" + (" (saved reply from an earlier run)" if r.recorded_at else ""),
                         submission_id=self.sub.id, actor=f"agent:{r.agent_key}",
                         data={"assessment_id": self.a.id, "platform": r.platform, "agent_version": r.agent_version or AGENTS[r.agent_key].version,
                               "recorded_at": r.recorded_at and r.recorded_at.isoformat(),
                               "lyzr_agent_id": r.lyzr_agent_id, "session_id": r.session_id,
                               "model": r.model, "live": r.live, "attempts": r.attempts, "error": r.error})
        self.db.commit()
        return results

    def add(self, origin, category, criterion, colour, explanation, evidence=(), action="", **extra):
        f = Finding(assessment_id=self.a.id, origin=origin, category=category, criterion=criterion[:200], colour=colour,
                    explanation=explanation, evidence=valid_refs(list(evidence), self.index),
                    recommended_action=action, **extra)
        self.findings.append(f)
        return f

    # ---------- run ----------
    def execute(self):
        audit.record(self.db, "assessment.started", f"Assessment v{self.a.version} started", submission_id=self.sub.id,
                     data={"assessment_id": self.a.id, "guide_version": self.guide.version,
                           "documents": self.a.documents_used, "trigger": self.a.trigger, "own_key": self.a.own_key})
        self.step("Classifying and extracting documents")
        self.extract()
        if not self.types:
            raise RuntimeError("No document could be extracted. " + (self.failures[0] if self.failures else ""))
        if self.not_insurance():
            return self.stop_early()
        self.step("Reconciling insured values")
        self.reconcile()
        self.step("Validating, screening appetite and analysing risk")
        facts = json.dumps(self.fact_sheet(), indent=1, default=str)
        rules = [{"rule_code": r.code, "criterion": r.criterion, "outcome": r.outcome, "text": r.text}
                 for r in self.guide.rules if r.active]
        locs = [{"location_key": self.loc_key(x), "address": x.address} for x in self.main_locations]
        calc = {k: self.tiv[k] for k in ("status", "application_tiv", "schedule_stated_tiv", "schedule_calculated_tiv",
                                         "breakdown", "discrepancies", "methodology")}
        validation, tiv, appetite, risk = self.call([
            ("validation", f"DOCUMENT TYPES: {json.dumps(self.types)}\n\nEXTRACTED FACTS:\n{facts}", ""),
            ("tiv", f"CALCULATION:\n{json.dumps(calc, indent=1, default=str)}\n\nEXTRACTED FACTS:\n{facts}", ""),
            ("appetite", f"GUIDE VERSION {self.guide.version} RULES:\n{json.dumps(rules)}\n\nINDUSTRY CODES: "
                         f"{json.dumps(INDUSTRIES)}\nCONSTRUCTION CODES: {json.dumps(CONSTRUCTION)}\n"
                         f"LOCATIONS TO MAP: {json.dumps(locs)}\n\nEXTRACTED FACTS:\n{facts}", ""),
            ("risk", f"EXTRACTED FACTS:\n{facts}", "")])
        self.step("Applying appetite rules")
        self.document_checks()
        self.apply_validation(validation)
        self.apply_tiv(tiv)
        self.apply_appetite(appetite)
        self.apply_risk(risk)
        self.guard_failures()
        self.keep_earlier_exceptions()
        self.db.add_all(self.findings)
        self.db.flush()
        exceptions = [f for f in self.findings if f.is_exception]
        audit.record(self.db, "rules.evaluated", f"Guide v{self.guide.version} evaluated: "
                     f"{len(self.findings)} criteria, {len(exceptions)} exceptions", submission_id=self.sub.id,
                     data={"assessment_id": self.a.id, "guide_version": self.guide.version,
                           "colours": Counter(f.colour for f in self.findings),
                           "exceptions": [[f.rule_code, f.criterion] for f in exceptions]})
        self.step("Writing the summary")
        self.summarise(risk)
        self.finish()

    def not_insurance(self) -> bool:
        """Every file was read, none is a known insurance document, and none holds a single value we look for.

        All three are needed: a real form in a layout the agent does not recognise still has values in it."""
        return (len(self.types) == len(self.docs) and not self.not_read
                and set(self.types.values()) <= {"unknown", "supporting_document"}
                and all(f.verification == "missing" for f in self.fields))

    def stop_early(self):
        """No point asking five more agents about it, or listing everything an unrelated file does not say."""
        names = ", ".join(d.filename for d in self.docs.values())
        self.a.status, self.a.step, self.a.finished_at = "wrong_documents", "done", now()
        looks = "does not look like an insurance document" if len(self.docs) == 1 else "do not look like insurance documents"
        self.a.error = f"{names} {looks}. Add the application form and the property schedule to continue."
        earlier = self.sub.current_assessment_id and self.db.get(Assessment, self.sub.current_assessment_id)
        if not earlier or earlier.status in ("failed", "wrong_documents"):
            self.sub.current_assessment_id = self.a.id
            self.sub.appetite_status, self.sub.priority = "not_assessed", "normal"
        refresh_stage(self.db, self.sub)
        audit.record(self.db, "assessment.stopped", f"Assessment v{self.a.version} stopped: no insurance document was found",
                     submission_id=self.sub.id, data={"assessment_id": self.a.id, "types": self.types})
        self.db.commit()

    # ---------- 1. extraction ----------
    def extract(self):
        jobs = []
        for label, doc in self.docs.items():
            if doc.parse_status == "failed":
                self.failures.append(f"{doc.filename}: {'; '.join(doc.parse_notes)}")
                self.not_read.append(label)
                continue
            chunks = agent_chunks(label, doc.parsed)
            for i, chunk in enumerate(chunks, 1):
                part = f" (part {i} of {len(chunks)})" if len(chunks) > 1 else ""
                jobs.append(("extraction", f'DOCUMENT {label}: "{doc.filename}"{part}\n<document>\n{chunk}\n</document>', label))
        self.types: dict[str, str] = {}
        self.fields: list[ExtractedField] = []
        self.missing: list[tuple[str, str, str]] = []
        corrections = {}
        for r in self.db.scalars(select(HumanReview).where(
                HumanReview.submission_id == self.sub.id, HumanReview.kind == "field_correction").order_by(HumanReview.id)):
            corrections[tuple(r.data["key"])] = r
        seen = set()

        def keep(label, entity, no, item):
            no = str(no).strip()[:40]
            if (label, entity, no, item.name, item.source_ref) in seen:
                return
            seen.add((label, entity, no, item.name, item.source_ref))
            status = check(item.value, item.source_ref, self.index)
            value, note = ("" if status == "missing" else item.value.strip()), ""
            fix = corrections.get((label, entity, no, item.name))
            if fix:
                value, status = fix.data["new_value"], "human_corrected"
                note = f'Corrected by {fix.user.name}. The document says "{item.value}".'
            self.fields.append(ExtractedField(
                assessment_id=self.a.id, document_id=self.docs[label].id, entity=entity, entity_no=no, name=item.name,
                value=value, confidence=Decimal(str(round(min(1, max(0, item.confidence)), 3))), verification=status,
                source_reference_id=self.ref_ids.get(item.source_ref), note=note))

        found: dict[tuple, list] = {}
        for r in self.call(jobs) if jobs else []:
            if not r.output:
                if r.target not in self.not_read:
                    self.not_read.append(r.target)
                continue
            o = r.output
            if self.types.get(r.target, "unknown") == "unknown":
                self.types[r.target] = o.document_type
            for item in o.fields:
                keep(r.target, "business", "", item)
            found.setdefault((r.target, "location"), []).extend((x.location_no, x.attributes) for x in o.locations)
            found.setdefault((r.target, "claim"), []).extend((x.claim_no, x.attributes) for x in o.claims)
            self.missing += [(r.target, m.field, m.reason) for m in o.missing_fields]
        self.written_no: dict[tuple, str] = {}
        for (label, entity), rows in found.items():
            for number, written, item in separate_rows(rows):
                self.written_no[label, entity, number] = written
                keep(label, entity, number, item)
        # A correction must survive even when the agent leaves that field out this time.
        present = {(self.label_of(f), f.entity, f.entity_no, f.name) for f in self.fields}
        for key, fix in corrections.items():
            if key not in present and key[0] in self.docs:
                self.fields.append(ExtractedField(
                    assessment_id=self.a.id, document_id=self.docs[key[0]].id, entity=key[1], entity_no=key[2], name=key[3],
                    value=fix.data["new_value"], confidence=1, verification="human_corrected",
                    source_reference_id=self.ref_ids.get(fix.data.get("source_ref", "")), note=f"Entered by {fix.user.name}."))
        self.db.add_all(self.fields)
        self.build_entities()
        bad = Counter(f.verification for f in self.fields)
        audit.record(self.db, "extraction.completed", f"{len(self.fields)} values extracted, "
                     f"{bad['unmatched'] + bad['source_not_found']} could not be confirmed at their source",
                     submission_id=self.sub.id, data={"assessment_id": self.a.id, "types": self.types, "verification": bad})

    def label_of(self, f) -> str:
        return next(k for k, d in self.docs.items() if d.id == f.document_id)

    def ref_of(self, f: ExtractedField) -> str:
        return next((r for r, i in self.ref_ids.items() if i == f.source_reference_id), "") if f.source_reference_id else ""

    @staticmethod
    def ok(f) -> bool:
        return f.verification in ("matched", "human_corrected")

    def build_entities(self):
        by_id = {i: r for r, i in self.ref_ids.items()}
        groups: dict[tuple, dict[str, ExtractedField]] = {}
        for f in self.fields:
            if f.entity != "business" and f.verification != "missing":
                groups.setdefault((f.entity, self.label_of(f), f.entity_no), {}).setdefault(f.name, f)
        self.locations, self.claims, self.raw = [], [], {}
        for (entity, label, no), g in groups.items():
            text = {k: f.value for k, f in g.items()}
            refs = {k: by_id.get(f.source_reference_id, "") for k, f in g.items()}
            if entity == "location":
                row = Location(
                    assessment_id=self.a.id, document_id=self.docs[label].id, location_no=no,
                    address=text.get("address", ""), state=text.get("state", "")[:40],
                    construction=text.get("construction", "")[:120], year_built=read_year(text.get("year_built", "")),
                    building_value=read_money(text.get("building_value")), contents_value=read_money(text.get("contents_value")),
                    business_income_value=read_money(text.get("business_income_value")),
                    stated_total=read_money(text.get("stated_total")), refs=refs)
                self.locations.append(row)
            else:
                paid, reserved = read_money(text.get("paid")), read_money(text.get("reserved"))
                incurred = read_money(text.get("incurred"))
                if incurred is None and paid is not None and reserved is not None:
                    incurred = paid + reserved
                row = Claim(assessment_id=self.a.id, document_id=self.docs[label].id, claim_no=no,
                            date_of_loss=text.get("date_of_loss", "")[:40], line=text.get("line", "")[:80],
                            description=text.get("description", ""), status=text.get("status", "")[:40],
                            paid=paid, reserved=reserved, incurred=incurred, refs=refs)
                self.claims.append(row)
            self.raw[id(row)] = g
        self.db.add_all(self.locations + self.claims)
        schedules = {k for k, t in self.types.items() if t == "property_schedule"}
        self.schedule_locations = [x for x in self.locations if self.label_of(x) in schedules]
        apps = {k for k, t in self.types.items() if t == "application"}
        self.app_locations = [x for x in self.locations if self.label_of(x) in apps]
        self.main_locations = self.schedule_locations or self.app_locations
        # Seen by later agents and by reviewers as soon as extraction is done.
        name = self.best("company_name")
        if name and self.sub.business_name == PENDING_NAME:
            self.sub.business_name = name.value[:200]
        fein = self.best("fein")
        if name and self.ok(name):  # a name nobody could find in the document must not file it anywhere
            self.client_note = clients.attach(self.db, self.sub, name.value, fein.value if fein and self.ok(fein) else "")

    def best(self, name: str, types=("application",)) -> ExtractedField | None:
        found = [f for f in self.fields if f.entity == "business" and f.name == name and f.value
                 and self.types.get(self.label_of(f)) in types]
        return max(found, key=lambda f: (self.ok(f), float(f.confidence)), default=None)

    def loc_key(self, loc: Location) -> str:
        return f"{self.label_of(loc)}#{loc.location_no}"

    def fact_sheet(self) -> dict:
        sheet: dict = {}
        by_id = {i: r for r, i in self.ref_ids.items()}
        for f in self.fields:
            if f.verification == "missing":
                continue
            label = self.label_of(f)
            d = sheet.setdefault(label, {"document_type": self.types.get(label), "business": {}, "locations": {}, "claims": {}})
            item = {"value": f.value, "ref": by_id.get(f.source_reference_id, "")}
            if not self.ok(f):
                item["warning"] = "not confirmed at the cited source"
            if f.entity == "business":
                d["business"].setdefault(f.name, []).append(item)
            else:
                key = f"{label}#{f.entity_no}" if f.entity == "location" else f.entity_no
                d[f.entity + "s"].setdefault(key, {})[f.name] = item
        for label, field, reason in self.missing:
            # A broker note without a FEIN is not a gap when the application gives it.
            location_gap = self.types.get(label) == "property_schedule" and field_key(field) not in self.stated()
            if location_gap or field_key(field) in self.gaps():
                sheet.setdefault(label, {}).setdefault("not_stated", []).append(f"{field}: {reason}")
        return sheet

    def not_read_note(self) -> str:
        """A file nobody has read may hold the answer, so nothing can be called missing yet."""
        if not self.not_read:
            return ""
        return f"Not known yet: {', '.join(self.docs[k].filename for k in self.not_read)} could not be read in this run and may contain it."

    def stated(self) -> set[str]:
        return {f.name for f in self.fields if f.entity == "business" and f.value and f.verification != "missing"}

    def gaps(self) -> list[str]:
        """Required facts that no document states. Decided here, not by an agent."""
        have = self.stated()
        if "industry" in have:
            have.add("operations")
        return [k for k in REQUIRED_FACTS if k not in have]

    # ---------- 2. TIV ----------
    def reconcile(self):
        def loc(row: Location) -> tiv_engine.Loc:
            g = self.raw[id(row)]
            return tiv_engine.Loc(
                doc=self.label_of(row), no=row.location_no, address=row.address,
                values={p: getattr(row, p) for p in tiv_engine.PARTS}, stated_total=row.stated_total, refs=row.refs,
                unverified=[k for k, f in g.items() if k in MONEY_COLUMNS and not self.ok(f)],
                unread={k: g[k].value for k in MONEY_COLUMNS if k in g and getattr(row, k) is None})

        def stated(keep):
            return [tiv_engine.Stated(amount, self.ref_of(f), self.label_of(f), self.ok(f)) for f in self.fields
                    if f.entity == "business" and f.name == "total_insured_value"
                    and keep(self.types.get(self.label_of(f))) and (amount := read_money(f.value)) is not None]
        unread = [(self.ref_of(f), f.value) for f in self.fields
                  if f.entity == "business" and f.name == "total_insured_value" and f.value and read_money(f.value) is None]
        self.tiv = tiv_engine.reconcile(
            [loc(x) for x in self.schedule_locations], [loc(x) for x in self.app_locations],
            stated(lambda t: t == "application"), stated(lambda t: t == "property_schedule"),
            Decimal(str(self.settings["tiv_tolerance"])),
            stated(lambda t: t not in ("application", "property_schedule")), unread)
        for i in self.tiv["discrepancies"] if self.not_read else []:
            if i["kind"] in ("no_schedule", "missing_total"):
                what = "property schedule values" if i["kind"] == "no_schedule" else "application TIV"
                i["title"], i["detail"] = f"No {what} could be read yet", self.not_read_note()
        for label in sorted({self.label_of(x) for x in self.schedule_locations}):
            rows = [b for b in self.tiv["breakdown"] if b["doc"] == label]
            total = next((f for f in self.fields if f.name == "total_insured_value" and self.label_of(f) == label), None)
            self.db.add(PropertySchedule(assessment_id=self.a.id, document_id=self.docs[label].id, location_count=len(rows),
                                         stated_total=read_money(total.value) if total else None,
                                         calculated_total=sum((Decimal(b["calculated"]) for b in rows), Decimal(0))))

    def apply_tiv(self, res: AgentResult):
        issues, colours = self.tiv["discrepancies"], self.settings["colours"]
        known = {i["kind"] for i in issues}
        if res.output:
            for o in res.output.observations:
                refs = valid_refs(o.evidence_refs, self.index)
                if o.kind == "context":
                    self.add("agent:tiv", "tiv", o.title, colours["judgement"], o.explanation, refs, o.question_for_reviewer)
                elif o.kind not in known and refs:
                    # An agent can stop the line but can never clear it.
                    issues.append({"kind": o.kind, "title": o.title, "detail": o.explanation + " (Raised by the TIV agent.)",
                                   "refs": refs, "impact": None})
        if self.failures:
            issues.append({"kind": "incomplete_assessment", "title": "Part of the assessment did not complete",
                           "detail": "At least one document or agent failed, so the insured values may be incomplete.",
                           "refs": [], "impact": None})
        status = "verification_required" if issues else "reconciled"
        fingerprint = hashlib.sha256((self.tiv["fingerprint"] + ",".join(sorted(i["kind"] for i in issues))).encode()).hexdigest()
        self.calc = TivCalculation(
            assessment_id=self.a.id, status=status, application_tiv=self.tiv["application_tiv"],
            schedule_stated_tiv=self.tiv["schedule_stated_tiv"], schedule_calculated_tiv=self.tiv["schedule_calculated_tiv"],
            breakdown=self.tiv["breakdown"], discrepancies=issues, methodology=self.tiv["methodology"], fingerprint=fingerprint)
        self.db.add(self.calc)
        for i in issues:
            crossing = i["kind"] == "conflicting_value" and self.tiv["crosses_authority"]
            extra = " The figures fall in different authority bands." if crossing else ""
            self.add("tiv", "tiv", i["title"], colours["tiv_conflict_crossing_authority" if crossing else "tiv_conflict"],
                     i["detail"] + extra, i["refs"], "Verify the TIV before any final decision.")
        if not issues:
            self.add("tiv", "tiv", "TIV agreement", colours["eligible"],
                     f"The application, the schedule total and the schedule rows agree at {tiv_engine.usd(self.calc.schedule_calculated_tiv)}.",
                     [r for b in self.tiv["breakdown"] for r in b["refs"].values() if r][:8] or [])

    # ---------- 3. checks and agent findings ----------
    def document_checks(self):
        c = self.settings["colours"]
        for label, doc in self.docs.items():
            if doc.parse_status != "parsed":
                self.add("checks", "documentation", f"{doc.filename} was not fully read", c["missing"],
                         "; ".join(doc.parse_notes), action="Ask the broker for a readable copy.")
            elif label in self.not_read:
                # Blocks quote and decline: nobody can decide on a file that was never read.
                self.add("checks", "documentation", f"{doc.filename} was not read", c["unverified"],
                         "The document reader did not finish this file. The broker did send it.",
                         action="Run the assessment again.", unread=True)
            elif self.types.get(label) == "unknown":
                self.add("checks", "documentation", f"{doc.filename}: type not recognised", c["judgement"],
                         "The document could not be classified.", action="Check what this document is.")
            others = self.db.scalars(select(Submission.reference).join(Document).where(
                Document.sha256 == doc.sha256, Document.submission_id != self.sub.id).distinct()).all()
            if others:
                self.add("checks", "documentation", f"{doc.filename} was also sent before", c["judgement"],
                         f"The identical file is attached to {', '.join(others)}.", action="Check for a duplicate submission.")
        self.client_check()
        self.same_fein()
        weak = [f for f in self.fields if f.verification in ("unmatched", "source_not_found")]
        if weak:
            self.add("checks", "evidence", "Values not confirmed at their source", c["unverified"],
                     f"{len(weak)} extracted value(s) do not match the cited line or cell: "
                     + "; ".join(f"{f.name.replace('_', ' ')} \"{f.value[:60]}\"" for f in weak[:6]) + ".",
                     [self.ref_of(f) for f in weak], "Compare these values with the documents.")
        for key in self.gaps():
            if self.not_read:
                self.add("checks", "documentation", f"{REQUIRED_FACTS[key]} not known yet", c["unverified"], self.not_read_note(),
                         action="Read every file before asking the broker.")
                continue
            notes = [f"{self.docs[label].filename}: {reason}" for label, field, reason in self.missing
                     if field_key(field) == key and self.types.get(label) == "application"]
            self.add("checks", "documentation", f"{REQUIRED_FACTS[key]} not given", c["missing"],
                     " ".join(["No document in this submission states it.", *notes]), action="Ask the broker for this information.")

    def client_check(self):
        if self.client_note:
            sources = [f for f in (self.best("company_name"), self.best("fein")) if f]
            self.add("checks", "consistency", "Check the client record", self.settings["colours"]["judgement"], self.client_note,
                     [self.ref_of(f) for f in sources], "Check which client this is. You can change it beside the business name.")

    def same_fein(self):
        """The same business from another broker rarely has identical files, but it has the same tax number."""
        def digits(text):
            return re.sub(r"\D", "", text)
        mine = [f for f in self.fields if f.entity == "business" and f.name == "fein" and len(digits(f.value)) == 9]
        numbers = {digits(f.value) for f in mine}
        others = self.db.execute(select(ExtractedField.value, Submission.reference, Broker.name).join(
            Submission, Submission.current_assessment_id == ExtractedField.assessment_id).join(
            Broker, Broker.id == Submission.broker_id).where(
            ExtractedField.name == "fein", Submission.id != self.sub.id).order_by(Submission.id.desc())).all() if mine else []
        same = list(dict.fromkeys(f"{ref} from {broker}" for value, ref, broker in others if digits(value) in numbers))
        if same:
            self.add("checks", "documentation", "Same business on another submission", self.settings["colours"]["judgement"],
                     f"The FEIN {mine[0].value} is also on {', '.join(same[:5])}{f' and {len(same) - 5} more' if len(same) > 5 else ''}.",
                     [self.ref_of(f) for f in mine], "Check which broker represents this business.")

    def apply_validation(self, res: AgentResult):
        colour = self.settings["colours"]
        for d in res.output.discrepancies if res.output else []:
            refs = valid_refs(d.evidence_refs, self.index)
            strong = len(refs) >= (2 if d.nature == "inconsistent" else 1)
            key = {"inconsistent": "inconsistent", "missing": "missing", "needs_judgement": "judgement"}[d.nature]
            if d.nature == "missing" and self.not_read:
                continue  # the agent cannot know what is in a file it was not given
            self.add("agent:validation", "consistency", d.title, colour[key if strong else "unverified"],
                     d.explanation + ("" if strong else " The cited evidence could not be confirmed."), refs, d.recommended_action)

    def apply_risk(self, res: AgentResult):
        for r in res.output.risk_factors if res.output else []:
            refs = valid_refs(r.evidence_refs, self.index)
            if refs:  # no evidence, no claim about the risk
                self.add("agent:risk", "risk", r.title, self.settings["colours"]["judgement"], r.explanation, refs, r.further_assessment)

    # ---------- 4. appetite ----------
    def money_fact(self, name: str) -> Fact:
        f = self.best(name)
        if not f:
            return Fact(state="missing", note="The application does not state this limit.")
        amount = read_money(f.value)
        if amount is None:
            return Fact(state="unread", refs=[self.ref_of(f)], note=f'The document says "{f.value}", which could not be read as one amount.')
        return Fact(float(amount), [self.ref_of(f)], float(f.confidence), self.ok(f), note=f"Requested: {tiv_engine.usd(amount)}.")

    def claim_facts(self) -> dict[str, Fact]:
        history = [k for k, t in self.types.items() if t == "loss_history"]
        if not history:
            gone = Fact(state="missing", note="No claims history was supplied. This does not mean there were no claims.")
            return {"claims_count": gone, "largest_claim": gone}
        cutoff = self.sub.received_at.date() - timedelta(days=5 * 365 + 1)

        listed = [c for c in self.claims if self.label_of(c) in history]
        lost = {id(c): read_date(c.date_of_loss) for c in listed}
        rows = [c for c in listed if lost[id(c)] is None or lost[id(c)] >= cutoff]  # an unread date counts, so nothing is hidden
        undated = [f'{c.claim_no} ("{c.date_of_loss or "blank"}")' for c in listed if lost[id(c)] is None]
        undated = f" The date of loss could not be read for {', '.join(undated)}, so it is counted as recent." if undated else ""
        if listed and not rows:
            f = Fact(0, [r for c in listed if (r := c.refs.get("date_of_loss"))], 1,
                     all(self.ok(self.raw[id(c)]["date_of_loss"]) for c in listed),
                     note=f"All {len(listed)} claim(s) listed are more than five years old.")
            return {"claims_count": f, "largest_claim": f}
        if not rows:
            none = self.best("no_claims_statement", ("loss_history",))
            if not none:
                unclear = Fact(state="unclear", note="A claims history was supplied, but no claims and no statement of nil claims were found.")
                return {"claims_count": unclear, "largest_claim": unclear}
            f = Fact(0, [self.ref_of(none)], float(none.confidence), self.ok(none), note="The loss run reports no claims.")
            return {"claims_count": f, "largest_claim": f}
        refs = [next((r for r in c.refs.values() if r), "") for c in rows]
        fields = [f for c in rows for f in self.raw[id(c)].values()]
        sure, conf = all(self.ok(f) for f in fields), min(float(f.confidence) for f in fields)
        # Rows that share a claim number are parts of one claim: count it once and add the parts up.
        claims: dict[tuple, list[Claim]] = {}
        for c in rows:
            written = self.written_no.get((self.label_of(c), "claim", c.claim_no), c.claim_no)
            claims.setdefault((c.document_id, written or id(c)), []).append(c)
        count = Fact(len(claims), refs, conf, sure, note=f"{len(claims)} claim(s) in the last five years.{undated}")
        unread = [f'{c.claim_no} says "{g[k].value}"' for c in rows if c.incurred is None and (g := self.raw[id(c)])
                  for k in ("incurred", "paid", "reserved") if k in g and read_money(g[k].value) is None]
        unread = f"A claim amount could not be read: {'; '.join(unread)}." if unread else ""
        known = [c for c in rows if c.incurred is not None]
        if unread and not known:
            top = Fact(state="unread", refs=refs, note=unread)
        elif len(known) < len(rows) and not unread:
            top = Fact(state="missing", refs=refs, note="At least one claim has no incurred amount.")
        else:
            def total(parts):
                return sum((c.incurred for c in parts if c.incurred is not None), Decimal(0))
            big = max(claims.values(), key=total)
            top = Fact(float(total(big)), [r for c in big if (r := c.refs.get("incurred"))] or refs[:1], conf, sure,
                       note=f"Largest: {big[0].claim_no}, {tiv_engine.usd(total(big))}"
                            f"{f' over {len(big)} rows' if len(big) > 1 else ''}.{undated}", unread=unread)
        return {"claims_count": count, "largest_claim": top}

    def apply_appetite(self, res: AgentResult):
        o, off = res.output, Fact(state="unassessed", note="the appetite screening agent did not complete")
        facts: dict = {}
        base = {"gl_occurrence_limit": self.money_fact("gl_occurrence_limit"),
                "gl_aggregate_limit": self.money_fact("gl_aggregate_limit"), **self.claim_facts()}
        for t in ("application", "property_schedule", "loss_history"):
            base[f"has_{t}"] = Fact(t in self.types.values(), confidence=1, verified=True)
        if not o:
            base["hazardous_materials"] = off
        elif o.hazardous_materials == "not_stated":
            base["hazardous_materials"] = Fact(state="missing", note="The documents do not say whether hazardous materials are present.")
        else:
            refs = valid_refs(o.hazardous_materials_refs, self.index)
            base["hazardous_materials"] = Fact(o.hazardous_materials, refs, 1, bool(refs), note=o.hazardous_materials_reasoning)
        facts[("submission", "")] = base

        if not o:
            facts[("operation", "")] = {"industry": off}
        elif not o.operations:
            facts[("operation", "")] = {"industry": Fact(state="missing", note="No description of operations was found.")}
        for op in o.operations if o else []:
            refs = valid_refs(op.evidence_refs, self.index)
            facts[("operation", op.description[:80])] = {"industry": Fact(
                op.industry_code, refs, op.confidence, bool(refs), "unclear" if op.industry_code == "unclear" else "known", op.reasoning)}

        mapped = {m.location_key: m for m in o.locations} if o else {}
        for loc in self.main_locations:
            g, m = self.raw[id(loc)], mapped.get(self.loc_key(loc))
            refs = valid_refs(m.evidence_refs, self.index) if m else []

            def from_agent(column, value, blank):
                if not o:
                    return off
                own = g.get(column)
                cite = [loc.refs[column]] if loc.refs.get(column) else refs
                if not m:
                    return Fact(state="unclear", refs=cite, note="The screening agent did not map this location.")
                if value == blank or value == "not_stated":
                    state = "missing" if not own else "unclear"
                    return Fact(state=state, refs=cite, note="" if state == "missing" else f'"{own.value}" could not be classified.')
                return Fact(value, cite, m.confidence, bool(cite) and (own is None or self.ok(own)),
                            note=f'Document says "{own.value}".' if own else m.reasoning)
            state = from_agent("state", m.state_code.strip().upper() if m else "", "")
            written = loc.state.strip().upper()
            if o and m and re.fullmatch("[A-Z]{2}", written) and written != state.value:
                state = Fact(state="unclear", refs=state.refs, note=f"The document says {written} but the agent read {state.value}.")
            built = g.get("year_built")
            value = next((Decimal(b["calculated"]) for b in self.tiv["breakdown"]
                          if b["doc"] == self.label_of(loc) and b["location_no"] == loc.location_no), None)
            unread = [k for k in tiv_engine.PARTS if k in g and g[k].value and getattr(loc, k) is None]
            complete = all(getattr(loc, p) is not None for p in tiv_engine.PARTS)
            subject = f"Location {loc.location_no}"
            if ("location", subject) in facts:  # two schedules can both have a location 1
                subject += f" ({self.label_of(loc)})"
            facts[("location", subject)] = {
                "state": state,
                "construction": from_agent("construction", m.construction_code if m else "", "unclear"),
                "sprinklered": from_agent("sprinklered", m.sprinklered if m else "", "not_stated"),
                "year_built": Fact(loc.year_built, [loc.refs.get("year_built", "")], float(built.confidence), self.ok(built),
                                   note=f"Built in {loc.year_built}." + ("" if built.value.strip() == str(loc.year_built) else f' The document says "{built.value}".'))
                if loc.year_built else Fact(state="unread", refs=[loc.refs.get("year_built", "")],
                                            note=f'The document says "{built.value}", which could not be read as a year.') if built and built.value
                else Fact(state="missing"),
                "location_tiv": Fact(state="unread", refs=[loc.refs.get(k, "") for k in unread], note="Could not be read as an amount: "
                                     + ", ".join(f'"{g[k].value}"' for k in unread) + ".") if unread else Fact(float(value), [r for p in tiv_engine.PARTS if (r := loc.refs.get(p))], 1,
                                     complete and all(self.ok(f) for k, f in g.items() if k in tiv_engine.PARTS),
                                     note=f"Location value {tiv_engine.usd(value)}.") if value else Fact(state="missing")}
        if not self.main_locations:
            facts[("location", "")] = {k: Fact(state="missing", note="No property locations were found.")
                                       for k in ("state", "construction", "sprinklered", "year_built", "location_tiv")}
        if self.not_read:
            for known in facts.values():
                for name, fact in known.items():
                    if fact.state == "missing" or (name.startswith("has_") and not fact.value):
                        known[name] = Fact(state="unassessed", note=self.not_read_note())
        for f in evaluate(self.guide.rules, facts, self.settings):
            f["evidence"] = [r for r in f["evidence"] if r]
            self.add("rules", f.pop("category"), f.pop("criterion"), f.pop("colour"), f.pop("explanation"),
                     f.pop("evidence"), f.pop("recommended_action"), **f)
        # Where the agent sees an exception that the engine does not, a person should look.
        hit = {f.rule_code for f in self.findings if f.is_exception}
        rules = {r.code: r for r in self.guide.rules if r.active and r.outcome in EXCEPTION_OUTCOMES}
        for t in o.triggered_rules if o else []:
            refs = valid_refs(t.evidence_refs, self.index)
            if t.rule_code in rules and t.rule_code not in hit and refs:
                r = rules[t.rule_code]
                # Comparing a number with a limit, or looking up a state in a list, needs no judgement, and the engine has done it.
                settled = [f.colour for f in self.findings if f.origin == "rules" and f.criterion.split(" – ")[0] == r.criterion]
                if (r.op in NUMERIC_OPS or r.fact == "state") and settled and set(settled) == {"GREEN"}:
                    continue
                self.add("agent:appetite", r.category, f"Possible exception: {r.title}", self.settings["colours"]["judgement"],
                         t.explanation + " The rules engine did not confirm this.", refs, "An underwriter should judge whether this rule applies.",
                         rule_code=r.code, rule_page=r.page, rule_text=r.text)

    # ---------- 5. safety nets ----------
    def guard_failures(self):
        """If anything failed, nothing may look clean."""
        if not self.failures:
            return
        grey = self.settings["colours"]["unverified"]
        for f in self.findings:
            if f.colour == "GREEN":
                f.colour = grey
                f.explanation += " Not confirmed, because part of the assessment did not complete."
        for text in self.failures:
            self.add("checks", "processing", "Processing step did not complete", grey, text,
                     action="Re-run the assessment or review this part by hand.")

    def keep_earlier_exceptions(self):
        """The duty to refer outlives a correction, a re-run or a different agent reading."""
        now_hit = {f.rule_code for f in self.findings if f.is_exception}
        earlier = self.db.execute(select(Finding.rule_code, Finding.criterion, Assessment.version).join(
            Assessment, Assessment.id == Finding.assessment_id).where(
            Assessment.submission_id == self.sub.id, Assessment.id != self.a.id, Finding.is_exception)
            .order_by(Assessment.version.desc())).all()
        for code, criterion, version in earlier:
            if code and code not in now_hit:
                now_hit.add(code)
                self.add("rules", "referral", f"Earlier exception no longer found: {criterion}", self.settings["colours"]["judgement"],
                         f"Assessment v{version} found this exception and the current one does not. Referral is still required.",
                         action="Refer, and explain what changed.", rule_code=code)

    # ---------- 6. summary ----------
    def summarise(self, risk: AgentResult):
        exceptions = [f for f in self.findings if f.is_exception]
        referral = bool(exceptions) or self.sub.mandatory_referral
        colours = {f.colour for f in self.findings}
        if referral:
            action, why = "mandatory_referral", "An appetite exception must be referred, whatever the insured value."
            if self.calc.status != "reconciled":
                why += " The TIV must also be verified before a final decision."
        elif self.agent_failed:
            action, why = "run_again", "Part of this assessment did not complete. Run it again before asking the broker or deciding."
        elif self.calc.status != "reconciled":
            action, why = "verify_tiv", "The insured values have open points that a person must verify."
        elif "YELLOW" in colours:
            action, why = "request_broker_clarification", "Information is missing or inconsistent."
        else:
            action, why = "underwriter_review", "The submission is ready for an underwriter."
        payload = {
            "findings": [{"id": f.id, "colour": f.colour, "criterion": f.criterion, "explanation": f.explanation,
                          "exception": f.is_exception, "rule": f.rule_code} for f in self.findings],
            "tiv": {"status": self.calc.status, "application": self.calc.application_tiv, "schedule_total": self.calc.schedule_stated_tiv,
                    "schedule_rows": self.calc.schedule_calculated_tiv},
            "appetite_exception_exists": referral, "business_name": self.sub.business_name, "broker": self.sub.broker.name,
            "documents": {k: [d.filename, self.types.get(k, "not read")] for k, d in self.docs.items()}}
        res = self.call([("summary", json.dumps(payload, indent=1, default=str), "")])[0]
        o, ids = res.output, {f.id for f in self.findings}
        rec = Recommendation(
            assessment_id=self.a.id, system_action=action, system_reason=why,
            claims_summary=risk.output.claims_summary if risk.output else "",
            finding_ids=[f.id for f in exceptions] or [f.id for f in self.findings if f.colour in ("RED", "YELLOW")])
        if o:
            rec.agent_action, rec.headline, rec.executive_summary, rec.rationale = (
                o.recommended_action, o.headline, o.executive_summary, o.rationale)
            # A point with no real finding behind it is dropped.
            rec.key_points = [{"text": p.text, "finding_ids": k} for p in o.key_points if (k := [i for i in p.finding_ids if i in ids])]
            rec.missing_information = [] if self.not_read else [m.model_dump() for m in o.missing_information]
        self.db.add(rec)
        audit.record(self.db, "recommendation.created", f"Next action: {action.replace('_', ' ')}", submission_id=self.sub.id,
                     data={"assessment_id": self.a.id, "system_action": action, "agent_action": rec.agent_action})
        # An incomplete run never drafts: it would ask the broker for things we already have.
        draft = bool(o and o.clarification_needed and o.clarification_body.strip()) and not self.agent_failed
        for old in self.db.scalars(select(ClarificationRequest).where(
                ClarificationRequest.submission_id == self.sub.id, ClarificationRequest.status == "pending_approval")) if not self.agent_failed else []:
            if draft or all(v.author_id is None for v in old.revisions):  # keep what a person wrote unless a new draft replaces it
                old.status = "superseded"
        if draft:
            req = ClarificationRequest(submission_id=self.sub.id, assessment_id=self.a.id)
            req.revisions = [ClarificationRevision(revision=1, subject=o.clarification_subject[:300] or "Information request",
                                                   body=o.clarification_body)]
            self.db.add(req)
            self.db.flush()
            audit.record(self.db, "clarification.drafted", "Broker clarification drafted; waiting for a person to approve it",
                         submission_id=self.sub.id, actor="agent:summary", data={"request_id": req.id})
        self.referral = referral

    def finish(self):
        found = [f for f in self.findings if f.is_exception]
        reasons, score = [], 0
        for hit, points, text in (
                (bool(found), 3, f"{len(found)} appetite exception(s)"),
                (self.tiv["crosses_authority"], 2, "TIV conflict changes who may decide"),
                ((self.calc.schedule_calculated_tiv or 0) > 50_000_000, 2, "TIV above $50 million"),
                (bool(self.failures), 2, "Part of the assessment did not complete"),
                (self.calc.status != "reconciled", 1, "TIV needs verification"),
                (any(f.colour == "YELLOW" for f in self.findings), 1, "Information is missing or inconsistent")):
            if hit:
                score += points
                reasons.append(text)
        eff = self.best("effective_date")
        starts = read_date(eff.value) if eff else None
        days = (starts - now().date()).days if starts else 999
        if eff and not starts:
            reasons.append(f'The start date says "{eff.value[:60]}", which could not be read as a date')
        if days <= 30:
            score += 2
            reasons.append(f"Cover is due to start in {max(days, 0)} days")
        self.sub.priority = "urgent" if score >= 5 else "high" if score >= 3 else "normal" if score else "low"
        self.a.priority_reasons = reasons or ["No open issues"]
        self.sub.mandatory_referral = self.referral
        industry_open = any(f.origin == "rules" and f.colour in ("GREY", "YELLOW") for f in self.findings)
        self.sub.appetite_status = "exception" if self.referral else "needs_review" if industry_open else "within_appetite"
        self.a.status, self.a.step, self.a.finished_at = "partial" if self.failures else "complete", "done", now()
        self.a.error = "; ".join(self.failures)[:4000]
        self.sub.current_assessment_id = self.a.id
        refresh_stage(self.db, self.sub)
        audit.record(self.db, "assessment.completed", f"Assessment v{self.a.version} {self.a.status}; priority {self.sub.priority}",
                     submission_id=self.sub.id, data={"assessment_id": self.a.id, "status": self.a.status, "reasons": reasons})
        self.db.commit()
