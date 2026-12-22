"""Tests verifying MCP SDK 2.x stdio protocol E2E and Google ADK 2.x Runner orchestration."""

import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.agents.adk_agents import build_clinical_triage_pipeline
from app.agents.orchestrator import ClinicalTriageOrchestrator
from app.config import Settings
from app.mcp_server.server import (
    get_trial_details,
    load_synthetic_patient,
    mcp,
    search_clinical_trials,
    search_pubmed_evidence,
)
from app.schemas import TriageRequest

BACKEND_ROOT = Path(__file__).resolve().parents[1]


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


@pytest.mark.asyncio
async def test_mcp_server_stdio_protocol_e2e() -> None:
    """Spawn the real MCP server over stdio and verify tools/list + tools/call JSON-RPC."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server.server"],
        cwd=str(BACKEND_ROOT),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools_result = await session.list_tools()
            tool_names = {tool.name for tool in tools_result.tools}
            assert {
                "search_clinical_trials",
                "get_trial_details",
                "search_pubmed_evidence",
                "load_synthetic_patient",
            }.issubset(tool_names)

            call_result = await session.call_tool("load_synthetic_patient", {"patient_id": "SYN-001"})
            payload_text = " ".join(
                getattr(item, "text", "") for item in (call_result.content or [])
            )
            assert "SYN-001" in payload_text
            assert "COPD" in payload_text


def test_adk_sequential_pipeline_builds_cleanly() -> None:
    pipeline = build_clinical_triage_pipeline(model_name="gemini-3.5-flash-lite")
    assert pipeline.name == "clinical_trial_evidence_pipeline"
    sub_names = [agent.name for agent in pipeline.sub_agents]
    assert sub_names == [
        "trial_discovery_agent",
        "eligibility_verifier_agent",
        "evidence_synthesizer_agent",
    ]


@pytest.mark.asyncio
async def test_orchestrator_invokes_adk_live_runner_when_key_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    orchestrator = ClinicalTriageOrchestrator(
        settings=Settings(agent_mode="auto", gemini_api_key="test-key-mock")
    )

    async def fake_adk_synthesis(**kwargs: object) -> str:
        return "ADK synthesized triage citing NCT05841218 and PMID:37204114."

    monkeypatch.setattr(orchestrator, "_run_adk_live_synthesis", fake_adk_synthesis)
    report = await orchestrator.run_triage(
        TriageRequest(
            patient_id="SYN-001",
            clinical_query="Find COPD trials",
            role="clinician",
            use_live_apis=False,
        )
    )
    assert report.execution_mode == "adk_live"
    assert "NCT05841218" in report.clinical_summary
    assert any(step.agent == "adk_runner" and step.status == "ok" for step in report.trace)
