"""Answers a question from the saved records. It reads, and it cannot change anything.

Python picks the records and writes them down with their links. One agent call turns them into an answer. Python then
drops any source that was not given and points out any figure that is not in the records."""
import re

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import worklist
from .agents import pipeline
from .models import (AssistantQuestion, Broker, Claim, ClarificationRequest, Client, Decision, ExtractedField, Finding,
                     HumanReview, Recommendation, SourceReference, Submission, User)
from .rules.authority import RANK_NAMES
from .workflow import authority_for

MAX_FOCUS, MAX_LISTED, MAX_HITS, MAX_EXCEPTIONS = 3, 60, 30, 40
COMMON_WORDS = set("""about after also always amount another application because been before being between broker brokers business client clients
    could details document documents does done each every find from give gives have here how insurance insured into know latest list made make many
    more most much name named need needs only other over please received said says shall should show some submission submissions tell than that their
    them then there these they this those total value values want were what when where which while will with would your""".split())
STATE = {"RED": "must be referred or settled", "YELLOW": "missing or does not match", "GREY": "needs judgement", "GREEN": "checked and within the guide"}
PLAIN = {"tiv_verification": "insured value must be confirmed", "wrong_documents": "not insurance documents", "within_appetite": "within the appetite guide",
         "exception": "outside the appetite guide, must be referred", "verification_required": "needs checking", "reconciled": "figures agree",
         "human_verified": "confirmed by a person"}


def plain(code: str) -> str:
    return PLAIN.get(code, code.replace("_", " "))


def usd(v) -> str:
    return "not stated" if v is None else f"${v:,.2f}".removesuffix(".00")


def day(d) -> str:
    return f"{d:%B} {d.day}, {d.year}"


class Records:
    def __init__(self):
        self.lines: list[str] = []
        self.links: dict[str, dict] = {}

    def heading(self, text: str) -> None:
        self.lines.append(f"\n{text}")

    def add(self, text: str, label: str, href: str) -> None:
        rid = f"R{len(self.links) + 1}"
        self.links[rid] = {"label": label, "href": href}
        self.lines.append(f"[{rid}] {' '.join(text.split())[:700]}")


def words_of(text: str) -> list[str]:
    return list(dict.fromkeys(w for w in re.findall(r"[a-z0-9]{4,}", text.lower()) if w not in COMMON_WORDS))[:8]


def named(db: Session, question: str) -> tuple[list[int], list[int]]:
    """Submissions the question names (by reference, client ID or business), and those of a broker it names."""
    q, direct, by_broker = f" {' '.join(re.findall(r'[a-z0-9]+', question.lower()))} ", [], []

    def says(text: str) -> bool:
        return f" {' '.join(re.findall(r'[a-z0-9]+', text.lower()))} " in q
    for sid, ref, business, client_id, broker in db.execute(select(
            Submission.id, Submission.reference, Submission.business_name, Submission.client_id, Broker.name)
            .join(Broker, Broker.id == Submission.broker_id).order_by(Submission.id.desc())):
        first = (re.findall(r"[a-z0-9]+", business.lower()) or [""])[0]
        known = business != pipeline.PENDING_NAME
        if says(ref) or (client_id and says(f"CL-{client_id:05d}")) or (known and (says(business) or (
                len(first) >= 4 and first not in COMMON_WORDS and says(first)))):
            direct.append(sid)
        elif says(" ".join(broker.split()[:2])):
            by_broker.append(sid)
    return direct, by_broker


def source_label(s: SourceReference | None, filename: str) -> str:
    if not s:
        return filename
    return f"{filename}, page {s.page}" if s.page else f"{filename}, cell {s.cell}"


def describe(db: Session, r: Records, sub: Submission, user: User) -> None:
    """Everything recorded about one submission, from its current assessment."""
    name, base, aid = sub.business_name, f"/submissions/{sub.id}", sub.current_assessment_id
    docs = {d.id: d.filename for d in sub.documents}
    r.heading(f"ABOUT {sub.reference}, {name}")
    step = {"action": "None. The decision is recorded", "why": "", "section": "decision"} if sub.stage == "decided" else worklist.next_step(db, sub, user)
    r.add(f"Next step for the person asking: {step['action']}. {step['why']}", "Next step", f"{base}?tab={step['section']}")
    r.add(f"Assigned underwriter: {sub.assigned_to.name if sub.assigned_to else 'nobody yet'}. Documents: {', '.join(docs.values()) or 'none'}.", "Submission", base)
    auth = authority_for(db, sub.id, aid)
    tiv, calc = auth["tiv"], auth["tiv"]["calc"]
    if calc:
        who = f"Confirmed by {tiv['review'].user.name}: {tiv['review'].reason}" if tiv["review"] else "Figures agree." if tiv["verified"] else "Not confirmed, so nobody can quote or decline yet."
        r.add(f"Insured value (TIV). Application says {usd(calc.application_tiv)}. Property schedule says {usd(calc.schedule_stated_tiv)}. "
              f"Schedule rows add up to {usd(calc.schedule_calculated_tiv)}. {who} "
              f"Role needed to decide: {RANK_NAMES.get(auth['rank'], 'not known until the value is confirmed')}. {auth['reason']}", "Insured value", f"{base}?tab=tiv")
        for x in calc.discrepancies:
            r.add(f"Insured value, point to settle: {x['title']}. {x['detail']}", "Insured value", f"{base}?tab=tiv")
        for b in calc.breakdown:
            r.add(f"Location {b['location_no']}, {b['address']}: total {usd(float(b['calculated']))}", f"Location {b['location_no']}", f"{base}?tab=tiv")
    rec = aid and db.scalar(select(Recommendation).where(Recommendation.assessment_id == aid))
    if rec:
        r.add(f"Recommended workflow step: {plain(rec.system_action)}. {rec.system_reason}", "Recommendation", f"{base}?tab=summary")
        if rec.claims_summary:
            r.add(f"Claims summary: {rec.claims_summary}", "Claims history", f"{base}?tab=facts")
    changed = {h.target_id: h for h in db.scalars(select(HumanReview).where(
        HumanReview.submission_id == sub.id, HumanReview.kind == "finding_override").order_by(HumanReview.id))}
    for f in db.scalars(select(Finding).where(Finding.assessment_id == aid).order_by(Finding.id)):
        h = changed.get(f.id)
        state = STATE[h.data["new_colour"] if h else f.colour]
        r.add(f"Check, {state}: {f.criterion}. {f.explanation}{f' Rule {f.rule_code}.' if f.rule_code else ''}{' Must be referred.' if f.is_exception else ''}"
              f"{f' {h.user.name} changed this result: {h.reason}' if h else ''}", f.criterion, finding_link(base, f))
    for f in db.scalars(select(ExtractedField).where(ExtractedField.assessment_id == aid, ExtractedField.value != "").order_by(ExtractedField.id).limit(150)):
        if f.entity != "claim":  # claims follow as whole rows
            r.add(field_text(f), source_label(f.source, docs[f.document_id]), field_link(base, f))
    for c in db.scalars(select(Claim).where(Claim.assessment_id == aid).order_by(Claim.id).limit(60)):
        r.add(f"Claim {c.claim_no}, {c.date_of_loss}, {c.line}: {c.description}. {c.status}. Incurred {usd(c.incurred)}", f"Claim {c.claim_no}", f"{base}?tab=facts")
    for c in db.scalars(select(ClarificationRequest).where(ClarificationRequest.submission_id == sub.id, ClarificationRequest.status != "superseded")):
        r.add(f"Question to the broker, {plain(c.status)}: {c.revisions[-1].subject}. {c.revisions[-1].body}", "Question to the broker", f"{base}?tab=clarification")
    for d in db.scalars(select(Decision).where(Decision.submission_id == sub.id).order_by(Decision.id)):
        r.add(f"Decision on {day(d.created_at)} by {d.user.name}: {d.outcome}. Reason: {d.reason}", "Decision", f"{base}?tab=decision")


def field_text(f: ExtractedField) -> str:
    of = "" if f.entity == "business" else f"{f.entity.capitalize()} {f.entity_no}, "
    doubt = "" if f.verification in ("matched", "human_corrected") else " (not confirmed at its source)"
    return f"{of}{f.name.replace('_', ' ')}: {f.value}{doubt}"


def field_link(base: str, f: ExtractedField) -> str:
    return f"{base}?tab=facts" + (f"&source={f.source.ref}" if f.source else "")


def finding_link(base: str, f: Finding) -> str:
    return f"{base}?tab=assessment&finding={f.id}" + (f"&source={f.evidence[0]}" if f.evidence else "")


def search(db: Session, r: Records, words: list[str], skip: list[int]) -> list[int]:
    """Finds the question's words in the values and findings of every other submission."""
    if not words:
        return []
    hits = []
    for f, sub in db.execute(select(Finding, Submission).join(Submission, Submission.current_assessment_id == Finding.assessment_id).where(
            Submission.id.not_in(skip), or_(*[or_(Finding.explanation.icontains(w, autoescape=True), Finding.criterion.icontains(w, autoescape=True)) for w in words]))
            .order_by(Finding.id.desc()).limit(300)):
        hits.append((sub, f"Check, {STATE[f.colour]}: {f.criterion}. {f.explanation}", f.criterion, finding_link(f"/submissions/{sub.id}", f)))
    for f, sub in db.execute(select(ExtractedField, Submission).join(Submission, Submission.current_assessment_id == ExtractedField.assessment_id).where(
            Submission.id.not_in(skip), or_(*[ExtractedField.value.icontains(w, autoescape=True) for w in words])).order_by(ExtractedField.id.desc()).limit(300)):
        name = next(d.filename for d in sub.documents if d.id == f.document_id)
        hits.append((sub, field_text(f), source_label(f.source, name), field_link(f"/submissions/{sub.id}", f)))
    hits.sort(key=lambda h: -sum(w in h[1].lower() for w in words))
    if hits:
        r.heading("FOUND IN OTHER SUBMISSIONS by the words of the question")
    for sub, text, label, href in hits[:MAX_HITS]:
        r.add(f"{sub.reference}, {sub.business_name}. {text}", f"{sub.business_name}: {label}", href)
    return list(dict.fromkeys(h[0].id for h in hits[:MAX_HITS]))


def gather(db: Session, user: User, question: str, page: list[int], earlier: list[AssistantQuestion]) -> tuple[Records, list[int]]:
    direct, by_broker = named(db, question)
    focus = list(dict.fromkeys(direct + page))[:MAX_FOCUS]
    if not focus and earlier:
        focus = earlier[-1].focus[:MAX_FOCUS]
    r = Records()
    r.heading("COUNTS over all submissions")
    total = db.scalar(select(func.count()).select_from(Submission))
    r.add(f"Submissions: {total}. Clients: {db.scalar(select(func.count()).select_from(Client))}.", "All submissions", "/submissions")
    for title, column in (("Stage", Submission.stage), ("Appetite guide", Submission.appetite_status), ("Insured value", Submission.tiv_status), ("Priority", Submission.priority)):
        r.add(f"{title}: " + ", ".join(f"{plain(k)} {n}" for k, n in db.execute(select(column, func.count()).group_by(column).order_by(column))), "All submissions", "/submissions")
    outcomes = db.execute(select(Decision.outcome, func.count()).group_by(Decision.outcome)).all()
    r.add("Decisions recorded: " + (", ".join(f"{k} {n}" for k, n in outcomes) or "none"), "All submissions", "/submissions")
    for sid in focus:
        describe(db, r, db.get(Submission, sid), user)
    found = search(db, r, words_of(question), focus)
    if not focus and re.search(r"\b(my|me|i|today|next|attention|waiting|urgent)\b", question.lower()):
        work = [w for w in worklist.for_user(db, user)["yours"]][:15]
        r.heading("WORK LIST of the person asking, most urgent first")
        for w in work:
            r.add(f"{w['reference']}, {w['business_name']}: {w['action']}. {w['why']}", w["business_name"], f"/submissions/{w['id']}?tab={w['section']}")
        if not work:
            r.add("Nothing needs this person now.", "My work", "/")
    first = list(dict.fromkeys(focus + by_broker + found))
    rest = db.scalars(select(Submission.id).where(Submission.id.not_in(first)).order_by(Submission.id.desc()).limit(MAX_LISTED)).all()
    listed = (first + list(rest))[:MAX_LISTED]
    r.heading(f"LIST OF SUBMISSIONS, {len(listed)} of {total}{'' if len(listed) == total else '. This list is not complete'}")
    last = {d.submission_id: d for d in db.scalars(select(Decision).where(Decision.submission_id.in_(listed)).order_by(Decision.id))}
    for s in db.scalars(select(Submission).where(Submission.id.in_(listed)).order_by(Submission.id.desc())):
        d = last.get(s.id)
        r.add(f"{s.reference}, {s.business_name}, from {s.broker.name}{f', client {s.client.reference}' if s.client else ''}, received {day(s.received_at)}. Stage: {plain(s.stage)}. "
              f"Priority: {s.priority}. Appetite guide: {plain(s.appetite_status)}. Insured value: {plain(s.tiv_status)}. "
              f"Decision: {f'{d.outcome} by {d.user.name}' if d else 'none yet'}.", f"{s.business_name}, {s.reference}", f"/submissions/{s.id}")
    # The reasons too: a list that only says "outside the guide" would make the answer say that no reason is recorded.
    exceptions = db.execute(select(Finding, Submission).join(Submission, Submission.current_assessment_id == Finding.assessment_id).where(
        Finding.is_exception, Submission.id.in_(listed), Submission.id.not_in(focus)).order_by(Submission.id.desc(), Finding.id).limit(MAX_EXCEPTIONS + 1)).all()
    if exceptions:
        r.heading(f"EXCEPTIONS TO THE APPETITE GUIDE in this list{'. More exist than are shown' if len(exceptions) > MAX_EXCEPTIONS else ''}")
    for f, s in exceptions[:MAX_EXCEPTIONS]:
        r.add(f"{s.reference}, {s.business_name}: {f.criterion}. {f.explanation[:200]}", f"{s.business_name}: {f.criterion}", finding_link(f"/submissions/{s.id}", f))
    return r, focus


def message(question: str, user: User, r: Records, earlier: list[AssistantQuestion]) -> str:
    talk = "\n".join(f"Q: {q.question}\nA: {' '.join(p['text'] for p in q.answer['paragraphs'])}" for q in earlier if q.answer)
    return (f"QUESTION from {user.name}, {user.role.name}:\n{question}\n\nEARLIER IN THIS CONVERSATION:\n{talk or 'Nothing.'}\n\n"
            f"RECORDS:{chr(10).join(['', *r.lines])}")


def figures(text: str) -> set[str]:
    return {n for n in (m.replace(",", "").rstrip(".") for m in re.findall(r"\d[\d,]*(?:\.\d+)?", text)) if len(re.sub(r"\D", "", n)) >= 3}


def check(output, r: Records, question: str) -> dict:
    known = figures("\n".join(r.lines)) | figures(question)
    paragraphs, odd = [], []
    for p in output.paragraphs:
        links = {r.links[i]["href"]: r.links[i] for i in p.sources if i in r.links}
        paragraphs.append({"text": p.text, "sources": list(links.values())[:4]})
        odd += sorted(figures(p.text) - known)
    return {"found": output.found and bool(paragraphs), "paragraphs": paragraphs, "unknown_figures": odd}
