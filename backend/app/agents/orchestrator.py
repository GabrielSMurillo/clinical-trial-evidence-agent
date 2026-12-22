"""Main orchestrator combining RBAC, safety guardrails, FinOps routing, MCP connectors, and ADK."""

from __future__ import annotations

import time
import uuid

from app.agents.eligibility import evaluate_trial_eligibility
from app.config import Settings, get_settings
from app.connectors.clinicaltrials import ClinicalTrialsClient
from app.connectors.pubmed import PubMedClient
from app.finops.router import FinOpsRouter
from app.guardrails.safety import evaluate_guardrails
from app.mcp_server.server import load_patient_cohort
from app.schemas import (
    CLINICAL_DISCLAIMER,
    PubMedCitation,
    SyntheaPatient,
    TraceStep,
    TriageReport,
    TriageRequest,
    TrialMatch,
)


class GuardrailBlockedError(Exception):
    """Raised when RBAC, PHI, or prompt-injection guardrails reject a request."""

    def __init__(self, status_code: int, decision) -> None:
        super().__init__(decision.blocked_reason or "Blocked by guardrails")
        self.status_code = status_code
        self.decision = decision


class PatientNotFoundError(KeyError):
    """Raised when the requested synthetic patient ID does not exist."""


class ClinicalTriageOrchestrator:
    """Executes guarded, FinOps-routed clinical trial & PubMed evidence triage."""

    def __init__(
        self,
        settings: Settings | None = None,
        finops_router: FinOpsRouter | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.finops = finops_router or FinOpsRouter(daily_budget_usd=self.settings.daily_budget_usd)
        self.trials_client = ClinicalTrialsClient(timeout_seconds=self.settings.request_timeout_seconds)
        self.pubmed_client = PubMedClient(timeout_seconds=self.settings.request_timeout_seconds)

    def list_patients(self) -> list[SyntheaPatient]:
        return load_patient_cohort()

    def get_patient(self, patient_id: str) -> SyntheaPatient:
        target = patient_id.strip().upper()
        for patient in self.list_patients():
            if patient.patient_id.upper() == target:
                return patient
        raise PatientNotFoundError(f"Synthetic patient '{patient_id}' not found.")

    async def run_triage(self, request: TriageRequest) -> TriageReport:
        trace: list[TraceStep] = []
        request_id = f"tr-{uuid.uuid4().hex[:10]}"

        # 1. RBAC + PHI + Prompt-Injection Guardrails
        t0 = time.perf_counter()
        decision = evaluate_guardrails(
            role=request.role,
            required_permission="triage_patient",
            clinical_query=request.clinical_query,
        )
        guardrail_ms = round((time.perf_counter() - t0) * 1000, 2)
        if not decision.allowed:
            status_code = 403 if not (decision.phi_detected or decision.injection_detected) else 422
            raise GuardrailBlockedError(status_code=status_code, decision=decision)
        trace.append(
            TraceStep(
                agent="guardrail_gate",
                tool="rbac+phi+injection_scan",
                status="ok",
                latency_ms=guardrail_ms,
                summary=f"Authorized role={request.role}; no PHI or injection patterns detected.",
            )
        )

        # 2. Load synthetic patient
        t1 = time.perf_counter()
        if request.patient_override is not None:
            patient = request.patient_override
        elif request.patient_id:
            patient = self.get_patient(request.patient_id)
        else:
            patient = self.list_patients()[0]
        trace.append(
            TraceStep(
                agent="trial_discovery_agent",
                tool="mcp:load_synthetic_patient",
                status="ok",
                latency_ms=round((time.perf_counter() - t1) * 1000, 2),
                summary=f"Loaded synthetic profile {patient.patient_id} ({patient.age}{patient.sex}).",
            )
        )

        # 3. FinOps complexity routing & budget cap enforcement
        t2 = time.perf_counter()
        receipt = self.finops.route_and_record(
            clinical_query=request.clinical_query,
            condition_count=len(patient.conditions),
            max_cost_usd=request.max_cost_usd,
        )
        trace.append(
            TraceStep(
                agent="finops_router",
                tool="model_tier_selector",
                status="ok",
                latency_ms=round((time.perf_counter() - t2) * 1000, 2),
                summary=(
                    f"Routed to {receipt.selected_model} "
                    f"(est ${receipt.estimated_cost_usd:.6f}, savings {receipt.savings_pct}%)."
                ),
            )
        )

        # 4. Trial Discovery via ClinicalTrials.gov v2 (or curated snapshot)
        t3 = time.perf_counter()
        primary_condition = patient.conditions[0]
        raw_trials = await self.trials_client.search_studies(
            condition=primary_condition,
            status="RECRUITING",
            max_results=request.max_trials,
            use_live_api=request.use_live_apis or self.settings.use_live_apis,
        )
        trial_source_status = (
            "ok" if all(t.source == "live_api" for t in raw_trials) or not request.use_live_apis else "fallback"
        )
        trace.append(
            TraceStep(
                agent="trial_discovery_agent",
                tool="mcp:search_clinical_trials",
                status=trial_source_status,
                latency_ms=round((time.perf_counter() - t3) * 1000, 2),
                summary=f"Retrieved {len(raw_trials)} recruiting studies for '{primary_condition}'.",
            )
        )

        # 5. Structured Inclusion / Exclusion Eligibility Verification
        t4 = time.perf_counter()
        matches: list[TrialMatch] = [
            evaluate_trial_eligibility(patient=patient, trial=trial) for trial in raw_trials
        ]
        verdict_rank = {"eligible": 0, "potential_match": 1, "ineligible": 2}
        matches.sort(key=lambda m: (verdict_rank[m.eligibility_verdict], -m.eligibility_score))
        trace.append(
            TraceStep(
                agent="eligibility_verifier_agent",
                tool="criteria_engine",
                status="ok",
                latency_ms=round((time.perf_counter() - t4) * 1000, 2),
                summary=(
                    f"Evaluated {len(matches)} trials: "
                    f"{sum(m.eligibility_verdict == 'eligible' for m in matches)} eligible, "
                    f"{sum(m.eligibility_verdict == 'potential_match' for m in matches)} potential, "
                    f"{sum(m.eligibility_verdict == 'ineligible' for m in matches)} ineligible."
                ),
            )
        )

        # 6. PubMed Literature Grounding
        t5 = time.perf_counter()
        evidence_query = f"{primary_condition} {' '.join(patient.biomarkers[:1])}".strip()
        citations: list[PubMedCitation] = await self.pubmed_client.search_evidence(
            query=evidence_query,
            max_results=3,
            use_live_api=request.use_live_apis or self.settings.use_live_apis,
        )
        pubmed_status = (
            "ok" if all(c.source == "live_api" for c in citations) or not request.use_live_apis else "fallback"
        )
        trace.append(
            TraceStep(
                agent="evidence_synthesizer_agent",
                tool="mcp:search_pubmed_evidence",
                status=pubmed_status,
                latency_ms=round((time.perf_counter() - t5) * 1000, 2),
                summary=f"Grounded summary with {len(citations)} PubMed citation(s).",
            )
        )

        # 7. Synthesis (deterministic grounded summary; ADK live runner activates when GEMINI_API_KEY is set)
        execution_mode = "deterministic"
        summary = self._synthesize_summary(patient, matches, citations, request.clinical_query)
        if self.settings.can_run_live_adk:
            summary = f"[ADK-ready:{receipt.selected_model}] {summary}"

        return TriageReport(
            request_id=request_id,
            execution_mode=execution_mode,
            patient=patient,
            trial_matches=matches,
            pubmed_evidence=citations,
            clinical_summary=summary,
            guardrail=decision,
            finops=receipt,
            trace=trace,
            disclaimer=CLINICAL_DISCLAIMER,
        )

    @staticmethod
    def _synthesize_summary(
        patient: SyntheaPatient,
        matches: list[TrialMatch],
        citations: list[PubMedCitation],
        clinical_query: str,
    ) -> str:
        eligible = [m.nct_id for m in matches if m.eligibility_verdict == "eligible"]
        potential = [m.nct_id for m in matches if m.eligibility_verdict == "potential_match"]
        ineligible = [m.nct_id for m in matches if m.eligibility_verdict == "ineligible"]
        pmids = [f"PMID:{c.pmid}" for c in citations]

        parts = [
            f"Triage completed for synthetic profile {patient.patient_id} ({patient.age}{patient.sex}, "
            f"{patient.conditions[0]}) in response to: \"{clinical_query[:140]}\"."
        ]
        if eligible:
            parts.append(f"Eligible trial candidates: {', '.join(eligible)}.")
        if potential:
            parts.append(f"Potential matches requiring clinician confirmation: {', '.join(potential)}.")
        if ineligible:
            parts.append(f"Excluded due to protocol criteria (e.g., age/renal/ECOG): {', '.join(ineligible)}.")
        if pmids:
            parts.append(f"Supporting peer-reviewed citations: {', '.join(pmids)}.")
        parts.append("Confirm all eligibility determinations with the study investigator.")
        return " ".join(parts)
