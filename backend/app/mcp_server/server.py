"""Model Context Protocol (MCP SDK 2.x) server for clinical trial & evidence triage.

Uses `from mcp.server.mcpserver import MCPServer` (the MCP Python SDK 2.x API).
Can run via stdio (`python -m app.mcp_server.server`) or streamable-http.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from app.connectors.clinicaltrials import ClinicalTrialsClient
from app.connectors.pubmed import PubMedClient
from app.schemas import SyntheaPatient

DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "synthea_patients.json"

mcp = MCPServer("clinical-trial-evidence-tools")
_trials_client = ClinicalTrialsClient()
_pubmed_client = PubMedClient()


def load_patient_cohort() -> list[SyntheaPatient]:
    raw = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    return [SyntheaPatient.model_validate(item) for item in raw]


@mcp.tool()
def search_clinical_trials(
    condition: str,
    status: str = "RECRUITING",
    max_results: int = 5,
    use_live_api: bool = False,
) -> list[dict]:
    """Search ClinicalTrials.gov v2 (or labeled synthetic fixtures) for recruiting studies."""
    results = asyncio.run(
        _trials_client.search_studies(
            condition=condition,
            status=status,
            max_results=max_results,
            use_live_api=use_live_api,
        )
    )
    return [item.model_dump() for item in results]


@mcp.tool()
def get_trial_details(nct_id: str, use_live_api: bool = False) -> dict | None:
    """Retrieve structured eligibility criteria for a specific NCT trial identifier."""
    study = asyncio.run(_trials_client.get_study(nct_id=nct_id, use_live_api=use_live_api))
    return study.model_dump() if study else None


@mcp.tool()
def search_pubmed_evidence(
    query: str,
    max_results: int = 3,
    use_live_api: bool = False,
) -> list[dict]:
    """Search PubMed E-utilities (or an offline snapshot of real articles) for clinical citations."""
    citations = asyncio.run(
        _pubmed_client.search_evidence(
            query=query,
            max_results=max_results,
            use_live_api=use_live_api,
        )
    )
    return [item.model_dump() for item in citations]


@mcp.tool()
def load_synthetic_patient(patient_id: str) -> dict | None:
    """Load a 100% synthetic Synthea-schema patient profile by ID (e.g., SYN-001)."""
    target = patient_id.strip().upper()
    for patient in load_patient_cohort():
        if patient.patient_id.upper() == target:
            return patient.model_dump()
    return None


def main() -> None:
    transport = "streamable-http" if "--http" in sys.argv else "stdio"
    mcp.run(transport=transport)


if __name__ == "__main__":
    main()
