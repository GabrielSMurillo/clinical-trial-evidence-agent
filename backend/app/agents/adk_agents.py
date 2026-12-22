"""Google ADK 2.x agents that explain the triage result computed by the orchestrator."""

from __future__ import annotations

from google.adk.agents import LlmAgent, SequentialAgent
from google.adk.models import BaseLlm, Gemini
from google.genai import types

# Only this agent's final answer is shown to the user.
SUMMARY_AGENT_NAME = "evidence_synthesizer_agent"


# Gemini sometimes answers 503 for a moment under load. 429 is left out: retrying it only burns quota.
_RETRY_OPTIONS = types.HttpRetryOptions(
    attempts=3,
    initial_delay=0.5,
    max_delay=2.0,
    jitter=0.5,
    http_status_codes=[500, 502, 503, 504],
)


def _generation_config() -> types.GenerateContentConfig:
    """Bound output (including thinking) so one call cannot consume the request budget."""
    return types.GenerateContentConfig(
        max_output_tokens=2048,
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL),
    )


def build_clinical_triage_pipeline(
    model_name: str | BaseLlm = "gemini-3.5-flash-lite",
) -> SequentialAgent:
    """Build the two-agent workflow. Patient, trials and evidence arrive in the prompt."""
    model = (
        Gemini(model=model_name, retry_options=_RETRY_OPTIONS) if isinstance(model_name, str) else model_name
    )

    eligibility_verifier_agent = LlmAgent(
        name="eligibility_verifier_agent",
        model=model,
        generate_content_config=_generation_config(),
        description="Explains the rule-based eligibility verdict of each trial.",
        instruction=(
            "Explain each trial's verdict in one line, using only the criteria checks provided. "
            "Never change a verdict. Say what needs review when a check is unknown, and point out when "
            "the protocol line appears to conflict with the patient."
        ),
        output_key="eligibility_assessment",
    )

    evidence_synthesizer_agent = LlmAgent(
        name=SUMMARY_AGENT_NAME,
        model=model,
        generate_content_config=_generation_config(),
        description="Writes the final triage summary from the assessment and the PubMed abstracts.",
        instruction=(
            "Write a triage summary under 200 words that answers the query. Rules:\n"
            "1. Use only facts in the provided patient, trials and abstracts. Add no outside knowledge.\n"
            "2. Cite a PMID only next to a statement its abstract directly supports. If no abstract "
            "supports the answer, say that the retrieved literature does not address it.\n"
            "3. If an abstract is marked unavailable, list the article only as further reading.\n"
            "4. Write identifiers in full, as NCT01234567 or PMID:12345678, and never invent one.\n"
            "5. Only the patient is synthetic by default. Call a trial synthetic only if its line says "
            "SYNTHETIC DEMO; the others are real registered studies.\n"
            "6. End with: Decision support on synthetic patient data, not medical advice."
        ),
        output_key="clinical_summary",
    )

    return SequentialAgent(
        name="clinical_trial_evidence_pipeline",
        description="Explains clinical trial eligibility and evidence for a synthetic patient.",
        sub_agents=[eligibility_verifier_agent, evidence_synthesizer_agent],
    )
