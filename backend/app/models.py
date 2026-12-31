"""Relational schema.

Tables listed in IMMUTABLE_TABLES are append-only; a database trigger (see the
first migration) rejects UPDATE, DELETE and TRUNCATE, so history survives even a
bug in this application.
"""
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (BigInteger, Boolean, DateTime, ForeignKey, Identity, Index, Integer,
                        LargeBinary, Numeric, String, Text, UniqueConstraint, text)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, deferred, mapped_column, relationship

from .db import Base

IMMUTABLE_TABLES = [
    "documents",
    "source_references", "agent_executions", "extracted_fields", "locations", "property_schedules",
    "claims", "tiv_calculations", "findings", "recommendations", "clarification_revisions",
    "human_reviews", "decisions", "audit_events", "assistant_questions",
]

Money = Numeric(18, 2)


def now() -> datetime:
    return datetime.now(timezone.utc)


def pk():
    return mapped_column(Integer, primary_key=True)


def fk(target: str, nullable: bool = False):
    return mapped_column(ForeignKey(target), nullable=nullable, index=True)


def ts():
    return mapped_column(DateTime(timezone=True), default=now)


# ---------- people ----------
class Role(Base):
    __tablename__ = "roles"
    id: Mapped[int] = pk()
    key: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    # 0 = no decision authority, 1 = Underwriter, 2 = Senior Underwriter, 3 = CUO
    authority_rank: Mapped[int] = mapped_column(Integer, default=0)
    permissions: Mapped[list["Permission"]] = relationship(secondary="role_permissions")


class Permission(Base):
    __tablename__ = "permissions"
    id: Mapped[int] = pk()
    key: Mapped[str] = mapped_column(String(60), unique=True)


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), primary_key=True)
    permission_id: Mapped[int] = mapped_column(ForeignKey("permissions.id"), primary_key=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = pk()
    email: Mapped[str] = mapped_column(String(200), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(300))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    role_id: Mapped[int] = fk("roles.id")
    role: Mapped[Role] = relationship(lazy="joined")


class Broker(Base):
    __tablename__ = "brokers"
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(200), unique=True)
    email: Mapped[str] = mapped_column(String(200), default="")


class Client(Base):
    """The business being insured. Every submission for it is filed here, whichever broker sent it."""
    __tablename__ = "clients"
    __table_args__ = (Index("one_client_per_fein", "fein", unique=True, postgresql_where=text("fein <> ''")),)
    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(200))
    name_key: Mapped[str] = mapped_column(String(200), index=True)  # the name without case and punctuation, for matching
    fein: Mapped[str] = mapped_column(String(20), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = ts()
    created_by_id: Mapped[int | None] = fk("users.id", True)

    @property
    def reference(self) -> str:
        return f"CL-{self.id:05d}"


# ---------- appetite guide ----------
class GuideVersion(Base):
    __tablename__ = "appetite_guide_versions"
    __table_args__ = (
        Index("one_published_guide", "status", unique=True, postgresql_where=text("status = 'published'")),
        Index("one_draft_guide", "status", unique=True, postgresql_where=text("status = 'draft'")))
    id: Mapped[int] = pk()
    version: Mapped[int] = mapped_column(Integer, unique=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | published | retired
    notes: Mapped[str] = mapped_column(Text, default="")
    settings: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = ts()
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by_id: Mapped[int | None] = fk("users.id", True)
    rules: Mapped[list["AppetiteRule"]] = relationship(order_by="AppetiteRule.code")


class AppetiteRule(Base):
    __tablename__ = "appetite_rules"
    __table_args__ = (UniqueConstraint("guide_version_id", "code"),)
    id: Mapped[int] = pk()
    guide_version_id: Mapped[int] = fk("appetite_guide_versions.id")
    code: Mapped[str] = mapped_column(String(20))
    page: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(30))
    criterion: Mapped[str] = mapped_column(String(80))
    scope: Mapped[str] = mapped_column(String(20))  # submission | location | operation
    fact: Mapped[str] = mapped_column(String(40))
    op: Mapped[str] = mapped_column(String(10))
    value: Mapped[object] = mapped_column(JSONB)
    outcome: Mapped[str] = mapped_column(String(20))  # eligible | refer | outside | info
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


# ---------- submission ----------
class Submission(Base):
    """Only workflow position lives here; every assessed fact is in a versioned child table."""
    __tablename__ = "submissions"
    id: Mapped[int] = pk()
    reference: Mapped[str] = mapped_column(String(30), unique=True)
    business_name: Mapped[str] = mapped_column(String(200))
    broker_id: Mapped[int] = fk("brokers.id")
    client_id: Mapped[int | None] = fk("clients.id", True)  # empty until the business is known
    received_at: Mapped[datetime] = ts()
    stage: Mapped[str] = mapped_column(String(40), default="received", index=True)
    priority: Mapped[str] = mapped_column(String(20), default="unrated")
    appetite_status: Mapped[str] = mapped_column(String(30), default="not_assessed")
    tiv_status: Mapped[str] = mapped_column(String(30), default="not_calculated")
    # Sticky: once an exception is seen, later versions cannot remove the referral duty.
    mandatory_referral: Mapped[bool] = mapped_column(Boolean, default=False)
    current_assessment_id: Mapped[int | None] = mapped_column(Integer)
    assigned_to_id: Mapped[int | None] = fk("users.id", True)
    broker: Mapped[Broker] = relationship(lazy="joined")
    client: Mapped[Client | None] = relationship(lazy="joined")
    assigned_to: Mapped[User | None] = relationship(lazy="joined")
    documents: Mapped[list["Document"]] = relationship(order_by="Document.id")


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = pk()
    submission_id: Mapped[int] = fk("submissions.id")
    label: Mapped[str] = mapped_column(String(10))  # D1, D2 ... the name agents cite
    filename: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(10))  # pdf | xlsx
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size: Mapped[int] = mapped_column(Integer)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    parse_status: Mapped[str] = mapped_column(String(20), default="pending")  # parsed | partial | failed
    parse_notes: Mapped[list] = mapped_column(JSONB, default=list)
    uploaded_at: Mapped[datetime] = ts()
    uploaded_by_id: Mapped[int | None] = fk("users.id", True)
    content: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    parsed: Mapped[dict] = deferred(mapped_column(JSONB, default=dict))


class SourceReference(Base):
    """One citable place: a PDF line with its box, or a spreadsheet cell."""
    __tablename__ = "source_references"
    id: Mapped[int] = pk()
    document_id: Mapped[int] = fk("documents.id")
    ref: Mapped[str] = mapped_column(String(160), index=True)  # D1:p2:l14 or D2:Schedule!F7
    page: Mapped[int | None] = mapped_column(Integer)
    sheet: Mapped[str | None] = mapped_column(String(100))
    cell: Mapped[str | None] = mapped_column(String(12))
    bbox: Mapped[list | None] = mapped_column(JSONB)  # x0,y0,x1,y1 as fractions of the page
    text: Mapped[str] = mapped_column(Text)


class Assessment(Base):
    """One immutable-by-convention run. Status moves running -> complete/partial/failed once."""
    __tablename__ = "assessments"
    __table_args__ = (
        UniqueConstraint("submission_id", "version"),
        Index("one_running_assessment", "submission_id", unique=True, postgresql_where=text("status = 'running'")))
    id: Mapped[int] = pk()
    submission_id: Mapped[int] = fk("submissions.id")
    version: Mapped[int] = mapped_column(Integer)
    guide_version_id: Mapped[int] = fk("appetite_guide_versions.id")
    documents_used: Mapped[list] = mapped_column(JSONB)  # [{label, filename, sha256}]
    trigger: Mapped[str] = mapped_column(String(60))
    own_key: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # the person's own agent key, not the server's
    status: Mapped[str] = mapped_column(String(20), default="running")
    step: Mapped[str] = mapped_column(String(60), default="queued")
    error: Mapped[str] = mapped_column(Text, default="")
    priority_reasons: Mapped[list] = mapped_column(JSONB, default=list)
    started_at: Mapped[datetime] = ts()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    guide_version: Mapped[GuideVersion] = relationship()


class LyzrAgent(Base):
    """Agents registered on the Lyzr platform; a changed definition registers a new one."""
    __tablename__ = "lyzr_agents"
    __table_args__ = (UniqueConstraint("agent_key", "config_hash", "base_url"),)
    id: Mapped[int] = pk()
    agent_key: Mapped[str] = mapped_column(String(40))
    config_hash: Mapped[str] = mapped_column(String(64))
    base_url: Mapped[str] = mapped_column(String(200))
    lyzr_agent_id: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = ts()


class AgentExecution(Base):
    __tablename__ = "agent_executions"
    id: Mapped[int] = pk()
    assessment_id: Mapped[int] = fk("assessments.id")
    agent_key: Mapped[str] = mapped_column(String(40))
    target: Mapped[str] = mapped_column(String(120), default="")  # document label for extraction
    status: Mapped[str] = mapped_column(String(20))  # succeeded | failed | not_configured
    platform: Mapped[str] = mapped_column(String(20), default="lyzr", server_default="lyzr")
    live: Mapped[bool] = mapped_column(Boolean)  # False = ran against a test stub, not the real platform
    lyzr_agent_id: Mapped[str] = mapped_column(String(100), default="")  # empty on other platforms
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # set when this is a saved reply from an earlier run
    session_id: Mapped[str] = mapped_column(String(80), default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    attempts: Mapped[list] = mapped_column(JSONB, default=list)
    input_sha256: Mapped[str] = mapped_column(String(64))
    input_text: Mapped[str] = deferred(mapped_column(Text))
    raw_output: Mapped[str] = mapped_column(Text, default="")
    output: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = ts()
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)


class _Extracted:
    """Value + evidence columns shared by everything read out of a document."""
    id: Mapped[int] = pk()
    value: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float] = mapped_column(Numeric(4, 3), default=0)
    # matched | unmatched | source_not_found | missing | human_corrected
    verification: Mapped[str] = mapped_column(String(20))


class ExtractedField(_Extracted, Base):
    __tablename__ = "extracted_fields"
    assessment_id: Mapped[int] = fk("assessments.id")
    document_id: Mapped[int] = fk("documents.id")
    entity: Mapped[str] = mapped_column(String(20))  # business | location | claim
    entity_no: Mapped[str] = mapped_column(String(40), default="")
    name: Mapped[str] = mapped_column(String(60))
    source_reference_id: Mapped[int | None] = fk("source_references.id", True)
    note: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[SourceReference | None] = relationship(lazy="joined")


class Location(Base):
    __tablename__ = "locations"
    id: Mapped[int] = pk()
    assessment_id: Mapped[int] = fk("assessments.id")
    document_id: Mapped[int] = fk("documents.id")
    location_no: Mapped[str] = mapped_column(String(40))
    address: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[str] = mapped_column(String(40), default="")
    construction: Mapped[str] = mapped_column(String(120), default="")
    year_built: Mapped[int | None] = mapped_column(Integer)
    building_value: Mapped[Decimal | None] = mapped_column(Money)
    contents_value: Mapped[Decimal | None] = mapped_column(Money)
    business_income_value: Mapped[Decimal | None] = mapped_column(Money)
    stated_total: Mapped[Decimal | None] = mapped_column(Money)
    refs: Mapped[dict] = mapped_column(JSONB, default=dict)  # column -> source ref


class PropertySchedule(Base):
    __tablename__ = "property_schedules"
    id: Mapped[int] = pk()
    assessment_id: Mapped[int] = fk("assessments.id")
    document_id: Mapped[int] = fk("documents.id")
    location_count: Mapped[int] = mapped_column(Integer)
    stated_total: Mapped[Decimal | None] = mapped_column(Money)
    calculated_total: Mapped[Decimal] = mapped_column(Money)


class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[int] = pk()
    assessment_id: Mapped[int] = fk("assessments.id")
    document_id: Mapped[int] = fk("documents.id")
    claim_no: Mapped[str] = mapped_column(String(60))
    date_of_loss: Mapped[str] = mapped_column(String(40), default="")
    line: Mapped[str] = mapped_column(String(80), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(40), default="")
    paid: Mapped[Decimal | None] = mapped_column(Money)
    reserved: Mapped[Decimal | None] = mapped_column(Money)
    incurred: Mapped[Decimal | None] = mapped_column(Money)
    refs: Mapped[dict] = mapped_column(JSONB, default=dict)


class TivCalculation(Base):
    __tablename__ = "tiv_calculations"
    id: Mapped[int] = pk()
    assessment_id: Mapped[int] = fk("assessments.id")
    status: Mapped[str] = mapped_column(String(30))  # reconciled | verification_required
    application_tiv: Mapped[Decimal | None] = mapped_column(Money)
    schedule_stated_tiv: Mapped[Decimal | None] = mapped_column(Money)
    schedule_calculated_tiv: Mapped[Decimal | None] = mapped_column(Money)
    breakdown: Mapped[list] = mapped_column(JSONB)
    discrepancies: Mapped[list] = mapped_column(JSONB)
    methodology: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)


class Finding(Base):
    """One criterion, one colour."""
    __tablename__ = "findings"
    id: Mapped[int] = pk()
    assessment_id: Mapped[int] = fk("assessments.id")
    origin: Mapped[str] = mapped_column(String(30))  # rules | tiv | checks | agent:<key>
    category: Mapped[str] = mapped_column(String(30))
    criterion: Mapped[str] = mapped_column(String(200))
    colour: Mapped[str] = mapped_column(String(10))
    is_exception: Mapped[bool] = mapped_column(Boolean, default=False)
    unread: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # text is there but could not be read
    explanation: Mapped[str] = mapped_column(Text)
    rule_code: Mapped[str] = mapped_column(String(20), default="")
    rule_page: Mapped[int | None] = mapped_column(Integer)
    rule_text: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[list] = mapped_column(JSONB, default=list)  # source refs, all verified to exist
    recommended_action: Mapped[str] = mapped_column(Text, default="")


class Recommendation(Base):
    __tablename__ = "recommendations"
    id: Mapped[int] = pk()
    assessment_id: Mapped[int] = fk("assessments.id")
    system_action: Mapped[str] = mapped_column(String(40))  # deterministic, governs the workflow
    system_reason: Mapped[str] = mapped_column(Text)
    agent_action: Mapped[str] = mapped_column(String(40), default="")
    headline: Mapped[str] = mapped_column(Text, default="")
    executive_summary: Mapped[str] = mapped_column(Text, default="")
    rationale: Mapped[str] = mapped_column(Text, default="")
    claims_summary: Mapped[str] = mapped_column(Text, default="")
    key_points: Mapped[list] = mapped_column(JSONB, default=list)  # [{text, finding_ids}]
    missing_information: Mapped[list] = mapped_column(JSONB, default=list)
    finding_ids: Mapped[list] = mapped_column(JSONB, default=list)


# ---------- humans ----------
class ClarificationRequest(Base):
    __tablename__ = "broker_clarification_requests"
    id: Mapped[int] = pk()
    submission_id: Mapped[int] = fk("submissions.id")
    assessment_id: Mapped[int] = fk("assessments.id")
    # pending_approval | approved | rejected | sent | superseded
    status: Mapped[str] = mapped_column(String(20), default="pending_approval")
    approved_revision: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = ts()
    revisions: Mapped[list["ClarificationRevision"]] = relationship(order_by="ClarificationRevision.revision")


class ClarificationRevision(Base):
    __tablename__ = "clarification_revisions"
    __table_args__ = (UniqueConstraint("request_id", "revision"),)
    id: Mapped[int] = pk()
    request_id: Mapped[int] = fk("broker_clarification_requests.id")
    revision: Mapped[int] = mapped_column(Integer)
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    author_id: Mapped[int | None] = fk("users.id", True)  # null = drafted by the agent
    created_at: Mapped[datetime] = ts()


class HumanReview(Base):
    __tablename__ = "human_reviews"
    id: Mapped[int] = pk()
    submission_id: Mapped[int] = fk("submissions.id")
    assessment_id: Mapped[int] = fk("assessments.id")
    user_id: Mapped[int] = fk("users.id")
    kind: Mapped[str] = mapped_column(String(30))  # finding_override | field_correction | tiv_verification
    target_id: Mapped[int] = mapped_column(Integer, index=True)
    data: Mapped[dict] = mapped_column(JSONB)
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = ts()
    user: Mapped[User] = relationship(lazy="joined")


class Decision(Base):
    __tablename__ = "decisions"
    id: Mapped[int] = pk()
    submission_id: Mapped[int] = fk("submissions.id")
    assessment_id: Mapped[int] = fk("assessments.id")
    recommendation_id: Mapped[int | None] = fk("recommendations.id", True)
    guide_version_id: Mapped[int] = fk("appetite_guide_versions.id")
    user_id: Mapped[int] = fk("users.id")
    user_role: Mapped[str] = mapped_column(String(40))
    outcome: Mapped[str] = mapped_column(String(10))  # quote | decline | refer
    reason: Mapped[str] = mapped_column(Text)
    verified_tiv: Mapped[Decimal | None] = mapped_column(Money)
    required_rank: Mapped[int | None] = mapped_column(Integer)
    referred_to_rank: Mapped[int | None] = mapped_column(Integer)
    mandatory_referral: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = ts()
    user: Mapped[User] = relationship(lazy="joined")


class AssistantQuestion(Base):
    """A question to the assistant, with the records it was given and its exact reply."""
    __tablename__ = "assistant_questions"
    id: Mapped[int] = pk()
    user_id: Mapped[int] = fk("users.id")
    conversation: Mapped[str] = mapped_column(String(40), index=True)
    question: Mapped[str] = mapped_column(Text)
    focus: Mapped[list] = mapped_column(JSONB, default=list)  # submissions it was given in full
    status: Mapped[str] = mapped_column(String(20))
    answer: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    platform: Mapped[str] = mapped_column(String(20))
    live: Mapped[bool] = mapped_column(Boolean)
    lyzr_agent_id: Mapped[str] = mapped_column(String(100), default="")
    session_id: Mapped[str] = mapped_column(String(80), default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    agent_version: Mapped[str] = mapped_column(String(40), default="")
    own_key: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    attempts: Mapped[list] = mapped_column(JSONB, default=list)
    input_text: Mapped[str] = deferred(mapped_column(Text, nullable=False))
    raw_output: Mapped[str] = deferred(mapped_column(Text, nullable=False, default=""))
    error: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = ts()


class AuditEvent(Base):
    """Hash-chained: each row commits to the previous one, so tampering is detectable."""
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    submission_id: Mapped[int | None] = fk("submissions.id", True)
    actor_id: Mapped[int | None] = fk("users.id", True)
    actor: Mapped[str] = mapped_column(String(160))  # name at the time, or "system" / "agent:x"
    event: Mapped[str] = mapped_column(String(60), index=True)
    summary: Mapped[str] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    at: Mapped[datetime] = ts()
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))
