"""Version 1 of the FICTIONAL appetite guide. Seeds the database and generates the PDF."""

INDUSTRIES = {
    "offices": "Offices and professional services",
    "retail": "Retail stores",
    "restaurants": "Restaurants without deep-fat frying as the main operation",
    "standard_manufacturing": "Standard manufacturing (metal, plastics assembly, food packaging)",
    "warehousing": "Warehousing of ordinary, non-hazardous goods",
    "woodworking": "Woodworking and furniture manufacturing",
    "cold_storage": "Refrigerated warehousing using ammonia",
    "habitational": "Apartments and other habitational property",
    "contractors": "Trade contractors",
    "bars_nightclubs": "Bars, taverns and nightclubs",
    "chemical_processing": "Chemical processing, blending or manufacturing",
    "waste_treatment": "Waste treatment, recycling and disposal",
    "hazmat_storage": "Hazardous material storage",
    "explosives": "Explosives, fireworks and ammunition",
    "other": "Clearly identified operation that is not on this list",
}
CONSTRUCTION = {
    "reinforced_concrete": "Reinforced concrete / fire resistive",
    "masonry": "Masonry non-combustible",
    "steel_frame": "Steel frame / non-combustible metal",
    "joisted_masonry": "Joisted masonry",
    "frame": "Frame (wood) construction",
    "other": "Clearly identified construction that is not on this list",
}
ELIGIBLE_STATES = ["AZ", "CO", "GA", "IL", "IN", "MI", "MN", "MO", "NC", "OH", "PA", "TN", "TX", "UT", "VA", "WI"]
REFER_STATES = ["CA", "FL", "LA", "NY", "SC"]

R = []


def rule(code, page, category, criterion, scope, fact, op, value, outcome, title, text, action=""):
    if not action and outcome in ("refer", "outside"):
        action = "Refer. An appetite exception cannot be decided without a referral."
    R.append(dict(code=code, page=page, category=category, criterion=criterion, scope=scope, fact=fact, op=op,
                  value=value, outcome=outcome, title=title, text=text, action=action))


def _industry(code, page, key, outcome, extra=""):
    label = {"eligible": "eligible", "refer": "restricted", "outside": "outside appetite"}[outcome]
    rule(code, page, "industry", "Industry eligibility", "operation", "industry", "in", [key], outcome,
         f"{INDUSTRIES[key]}: {label}", f"{INDUSTRIES[key]} is {label}. {extra}".strip())


for i, (k, x) in enumerate([
        ("offices", "Includes accounting, legal, engineering and administrative occupancies."),
        ("retail", "Includes hardware, clothing, grocery and general merchandise."),
        ("restaurants", "Commercial cooking needs a serviced automatic extinguishing system."),
        ("standard_manufacturing", "Processes must not involve bulk flammable liquids."),
        ("warehousing", "Goods must be ordinary combustibles or non-combustible.")], 1):
    _industry(f"IND-10{i}", 6, k, "eligible", x)
for i, (k, x) in enumerate([
        ("woodworking", "Dust collection and housekeeping must be reviewed."),
        ("cold_storage", "Ammonia release and contamination exposure must be reviewed."),
        ("habitational", "Occupancy, age and life-safety features must be reviewed."),
        ("contractors", "Off-premises operations and subcontracting must be reviewed."),
        ("bars_nightclubs", "Alcohol service and assault exposure must be reviewed.")], 1):
    _industry(f"IND-20{i}", 7, k, "refer", x)
for i, (k, x) in enumerate([
        ("chemical_processing", "This applies to any part of the operation, not only the main one."),
        ("waste_treatment", "This includes wastewater treatment as a commercial service."),
        ("hazmat_storage", "This includes storage for others and incidental bulk storage."),
        ("explosives", "There is no minimum quantity.")], 1):
    _industry(f"IND-30{i}", 8, k, "outside", x)
_industry("IND-401", 9, "other", "refer", "An operation that is not listed is an exception to this guide.")

for i, (k, x) in enumerate([("reinforced_concrete", ""), ("masonry", ""),
                            ("steel_frame", "Combustible insulated panels are not steel frame for this rule.")], 1):
    rule(f"CON-10{i}", 10, "construction", "Building type", "location", "construction", "in", [k], "eligible",
         f"{CONSTRUCTION[k]}: eligible", f"{CONSTRUCTION[k]} is an eligible building type. {x}".strip())
rule("CON-201", 11, "construction", "Building type", "location", "construction", "in", ["joisted_masonry"], "refer",
     "Joisted masonry: restricted", "Joisted masonry buildings are restricted and must be referred.")
rule("CON-202", 11, "construction", "Building type", "location", "construction", "in", ["frame"], "refer",
     "Frame construction: restricted", "Frame construction is restricted and must be referred.")
rule("CON-203", 11, "construction", "Building type", "location", "construction", "in", ["other"], "refer",
     "Construction not listed: exception", "A building type that is not listed is an exception to this guide.")

rule("GEO-101", 12, "state", "State eligibility", "location", "state", "in", ELIGIBLE_STATES, "eligible",
     "State is eligible", "Property in these states is eligible: " + ", ".join(ELIGIBLE_STATES) + ".")
rule("GEO-201", 13, "state", "State eligibility", "location", "state", "in", REFER_STATES, "refer",
     "State is restricted", "Property in these states must be referred for catastrophe or legal environment review: "
     + ", ".join(REFER_STATES) + ".")
rule("GEO-301", 13, "state", "State eligibility", "location", "state", "not_in", ELIGIBLE_STATES + REFER_STATES,
     "outside", "State is outside appetite", "Property in any state not named in this section is outside appetite.")

rule("PRP-101", 14, "property", "Building age", "location", "year_built", "gte", 1980, "eligible",
     "Built in 1980 or later", "Buildings constructed in 1980 or later are eligible.")
rule("PRP-102", 14, "property", "Building age", "location", "year_built", "lt", 1980, "refer",
     "Built before 1980", "Buildings constructed before 1980 must be referred with details of roof, wiring, plumbing and heating updates.")
rule("PRP-201", 15, "property", "Fire protection", "location", "sprinklered", "in", ["yes"], "eligible",
     "Automatic sprinklers throughout", "A building with automatic sprinklers throughout is eligible.")
rule("PRP-202", 15, "property", "Fire protection", "location", "sprinklered", "in", ["no", "partial"], "refer",
     "Not fully sprinklered", "A building without automatic sprinklers throughout must be referred.")
rule("PRP-301", 16, "property", "Value at one location", "location", "location_tiv", "lte", 40_000_000, "eligible",
     "Location value within $40 million", "Insured value up to and including $40 million at one location is eligible.")
rule("PRP-302", 16, "property", "Value at one location", "location", "location_tiv", "gt", 40_000_000, "refer",
     "Location value above $40 million", "Insured value above $40 million at one location must be referred for accumulation review.")

rule("GLX-101", 17, "general_liability", "GL occurrence limit", "submission", "gl_occurrence_limit", "lte", 1_000_000,
     "eligible", "Occurrence limit within $1 million", "General liability occurrence limits up to and including $1 million are eligible.")
rule("GLX-102", 17, "general_liability", "GL occurrence limit", "submission", "gl_occurrence_limit", "gt", 1_000_000,
     "refer", "Occurrence limit above $1 million", "General liability occurrence limits above $1 million must be referred.")
rule("GLX-103", 17, "general_liability", "GL aggregate limit", "submission", "gl_aggregate_limit", "lte", 2_000_000,
     "eligible", "Aggregate limit within $2 million", "General liability aggregate limits up to and including $2 million are eligible.")
rule("GLX-104", 17, "general_liability", "GL aggregate limit", "submission", "gl_aggregate_limit", "gt", 2_000_000,
     "refer", "Aggregate limit above $2 million", "General liability aggregate limits above $2 million must be referred.")
rule("GLX-201", 18, "general_liability", "Hazardous materials", "submission", "hazardous_materials", "in", ["no"],
     "eligible", "No hazardous materials reported", "Operations that store and use no hazardous materials are eligible.")
rule("GLX-202", 18, "general_liability", "Hazardous materials", "submission", "hazardous_materials", "in", ["yes"],
     "refer", "Hazardous materials present", "Any storage or use of hazardous materials beyond retail or cleaning quantities must be referred.")

rule("CLM-101", 19, "claims", "Claim count (five years)", "submission", "claims_count", "lte", 3, "eligible",
     "Three claims or fewer", "Up to three claims in the most recent five years is eligible.")
rule("CLM-102", 19, "claims", "Claim count (five years)", "submission", "claims_count", "gt", 3, "refer",
     "More than three claims", "More than three claims in the most recent five years must be referred.")
rule("CLM-103", 19, "claims", "Largest claim", "submission", "largest_claim", "lte", 250_000, "eligible",
     "No claim above $250,000", "Submissions with no single claim above $250,000 incurred are eligible.")
rule("CLM-104", 19, "claims", "Largest claim", "submission", "largest_claim", "gt", 250_000, "refer",
     "A claim above $250,000", "Any single claim above $250,000 incurred must be referred.")

for code, doc, label, why in [
        ("DOC-101", "application", "Signed application form", "It states the operations, limits and values requested."),
        ("DOC-102", "property_schedule", "Property schedule with insured values", "TIV cannot be confirmed without it."),
        ("DOC-103", "loss_history", "Claims history for five years", "Loss experience cannot be assessed without it.")]:
    for op, outcome, title in (("eq", "eligible", "received"), ("eq", "info", "missing")):
        rule(code + ("" if outcome == "eligible" else "M"), 20, "documentation", label, "submission", f"has_{doc}",
             op, outcome == "eligible", outcome, f"{label} {title}", f"{label} is required. {why}",
             "" if outcome == "eligible" else f"Ask the broker for the {label.lower()}.")
RULES = R

# Narrative pages. Rule pages are filled from RULES at the matching page number.
PAGES = {
    1: ("Commercial Property and General Liability Underwriting Appetite Guide", [
        "Version 1", "FICTIONAL AND ILLUSTRATIVE. Created for a software demonstration.",
        "Tarnfield Commercial Insurance is a fictional company. This is not an official Tarnfield document, not "
        "insurance advice, and not a statement of any real insurer's appetite. Every threshold is invented."]),
    2: ("Contents and version control", None),
    3: ("Purpose and principles", [
        "This guide says which commercial property and general liability submissions fit the demonstration appetite.",
        "Principle 1. People make every insurance decision. Software prepares the submission.",
        "Principle 2. Every exception to this guide is referred, whatever the insured value.",
        "Principle 3. Insured value sets who may decide. It does not make a risk eligible or ineligible.",
        "Principle 4. Conflicting values are resolved by a person, with a written reason.",
        "Principle 5. A referral is a request for judgement. It is not a decline."]),
    4: ("How criteria are classified", [
        "RED: a confirmed appetite exception, a mandatory referral trigger or another critical issue.",
        "YELLOW: a missing document, an incomplete field, inconsistent information or a point the broker must clarify.",
        "GREEN: information that is verified and within this guide.",
        "GREY: ambiguous information, insufficient evidence or a point that needs professional judgement.",
        "Colours apply to one criterion at a time. They are never averaged into a single score."]),
    5: ("Decision authority", [
        "TIV up to and including $10 million: Underwriter.",
        "TIV above $10 million and up to and including $50 million: Senior Underwriter.",
        "TIV above $50 million: Chief Underwriting Officer.",
        "A TIV that has not been verified cannot be used to set authority.",
        "These limits are confirmed business requirements. They are fixed in the platform and cannot be edited with the rules."]),
    6: ("Eligible industries", ["Classify every operation the applicant carries out, not only the main one."]),
    7: ("Restricted industries", ["Restricted industries are exceptions. They must be referred with the information noted below."]),
    8: ("Ineligible industries", ["These industries are outside appetite. They are still referred, so a person confirms the outcome."]),
    9: ("Unlisted and mixed operations", [
        "Where an applicant has more than one operation, apply the industry rules to each. One exception is enough to require referral.",
        "Do not infer an operation from a company name alone. If the documents are unclear, the criterion is GREY."]),
    10: ("Eligible building types", ["Apply these rules to every building on the property schedule."]),
    11: ("Restricted building types", ["Mixed construction is classified by its most combustible major element."]),
    12: ("Eligible states", ["Apply this rule to the state where each property stands, not the mailing address."]),
    13: ("Restricted and ineligible states", ["One property in a restricted or ineligible state is enough to require referral."]),
    14: ("Property eligibility: building age", ["Use the original year of construction. Renovation dates are supporting information only."]),
    15: ("Property eligibility: fire protection", ["If sprinkler information is absent, the criterion is YELLOW until the broker confirms it."]),
    16: ("Property eligibility: values", [
        "TIV is the sum of building, contents and business income values at every scheduled location.",
        "The application total, the schedule total and the sum of the schedule rows must agree. A difference of more than $1 needs a person to verify the TIV."]),
    17: ("General liability eligibility: limits", ["Use the limits requested in the application."]),
    18: ("General liability eligibility: hazardous materials", ["Rely on the applicant's written answer and compare it with the described operations."]),
    19: ("Loss experience", ["Use incurred amounts: paid plus reserved. Count open and closed claims.",
                             "If no claims history is supplied, these criteria are YELLOW. Absence of a document is not evidence of no claims."]),
    20: ("Documentation requirements", ["A submission can be reviewed while documents are missing, but it cannot show as complete."]),
    21: ("Exceptions, referral and escalation", [
        "1. Any RED appetite rule makes referral mandatory.",
        "2. The referral goes to a Senior Underwriter, or to the Chief Underwriting Officer when TIV requires it.",
        "3. The person who refers an exception cannot also make the final decision on it.",
        "4. Correcting a source value creates a new assessment. It does not remove the duty to refer.",
        "5. The reason for every referral, quote or decline is recorded.",
        "Items 2 to 4 are demonstration assumptions and should be confirmed with the business."]),
    22: ("Glossary and change log", [
        "TIV: total insured value. Building, contents and business income values added together.",
        "Incurred: the amount paid on a claim plus the amount reserved.",
        "Exception: any result this guide marks as restricted, outside appetite or not listed.",
        "Loss run: a claims history issued by an insurer.",
        "Version 1: first demonstration release. Later versions are kept in the platform's guide editor."]),
}
