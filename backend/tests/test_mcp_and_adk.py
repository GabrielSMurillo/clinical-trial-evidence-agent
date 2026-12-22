"""Smoke tests verifying MCP SDK 2.x tool registration and Google ADK 2.x pipeline assembly."""

from app.agents.adk_agents import build_clinical_triage_pipeline
from app.mcp_server.server import (
    get_trial_details,
    load_synthetic_patient,
    mcp,
    search_clinical_trials,
    search_pubmed_evidence,
)


def test_mcp_server_tools_execute() -> None:
    assert mcp.name == "clinical-trial-evidence-tools"
    patient = load_synthetic_patient("SYN-001")
    assert patient is not None and patient["synthetic"] is True

    trials = search_clinical_trials("COPD", max_results=2, use_live_api=False)
    assert len(trials) == 2
    assert trials[0]["nct_id"].startswith("NCT")

    details = get_trial_details(trials[0]["nct_id"], use_live_api=False)
    assert details is not None and details["nct_id"] == trials[0]["nct_id"]

    citations = search_pubmed_evidence("COPD", max_results=2, use_live_api=False)
    assert len(citations) >= 1
    assert citations[0]["pmid"].isdigit()


def test_adk_sequential_pipeline_builds_cleanly() -> None:
    pipeline = build_clinical_triage_pipeline(model_name="gemini-2.5-flash")
    assert pipeline.name == "clinical_trial_evidence_pipeline"
    sub_names = [agent.name for agent in pipeline.sub_agents]
    assert sub_names == [
        "trial_discovery_agent",
        "eligibility_verifier_agent",
        "evidence_synthesizer_agent",
    ]
