"""Strict Pydantic v2 schemas for patients, trials, guardrails, FinOps, and triage reports."""

from typing import Literal

from pydantic import BaseModel, Field

UserRole = Literal["clinician", "research_coordinator", "auditor", "guest"]
EligibilityVerdict = Literal["eligible", "potential_match", "ineligible"]
CriterionStatus = Literal["met", "not_met", "unknown"]
ModelTier = Literal["flash-lite", "flash"]

CLINICAL_DISCLAIMER = (
    "Research and triage decision-support only. Built exclusively on public/synthetic data "
    "(ClinicalTrials.gov, PubMed, Synthea schema). Not medical advice or a clinical diagnosis."
)


class SyntheaPatient(BaseModel):
    """100% synthetic patient profile modeled after Synthea clinical summaries."""

    patient_id: str
    display_name: str
    synthetic: Literal[True] = True
    source: str = "Synthea-compatible synthetic cohort"
    age: int = Field(ge=0, le=120)
    sex: Literal["M", "F", "X"]
    conditions: list[str]
    medications: list[str] = Field(default_factory=list)
    biomarkers: list[str] = Field(default_factory=list)
    labs: dict[str, float | str] = Field(default_factory=dict)
    ecog_status: int | None = Field(default=None, ge=0, le=5)
    exclusions_notes: list[str] = Field(default_factory=list)


class TrialRecord(BaseModel):
    """Normalized clinical trial record from ClinicalTrials.gov v2 or a synthetic fixture."""

    nct_id: str = Field(pattern=r"^NCT\d{8}$")
    title: str
    phase: str
    status: str
    conditions: list[str]
    locations: list[str] = Field(default_factory=list)
    min_age: int = 0
    max_age: int = 120
    required_biomarkers: list[str] = Field(default_factory=list)
    min_egfr: float | None = None
    max_ecog: int | None = None
    # Live trials only: protocol line that mentions each marker. A mention may require or exclude it.
    biomarker_mentions: dict[str, str] = Field(default_factory=dict)
    # Live trials only: protocol criteria listed in the registry as free text.
    free_text_criteria_count: int = 0
    inclusion_criteria: list[str] = Field(default_factory=list)
    exclusion_criteria: list[str] = Field(default_factory=list)
    url: str
    source: Literal["live_api", "synthetic_fixture"] = "synthetic_fixture"


class CriterionAssessment(BaseModel):
    criterion: str
    type: Literal["inclusion", "exclusion"]
    status: CriterionStatus
    rationale: str


class TrialMatch(BaseModel):
    nct_id: str = Field(pattern=r"^NCT\d{8}$")
    title: str
    phase: str
    status: str
    conditions: list[str]
    locations: list[str]
    eligibility_score: float = Field(ge=0.0, le=1.0)
    eligibility_verdict: EligibilityVerdict
    criteria_checks: list[CriterionAssessment]
    url: str
    source: Literal["live_api", "synthetic_fixture"]


class PubMedCitation(BaseModel):
    pmid: str = Field(pattern=r"^\d+$")
    title: str
    journal: str
    pub_date: str
    authors: list[str]
    url: str
    relevance_note: str
    source: Literal["live_api", "curated_public_snapshot"] = "curated_public_snapshot"
    # Used only to ground the model; not returned by the API.
    abstract: str = Field(default="", exclude=True, repr=False)


class GuardrailDecision(BaseModel):
    allowed: bool
    role: UserRole
    checked_permissions: list[str]
    phi_detected: list[str] = Field(default_factory=list)
    injection_detected: list[str] = Field(default_factory=list)
    blocked_reason: str | None = None
    disclaimer: str = CLINICAL_DISCLAIMER


class FinOpsReceipt(BaseModel):
    selected_model: str
    tier: ModelTier
    routing_reason: str
    estimated_input_tokens: int = Field(ge=0)
    estimated_output_tokens: int = Field(ge=0)
    estimated_cost_usd: float = Field(ge=0.0)
    max_cost_usd: float = Field(gt=0.0)
    downgraded_for_budget: bool = False
    actual_input_tokens: int | None = Field(default=None, ge=0)
    actual_output_tokens: int | None = Field(default=None, ge=0)
    actual_cost_usd: float | None = Field(default=None, ge=0.0)
    # Cost on the most expensive tier. The name is kept so deployed clients keep working.
    baseline_pro_cost_usd: float = Field(ge=0.0)
    savings_pct: float = Field(ge=0.0, le=100.0)
    cumulative_spend_usd: float = Field(ge=0.0)


class TraceStep(BaseModel):
    agent: str
    tool: str
    status: Literal["ok", "fallback", "blocked", "skipped"]
    latency_ms: float = Field(ge=0.0)
    summary: str


class TriageRequest(BaseModel):
    patient_id: str | None = None
    patient_override: SyntheaPatient | None = None
    clinical_query: str = Field(min_length=3, max_length=2000)
    role: UserRole = "clinician"
    max_cost_usd: float = Field(default=0.05, gt=0.0, le=1.0)
    use_live_apis: bool = False
    max_trials: int = Field(default=4, ge=1, le=10)


class TriageReport(BaseModel):
    request_id: str
    execution_mode: Literal["adk_live", "deterministic"]
    patient: SyntheaPatient
    trial_matches: list[TrialMatch]
    pubmed_evidence: list[PubMedCitation]
    clinical_summary: str
    guardrail: GuardrailDecision
    finops: FinOpsReceipt
    trace: list[TraceStep]
    disclaimer: str = CLINICAL_DISCLAIMER


class FinOpsSummary(BaseModel):
    total_requests: int
    total_cost_usd: float
    baseline_pro_cost_usd: float
    total_savings_usd: float
    overall_savings_pct: float
    daily_budget_usd: float
    remaining_budget_usd: float
    by_tier: dict[str, int]
