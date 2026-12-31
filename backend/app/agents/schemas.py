"""Structured outputs exchanged between agents.

No Optional and no defaults, on purpose: lyzr-adk 0.1.13 rewrites Optional[X] to plain X when it
builds the strict JSON schema, so a model could never answer null and would be pushed to invent a
value. "NOT_FOUND" and empty lists are the explicit ways to say "the documents do not say".
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict

from ..rules.guide_data import CONSTRUCTION, INDUSTRIES

DocType = Literal["application", "property_schedule", "loss_history", "broker_note", "supporting_document", "unknown"]
FieldName = Literal[
    "company_name", "mailing_address", "fein", "industry", "naics_code", "operations", "years_in_business",
    "employees", "annual_revenue", "effective_date", "gl_occurrence_limit", "gl_aggregate_limit",
    "total_insured_value", "valuation_basis", "hazardous_materials", "fire_protection", "loss_statement",
    "no_claims_statement", "loss_period", "broker_name", "broker_contact"]
LocationField = Literal[
    "address", "city", "state", "occupancy", "construction", "year_built", "sprinklered", "building_value",
    "contents_value", "business_income_value", "stated_total"]
ClaimField = Literal["date_of_loss", "line", "description", "status", "paid", "reserved", "incurred"]
IndustryCode = Literal[tuple(INDUSTRIES) + ("unclear",)]
ConstructionCode = Literal[tuple(CONSTRUCTION) + ("unclear",)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- 1. Classification and extraction (runs once per document) ---
class FieldItem(Strict):
    name: FieldName
    value: str
    source_ref: str
    confidence: float


class LocationItem(Strict):
    name: LocationField
    value: str
    source_ref: str
    confidence: float


class ClaimItem(Strict):
    name: ClaimField
    value: str
    source_ref: str
    confidence: float


class ExtractedLocation(Strict):
    location_no: str
    attributes: list[LocationItem]


class ExtractedClaim(Strict):
    claim_no: str
    attributes: list[ClaimItem]


class MissingField(Strict):
    field: str
    reason: str


class ExtractionOutput(Strict):
    document_type: DocType
    document_type_reason: str
    fields: list[FieldItem]
    locations: list[ExtractedLocation]
    claims: list[ExtractedClaim]
    missing_fields: list[MissingField]


# --- 2. Validation ---
class Discrepancy(Strict):
    kind: Literal["company_details", "operations", "locations", "values", "claims", "coverage", "dates", "other"]
    title: str
    explanation: str
    nature: Literal["inconsistent", "missing", "needs_judgement"]
    evidence_refs: list[str]
    recommended_action: str


class ValidationOutput(Strict):
    discrepancies: list[Discrepancy]
    overall_comment: str


# --- 3. TIV reconciliation ---
class TivObservation(Strict):
    kind: Literal["missing_location", "duplicate_location", "conflicting_value", "missing_valuation", "context"]
    title: str
    explanation: str
    evidence_refs: list[str]
    question_for_reviewer: str


class TivOutput(Strict):
    explanation: str
    observations: list[TivObservation]


# --- 4. Appetite screening ---
class OperationMapping(Strict):
    description: str
    industry_code: IndustryCode
    evidence_refs: list[str]
    confidence: float
    reasoning: str


class LocationMapping(Strict):
    location_key: str
    state_code: str
    construction_code: ConstructionCode
    sprinklered: Literal["yes", "no", "partial", "not_stated"]
    evidence_refs: list[str]
    confidence: float
    reasoning: str


class RuleObservation(Strict):
    rule_code: str
    explanation: str
    evidence_refs: list[str]


class AppetiteOutput(Strict):
    operations: list[OperationMapping]
    locations: list[LocationMapping]
    hazardous_materials: Literal["yes", "no", "not_stated"]
    hazardous_materials_refs: list[str]
    hazardous_materials_reasoning: str
    triggered_rules: list[RuleObservation]


# --- 5. Risk analysis ---
class RiskFactor(Strict):
    category: Literal["property", "general_liability", "operations", "claims"]
    title: str
    explanation: str
    evidence_refs: list[str]
    further_assessment: str


class RiskOutput(Strict):
    claims_summary: str
    risk_factors: list[RiskFactor]


# --- 6. Summary ---
class KeyPoint(Strict):
    text: str
    finding_ids: list[int]


class MissingInformation(Strict):
    item: str
    why_it_matters: str


class SummaryOutput(Strict):
    headline: str
    executive_summary: str
    key_points: list[KeyPoint]
    missing_information: list[MissingInformation]
    recommended_action: Literal["mandatory_referral", "verify_tiv", "request_broker_clarification", "underwriter_review"]
    rationale: str
    clarification_needed: bool
    clarification_subject: str
    clarification_body: str


# --- Question assistant (outside the workflow) ---
class AskParagraph(Strict):
    text: str
    sources: list[str]


class AskOutput(Strict):
    found: bool
    paragraphs: list[AskParagraph]
