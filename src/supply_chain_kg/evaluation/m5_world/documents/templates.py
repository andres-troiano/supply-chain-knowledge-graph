"""Parameterized text templates with paraphrase families (M5.0 Stage A).

Every family is a list of ``str.format`` templates. Families differ in sentence
structure (active/passive, date-first/subject-first, clause order), not only in
vocabulary. Templates never contain scenario codes, filing ids, or other
administrative markers that could leak gold labels.

Conventions
-----------
* Entity placeholders (``{facility}``, ``{supplier}``, ``{item}``) receive the
  exact surface form chosen by the planner.
* Sentences are capitalised after formatting; the renderer anchors each mention
  to the exact text it appears as (so a sentence-initial ``{item}`` simply
  yields a capitalised surface form).
* Context / distractor sentences deliberately contain **no** named entities and
  state no PRODUCES / AFFECTS / OPERATES relationship.
"""

from __future__ import annotations

from datetime import date
from random import Random
from typing import Sequence

from supply_chain_kg.knowledge_extraction.models import DocumentType
from supply_chain_kg.models import IncidentStatus, IncidentType

_MONTHS = [
    "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December",
]


def format_date(value: date, style: int) -> str:
    """Render a date in one of three human styles (stable, locale-independent)."""
    month = _MONTHS[value.month - 1]
    if style % 3 == 0:
        return f"{value.day} {month} {value.year}"
    if style % 3 == 1:
        return f"{month} {value.day}, {value.year}"
    return value.isoformat()


def ucfirst(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def pick(rng: Random, options: Sequence[str]) -> str:
    return options[rng.randrange(len(options))]


def pick_pair(rng: Random, options: Sequence[tuple[str, str]]) -> tuple[str, str]:
    return options[rng.randrange(len(options))]


# ---------------------------------------------------------------------------
# Incident (AFFECTS) families
# ---------------------------------------------------------------------------

#: Noun phrases naming the cause, per incident type. Each is usable after
#: "by", "after", "due to", and as a sentence subject (via ``{Cause}``).
CAUSES: dict[IncidentType, list[str]] = {
    IncidentType.OUTAGE: [
        "a power outage",
        "an electrical supply failure",
        "a substation fault",
        "a grid disruption",
        "a transformer failure",
        "a prolonged loss of mains power",
    ],
    IncidentType.QUALITY_ISSUE: [
        "a quality issue",
        "a quality escape",
        "a contamination problem",
        "a batch defect",
        "a material quality deviation",
        "a recurring quality defect",
    ],
    IncidentType.LABOR_STRIKE: [
        "a labor strike",
        "a workers' strike",
        "industrial action by plant staff",
        "a walkout by production workers",
        "a strike by the on-site workforce",
        "a labor stoppage",
    ],
    IncidentType.NATURAL_DISASTER: [
        "flooding",
        "severe flooding",
        "a storm",
        "an earthquake",
        "a wildfire",
        "a flash flood",
    ],
}

#: Short labels used in titles and event descriptions.
TYPE_LABELS: dict[IncidentType, list[str]] = {
    IncidentType.OUTAGE: ["Power disruption", "Electrical outage", "Power supply failure"],
    IncidentType.QUALITY_ISSUE: ["Quality problem", "Quality issue", "Product quality concern"],
    IncidentType.LABOR_STRIKE: ["Labor action", "Strike", "Workforce stoppage"],
    IncidentType.NATURAL_DISASTER: ["Flood damage", "Weather damage", "Natural hazard impact"],
}

AFFECTS_TYPED: list[str] = [
    "{facility} has been affected by {cause} that began on {date}.",
    "On {date}, {cause} disrupted operations at {facility}.",
    "Operations at {facility} were disrupted from {date} after {cause}.",
    "{Cause} struck {facility} on {date}, interrupting production.",
    "Since {date}, {facility} has been dealing with {cause}.",
    "{facility} reported {cause} on {date}, which has hit its output.",
    "Production at {facility} has been disrupted by {cause} (reported {date}).",
    "Following {cause} on {date}, {facility} has had to scale back activity.",
]

AFFECTS_TYPED_MULTI: list[str] = [
    "{Cause} beginning {date} has disrupted operations at {facilities}.",
    "{facilities} were disrupted from {date} following {cause}.",
    "On {date}, {cause} hit {facilities}, interrupting production at each site.",
    "Operations at {facilities} have been affected by {cause} since {date}.",
]

AFFECTS_UNTYPED: list[str] = [
    "Operations at {facility} were disrupted on {date}.",
    "{facility} reported an interruption to production beginning {date}.",
    "An incident at {facility} on {date} has affected output.",
    "{facility} has been unable to run normal production since {date}.",
    "On {date}, an unspecified disruption hit {facility}.",
]

AFFECTS_UNTYPED_MULTI: list[str] = [
    "Operations at {facilities} were disrupted on {date}.",
    "An incident beginning {date} has affected output at {facilities}.",
    "{facilities} have been unable to run normal production since {date}.",
]

STATUS_SENTENCES: dict[IncidentStatus, list[str]] = {
    IncidentStatus.OPEN: [
        "The disruption is still ongoing.",
        "The incident remains open and no restart date has been set.",
        "The situation has not yet been brought under control.",
        "The disruption remains unresolved at the time of writing.",
    ],
    IncidentStatus.MITIGATED: [
        "The incident has since been mitigated and output is recovering.",
        "Mitigation measures are in place and operations are returning to normal.",
        "The disruption has been contained, although recovery is not yet complete.",
        "Containment measures have taken effect and the incident is considered mitigated.",
    ],
    IncidentStatus.RESOLVED: [
        "The incident has been fully resolved.",
        "Normal operations have resumed and the case is closed.",
    ],
}

#: Phrases embedded in STATUS_SENTENCES that carry the status information.
STATUS_CUES: dict[IncidentStatus, list[str]] = {
    IncidentStatus.OPEN: ["ongoing", "remains open", "not yet been brought under control", "unresolved"],
    IncidentStatus.MITIGATED: ["mitigated", "Mitigation measures", "contained", "Containment measures"],
    IncidentStatus.RESOLVED: ["resolved", "case is closed"],
}

DETAIL_SENTENCES: dict[IncidentType, list[str]] = {
    IncidentType.OUTAGE: [
        "Technicians are working with the regional utility to restore a stable supply.",
        "Backup generators are covering only essential systems.",
        "Production lines were shut down in a controlled sequence to protect equipment.",
        "A full restart is expected to take several shifts once power is stable again.",
    ],
    IncidentType.QUALITY_ISSUE: [
        "Shipments from the affected lots have been placed on hold pending inspection.",
        "A containment team has been formed to trace the root cause.",
        "Customers holding parts from the suspect batches have been advised to quarantine them.",
        "Additional inspection steps have been added before any release to shipping.",
    ],
    IncidentType.LABOR_STRIKE: [
        "Negotiations between site management and worker representatives are continuing.",
        "Only a skeleton crew is on site, handling safety-critical tasks.",
        "Outbound shipments have been limited to stock already packed.",
        "Mediators have been invited to the next round of talks.",
    ],
    IncidentType.NATURAL_DISASTER: [
        "Access roads to the site have been closed while crews assess the damage.",
        "Pumping and drying work is under way across the production halls.",
        "Inbound and outbound freight has been rerouted through neighboring depots.",
        "Structural engineers are inspecting the buildings before staff return.",
    ],
}

NEUTRAL_DETAIL_SENTENCES: list[str] = [
    "Production planning teams are reviewing the schedule.",
    "Customers with open orders are being contacted directly.",
    "Output has been reduced while the cause is assessed.",
]

AFFECTS_NEGATIVE: list[str] = [
    "{facility} was not affected.",
    "Output at {facility} is unaffected and continues as planned.",
    "{facility} reported no disruption and is running normally.",
    "The sister site, {facility}, was not impacted.",
    "There has been no impact on {facility}, which continues to operate as usual.",
]

AFFECTS_POSSIBLE: list[str] = [
    "{facility} may be affected by {cause} over the coming weeks.",
    "There is a risk that {facility} will experience {cause} in the near term.",
    "{facility} could face {cause} before the end of the month.",
    "Early warnings suggest {facility} might be hit by {cause} in the weeks ahead.",
]

AFFECTS_REJECTED_CLAIM: list[str] = [
    "Earlier reports claimed that {facility} had been affected by {cause}.",
    "Rumors circulated that {facility} was hit by {cause}.",
    "Some posts alleged {cause} at {facility}.",
]

REJECTION_SENTENCES: list[str] = [
    "The operator has rejected these claims as inaccurate.",
    "The company dismissed the reports as unfounded.",
    "Plant management said the account is incorrect.",
]

# ---------------------------------------------------------------------------
# Production (PRODUCES) families
# ---------------------------------------------------------------------------

PRODUCES_NEW: list[str] = [
    "{facility} now manufactures {item}.",
    "Production of {item} is carried out at {facility}.",
    "{facility} has added {item} to the products it manufactures.",
    "{facility} has begun manufacturing {item}.",
    "Starting this quarter, {facility} supplies {item} from its own production lines.",
    "Newly added to the range at {facility}: {item}.",
    "Customers can now source {item} from {facility}, where it is produced in-house.",
    "{facility} has confirmed that it produces {item}.",
]

PRODUCES_EXISTING: list[str] = [
    "{facility} continues to produce {item}.",
    "The output at {facility} continues to include {item}.",
    "As before, {facility} manufactures {item}.",
    "{facility} remains an established producer of {item}.",
    "Supply of {item} continues to come from {facility}.",
    "{facility} keeps {item} in regular production.",
]

PRODUCES_NEGATIVE: list[str] = [
    "{facility} does not manufacture {item}.",
    "Contrary to some assumptions, {facility} does not produce {item}.",
    "{item} is not produced at {facility}.",
    "There is no production of {item} at {facility}.",
    "{facility} has never manufactured {item}.",
]

PRODUCES_PLANNED: list[str] = [
    "{facility} plans to start producing {item} {horizon}.",
    "{facility} is scheduled to begin manufacturing {item} {horizon}.",
    "The operator intends to add {item} to the output of {facility} {horizon}.",
    "Production of {item} is planned at {facility} {horizon}.",
    "{facility} will start making {item} {horizon}, according to the current plan.",
]

PRODUCES_CONDITIONAL: list[str] = [
    "If the capacity expansion is approved, {facility} would begin producing {item}.",
    "Should the validation trials succeed, {facility} will start manufacturing {item}.",
    "Subject to regulatory approval, {facility} could produce {item} from next year.",
    "Provided the permit is granted, {facility} would add {item} to its output.",
    "If a launch customer commits, {facility} may take up production of {item}.",
]

PRODUCES_HISTORICAL: list[str] = [
    "{facility} manufactured {item} until {year}.",
    "Until {year}, {item} was produced at {facility}.",
    "Up to {year}, {facility} made {item} on a dedicated line.",
]

PRODUCES_NO_LONGER: list[str] = [
    "That line has since been retired and {facility} no longer produces {item}.",
    "{facility} no longer manufactures {item}.",
    "Production of {item} at {facility} has been discontinued.",
]

PLAN_HORIZONS: list[str] = [
    "in the third quarter",
    "by the end of the year",
    "early next year",
    "in the autumn",
    "within the next two quarters",
]

LEAD_TIME_STATED: list[str] = [
    "Standard lead time is {lead_time}.",
    "The quoted production lead time is {lead_time}.",
    "Orders are typically fulfilled within {lead_time}.",
    "Lead time for this item: {lead_time}.",
    "Customers can expect a lead time of {lead_time}.",
    "Production lead time stands at {lead_time}.",
]

LEAD_TIME_MISSING: list[str] = [
    "Lead times have not yet been confirmed.",
    "No lead time has been quoted so far.",
    "Details on lead times will follow.",
]

#: (sentence, cue phrase) - the cue is the vague lead-time wording.
LEAD_TIME_AMBIGUOUS: list[tuple[str, str]] = [
    ("Lead times are expected to be a few weeks.", "a few weeks"),
    ("Delivery lead times will vary by order.", "vary by order"),
    ("Lead times are expected to be in the range of several weeks.", "several weeks"),
]

# ---------------------------------------------------------------------------
# Ownership (OPERATES) families
# ---------------------------------------------------------------------------

OPERATES_SENTENCES: list[str] = [
    "{supplier} operates {facility}.",
    "{facility} is operated by {supplier}.",
    "{facility} is run by {supplier}.",
    "{supplier} runs {facility} as part of its manufacturing network.",
]

# ---------------------------------------------------------------------------
# Context and distractor material (entity-free by construction)
# ---------------------------------------------------------------------------

BULLETIN_OPENERS: list[str] = [
    "Supply risk note, {date}.",
    "Weekly supply watch, {date}.",
    "Network update for {date}.",
    "Bulletin issued {date}.",
    "",
    "",
]

ANNOUNCEMENT_INTROS: list[str] = [
    "We would like to share an update on our manufacturing network.",
    "Please find below the latest changes to our supply footprint.",
    "This notice informs customers of recent developments in our operations.",
    "A short update for purchasing and planning teams follows.",
    "",
]

ANNOUNCEMENT_OUTROS: list[str] = [
    "Please contact your account manager for further details.",
    "Questions can be directed to the customer service team.",
    "Further updates will be shared as they become available.",
    "Planning teams are encouraged to review their forecasts accordingly.",
    "",
]

ANNOUNCEMENT_CONTEXT: list[str] = [
    "Our commercial teams continue to review capacity allocation across the wider network.",
    "Customers are encouraged to share updated demand forecasts so that planning stays aligned.",
    "Quality documentation and certificates for all affected product families remain available on request.",
    "The planning team is coordinating closely with logistics partners on delivery windows.",
    "Standard commercial terms apply and no change to existing contracts is intended.",
    "We continue to work with customers to keep schedules stable through the coming quarter.",
    "Technical data sheets can be requested through the usual channels.",
    "Procurement contacts will be informed directly if delivery schedules need to be adjusted.",
    "Regular supplier performance reviews will continue as planned.",
]

REPORT_CONTEXT: list[str] = [
    "Logistics providers have been notified and are rerouting inbound shipments where possible.",
    "Customers with open orders are being contacted directly by the commercial team.",
    "Management has convened a crisis group that meets twice daily.",
    "Buffer stock held downstream is expected to cover several days of demand.",
    "The commercial team is reviewing delivery commitments for the coming weeks.",
    "Regional authorities have been informed in line with standard procedure.",
    "A detailed assessment of the effect on delivery schedules will follow.",
    "Procurement teams have started to contact alternative sources as a precaution.",
    "Safety of personnel remains the first priority throughout the response.",
    "Insurance representatives have been briefed on the situation.",
    "Internal communication to staff and contractors has been stepped up.",
    "Planners are rebalancing the production schedule across the wider network.",
    "Freight forwarders have been asked to hold non-urgent consignments.",
    "A cross-functional team is tracking the situation hour by hour.",
]

REPORT_CLOSERS: list[str] = [
    "A follow-up note will be issued when the situation changes.",
    "The next status update is expected within the week.",
    "Further information will be released once the assessment is complete.",
    "Stakeholders will be informed of any change in outlook.",
]

DISTRACTOR_FRAGMENTS: dict[str, list[str]] = {
    "investment": [
        "Separately, the operator confirmed a EUR 18 million investment in energy-efficiency upgrades, unrelated to the current events.",
        "A previously announced automation investment of EUR 25 million remains on schedule for later this year.",
        "The company reiterated its multi-year plan to invest in staff training and tooling.",
    ],
    "denial": [
        "A spokesperson dismissed speculation about a possible change of ownership as unfounded.",
        "Management denied market chatter about large-scale redundancies.",
        "The company rejected suggestions of financial difficulty as speculation.",
    ],
    "future_risk": [
        "Analysts note that the coming storm season could place further strain on regional freight capacity.",
        "Trade groups warn that wage negotiations across the sector may become more difficult next year.",
        "Forecasters expect heavy rainfall in several parts of the region later in the season.",
    ],
    "audit": [
        "A routine safety audit across the region is scheduled for later this year.",
        "An annual environmental inspection was completed last month without findings.",
        "External auditors are due to review quality systems in the autumn.",
    ],
    "historical_resolved": [
        "A comparable disruption in 2022 was resolved within three weeks and had no lasting effect on deliveries.",
        "An unrelated stoppage in 2021 ended after ten days and is considered closed.",
        "A supply interruption two years ago was fully resolved and has no bearing on the current situation.",
    ],
    "market": [
        "Industry demand for precision components remains steady, according to trade association figures.",
        "Freight rates on the main regional corridors were broadly flat over the past month.",
        "Raw material prices have moved sideways since the start of the quarter.",
    ],
}


def distractor_fragment(kind: str, rng: Random) -> str:
    return pick(rng, DISTRACTOR_FRAGMENTS[kind])


INVESTMENT_DOC_SENTENCES: list[str] = [
    "{facility} will receive a EUR {amount} million modernisation investment, the company said.",
    "The company has approved EUR {amount} million for new automation and staff training at {facility}.",
    "A EUR {amount} million upgrade programme has been announced for {facility}.",
]

INVESTMENT_DOC_FOLLOWUPS: list[str] = [
    "The programme covers new automation equipment and operator training over the next three years.",
    "No change to the current product range is planned as part of the programme.",
    "Construction work is expected to proceed in phases without interrupting daily operations.",
]

UNRELATED_DOC_SENTENCES: list[str] = [
    "{facility} passed its annual safety audit with no findings.",
    "{facility} has renewed its quality management certification following a routine review.",
    "Inspectors completed their scheduled visit to {facility} and reported no issues.",
]

UNRELATED_DOC_FOLLOWUPS: list[str] = [
    "The audit team highlighted good housekeeping and well-maintained equipment.",
    "The next review is scheduled for the same period next year.",
    "No corrective actions were requested.",
]

# ---------------------------------------------------------------------------
# Titles (kind -> templates); titles never encode scenario codes
# ---------------------------------------------------------------------------

TITLES: dict[str, list[str]] = {
    "affects_typed": ["{label} at {facility}", "{label} reported at {facility}", "{facility}: {label_lower}"],
    "affects_untyped": ["Operations disrupted at {facility}", "Production interruption at {facility}", "Incident reported at {facility}"],
    "affects_multi": ["Disruption across several sites", "Multi-site disruption reported", "Operations disrupted at {facility} and other sites"],
    "affects_possible": ["Risk watch: {facility}", "Possible disruption at {facility}", "Early warning for {facility}"],
    "affects_rejected": ["Operator disputes disruption reports for {facility}", "Reports about {facility} disputed", "Clarification on {facility}"],
    "produces_new": ["{facility} adds {item}", "New production of {item}", "Supply update: {item} from {facility}"],
    "produces_existing": ["Production update from {facility}", "Supply continuity: {item}", "{facility} product range note"],
    "produces_negative": ["Clarification on the {facility} product range", "Product range clarification", "{facility}: scope of production"],
    "produces_planned": ["{facility} outlines plans for {item}", "Planned production changes at {facility}", "Outlook: {item} at {facility}"],
    "produces_conditional": ["{facility} weighs product line extension", "Possible new line at {facility}", "Capacity decision pending at {facility}"],
    "produces_historical": ["Product line retired at {facility}", "{facility}: discontinued production", "Update on {item}"],
    "investment": ["Investment programme for {facility}", "{facility} modernisation plan"],
    "unrelated": ["Audit outcome at {facility}", "{facility} completes routine review"],
    "multi": ["Operations and sourcing update", "Network update", "Combined site update"],
}

SOURCE_NAMES: dict[DocumentType, list[str]] = {
    DocumentType.INCIDENT_REPORT: ["Industrial Risk Wire", "Plant Operations Digest", "Supply Network Incident Desk"],
    DocumentType.RISK_BULLETIN: ["Supply Risk Bulletin", "Regional Disruption Watch", "Sourcing Risk Monitor"],
    DocumentType.SUPPLIER_ANNOUNCEMENT: ["Supplier Notice Board", "Manufacturing Partner Updates", "Supplier Communications Desk"],
}

# ---------------------------------------------------------------------------
# Invented (unresolvable) entities
# ---------------------------------------------------------------------------

UNKNOWN_FACILITY_ROOTS: list[str] = ["Marlowe", "Quillon", "Tarnby", "Vesper", "Halbrook", "Ostrava-Nord", "Kellmoor", "Draymont"]
UNKNOWN_FACILITY_PLACES: list[str] = ["Eskerfield", "Harrowgate", "Pellworth", "Dunmere", "Sallowby", "Wexcombe", "Tolliver"]
UNKNOWN_FACILITY_KINDS: list[str] = ["Works", "Plant", "Factory", "Foundry"]
UNKNOWN_ITEMS: list[str] = [
    "ceramic vortex dampener",
    "graphene-coated spindle",
    "bespoke thermal baffle",
    "quartz resonator housing",
    "custom ferrite choke",
]
