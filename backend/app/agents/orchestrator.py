"""Main orchestrator combining RBAC, safety guardrails, FinOps routing, MCP connectors, and ADK."""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any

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


@dataclass
class LlmUsage:
    """Tokens billed across every Gemini call of one triage request."""

    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, metadata: Any | None) -> None:
        if metadata is None:
            return
        self.input_tokens += (metadata.prompt_token_count or 0) + (metadata.tool_use_prompt_token_count or 0)
        self.output_tokens += (metadata.candidates_token_count or 0) + (metadata.thoughts_token_count or 0)


class UngroundedCitationError(RuntimeError):
    """Raised when the model cites an NCT or PMID identifier that was not retrieved."""


def find_unknown_ids(text: str, matches: list[TrialMatch], citations: list[PubMedCitation]) -> set[str]:
    """Return NCT and PMID identifiers in the text that are not in the retrieved results."""
    known = {m.nct_id for m in matches} | {c.pmid for c in citations}
    cited = {f"NCT{digits}" for digits in re.findall(r"NCT\s?(\d+)", text, re.IGNORECASE)}
    cited |= set(re.findall(r"PMIDs?[:\s#]*(\d+)", text, re.IGNORECASE))
    cited |= set(re.findall(r"(?<![\w.])\d{8}(?!\w)", text))
    return cited - known


_TRIAL_ORIGIN = {"live_api": "real ClinicalTrials.gov study", "synthetic_fixture": "SYNTHETIC DEMO trial"}


def _build_grounding_prompt(
    patient: SyntheaPatient,
    matches: list[TrialMatch],
    citations: list[PubMedCitation],
    clinical_query: str,
) -> str:
    trials = "\n".join(
        f"- {m.nct_id} | {_TRIAL_ORIGIN[m.source]} | verdict={m.eligibility_verdict} | {m.title}\n"
        + "\n".join(f"  - [{c.status}] {c.criterion[:180]}: {c.rationale[:180]}" for c in m.criteria_checks[:6])
        for m in matches
    )
    evidence = "\n".join(
        f"- PMID:{c.pmid} | {c.title} ({c.journal}, {c.pub_date})\n"
        f"  Abstract: {c.abstract[:3000] or 'unavailable'}"
        for c in citations
    )
    return (
        f"Query: {clinical_query}\n\n"
        f"Synthetic patient {patient.patient_id}: {patient.age}{patient.sex}, "
        f"conditions={patient.conditions}, biomarkers={patient.biomarkers}, labs={patient.labs}\n\n"
        f"Trials (verdicts come from a rule engine):\n{trials}\n\n"
        f"PubMed articles:\n{evidence}"
    )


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
        started_at = time.perf_counter()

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
                tool="connector:load_synthetic_patient",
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

        use_live = request.use_live_apis or self.settings.use_live_apis

        # 4. Trial Discovery via ClinicalTrials.gov v2 (or synthetic fixtures)
        t3 = time.perf_counter()
        primary_condition = patient.conditions[0]
        raw_trials = await self.trials_client.search_studies(
            condition=primary_condition,
            status="RECRUITING",
            max_results=request.max_trials,
            use_live_api=use_live,
        )
        trial_source_status = (
            "ok" if all(t.source == "live_api" for t in raw_trials) or not use_live else "fallback"
        )
        trace.append(
            TraceStep(
                agent="trial_discovery_agent",
                tool="connector:search_clinical_trials",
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
            broader_query=primary_condition,
            max_results=3,
            use_live_api=use_live,
        )
        pubmed_status = (
            "ok" if all(c.source == "live_api" for c in citations) or not use_live else "fallback"
        )
        trace.append(
            TraceStep(
                agent="evidence_synthesizer_agent",
                tool="connector:search_pubmed_evidence",
                status=pubmed_status,
                latency_ms=round((time.perf_counter() - t5) * 1000, 2),
                summary=f"Grounded summary with {len(citations)} PubMed citation(s).",
            )
        )

        # 7. Synthesis (Google ADK Runner when GEMINI_API_KEY is set; deterministic fallback otherwise)
        execution_mode = "deterministic"
        summary = self._synthesize_summary(patient, matches, citations, request.clinical_query)
        if self.settings.can_run_live_adk:
            t6 = time.perf_counter()
            usage = LlmUsage()
            completed = False
            remaining = max(1.0, self.settings.triage_deadline_seconds - (t6 - started_at))
            try:
                async with asyncio.timeout(remaining):
                    adk_text = await self._run_adk_live_synthesis(
                        model_name=receipt.selected_model,
                        patient=patient,
                        matches=matches,
                        citations=citations,
                        clinical_query=request.clinical_query,
                        usage=usage,
                    )
                completed = True
                if adk_text:
                    summary = adk_text
                    execution_mode = "adk_live"
                    trace.append(
                        TraceStep(
                            agent="adk_runner",
                            tool=f"google-adk:{receipt.selected_model}",
                            status="ok",
                            latency_ms=round((time.perf_counter() - t6) * 1000, 2),
                            summary=f"Synthesized grounded response via Google ADK Runner ({receipt.selected_model}).",
                        )
                    )
                else:
                    trace.append(
                        TraceStep(
                            agent="adk_runner",
                            tool=f"google-adk:{receipt.selected_model}",
                            status="fallback",
                            latency_ms=round((time.perf_counter() - t6) * 1000, 2),
                            summary="ADK Runner returned empty output; used deterministic grounded summary.",
                        )
                    )
            except Exception as exc:
                trace.append(
                    TraceStep(
                        agent="adk_runner",
                        tool=f"google-adk:{receipt.selected_model}",
                        status="fallback",
                        latency_ms=round((time.perf_counter() - t6) * 1000, 2),
                        summary=f"ADK Runner fallback ({type(exc).__name__}); used deterministic summary.",
                    )
                )
            if usage.input_tokens or usage.output_tokens:
                receipt = self.finops.settle(
                    receipt,
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    completed=completed,
                )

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

    async def _run_adk_live_synthesis(
        self,
        *,
        model_name: str,
        patient: SyntheaPatient,
        matches: list[TrialMatch],
        citations: list[PubMedCitation],
        clinical_query: str,
        usage: LlmUsage,
    ) -> str:
        """Run the ADK pipeline and return only the synthesizer agent's final answer."""
        from google.adk.agents.run_config import RunConfig
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService
        from google.genai import types

        from app.agents.adk_agents import SUMMARY_AGENT_NAME, build_clinical_triage_pipeline

        app_name = "clinical-trial-evidence-agent"
        session_id = f"sess-{uuid.uuid4().hex[:8]}"
        session_service = InMemorySessionService()
        await session_service.create_session(
            app_name=app_name,
            user_id=patient.patient_id,
            session_id=session_id,
        )

        pipeline = build_clinical_triage_pipeline(model_name=model_name)
        runner = Runner(
            app_name=app_name,
            agent=pipeline,
            session_service=session_service,
            auto_create_session=True,
        )

        prompt = _build_grounding_prompt(patient, matches, citations, clinical_query)

        summary = ""
        try:
            async for event in runner.run_async(
                user_id=patient.patient_id,
                session_id=session_id,
                new_message=types.Content(role="user", parts=[types.Part(text=prompt)]),
                run_config=RunConfig(max_llm_calls=self.settings.adk_max_llm_calls),
            ):
                usage.add(event.usage_metadata)
                if event.error_code:
                    raise RuntimeError(f"Gemini returned {event.error_code}")
                if event.author != SUMMARY_AGENT_NAME or not event.is_final_response():
                    continue
                parts = (event.content.parts if event.content else None) or []
                summary = "".join(p.text for p in parts if p.text and not p.thought).strip()
        finally:
            await runner.close()
        unknown_ids = find_unknown_ids(summary, matches, citations)
        if unknown_ids:
            raise UngroundedCitationError(", ".join(sorted(unknown_ids)))
        return summary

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
