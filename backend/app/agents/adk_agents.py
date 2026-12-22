"""Google ADK 2.x multi-agent pipeline wired to the local MCP server via McpToolset."""

from __future__ import annotations

import sys
from pathlib import Path

from google.adk.agents import LlmAgent, SequentialAgent
from google.adk.models import BaseLlm
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from google.genai import types
from mcp import StdioServerParameters

BACKEND_ROOT = Path(__file__).resolve().parents[2]

# Only this agent's final answer is shown to the user.
SUMMARY_AGENT_NAME = "evidence_synthesizer_agent"


def _generation_config() -> types.GenerateContentConfig:
    """Bound output (including thinking) so one call cannot consume the request budget."""
    return types.GenerateContentConfig(
        max_output_tokens=4096,
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
    )


def build_mcp_toolset() -> McpToolset:
    """Create a Google ADK McpToolset connected to the clinical-trial MCP server via stdio."""
    return McpToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(
                command=sys.executable,
                args=["-m", "app.mcp_server.server"],
                cwd=str(BACKEND_ROOT),
            ),
            # The default 5 s is too short for a Python subprocess on a cold 1 vCPU container.
            timeout=15.0,
        )
    )


def build_clinical_triage_pipeline(
    model_name: str | BaseLlm = "gemini-3.5-flash-lite",
) -> SequentialAgent:
    """Construct the 3-agent ADK SequentialAgent triage workflow for a FinOps-selected model."""
    mcp_tools = build_mcp_toolset()

    trial_discovery_agent = LlmAgent(
        name="trial_discovery_agent",
        model=model_name,
        generate_content_config=_generation_config(),
        description="Discovers recruiting clinical trials and loads synthetic patient data via MCP tools.",
        instruction=(
            "Use MCP tools `load_synthetic_patient` and `search_clinical_trials` to retrieve the "
            "synthetic patient profile and matching recruiting trials from ClinicalTrials.gov. "
            "Never fabricate NCT identifiers."
        ),
        tools=[mcp_tools],
        output_key="discovered_trials",
    )

    eligibility_verifier_agent = LlmAgent(
        name="eligibility_verifier_agent",
        model=model_name,
        generate_content_config=_generation_config(),
        description="Audits trial inclusion/exclusion criteria against patient labs, age, and biomarkers.",
        instruction=(
            "Compare the synthetic patient profile against every trial's inclusion and exclusion "
            "criteria (age window, biomarkers, eGFR renal safety floor, ECOG status). "
            "Label each study strictly as eligible, potential_match, or ineligible with citations."
        ),
        output_key="eligibility_assessment",
    )

    evidence_synthesizer_agent = LlmAgent(
        name=SUMMARY_AGENT_NAME,
        model=model_name,
        generate_content_config=_generation_config(),
        description="Grounds triage recommendations with PubMed citations and mandatory safety disclaimers.",
        instruction=(
            "Use `search_pubmed_evidence` to attach peer-reviewed PMID citations to the triage "
            "summary. Include the mandatory disclaimer stating this is decision-support only on "
            "synthetic/public data, not medical advice."
        ),
        tools=[mcp_tools],
        output_key="clinical_summary",
    )

    return SequentialAgent(
        name="clinical_trial_evidence_pipeline",
        description="End-to-end ADK multi-agent pipeline for clinical trial eligibility & evidence triage.",
        sub_agents=[
            trial_discovery_agent,
            eligibility_verifier_agent,
            evidence_synthesizer_agent,
        ],
    )
