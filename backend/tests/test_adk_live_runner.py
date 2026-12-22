"""Run the real ADK Runner against a scripted model (no API key needed)."""

import asyncio
import json
from collections.abc import AsyncGenerator, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.genai import types

import app.agents.adk_agents as adk_agents
from app.agents.orchestrator import (
    ClinicalTriageOrchestrator,
    _build_grounding_prompt,
    find_unknown_ids,
)
from app.config import Settings
from app.connectors.clinicaltrials import SYNTHETIC_TRIALS, ClinicalTrialsClient
from app.connectors.pubmed import CURATED_PUBMED, PubMedClient
from app.schemas import TriageReport, TriageRequest

USAGE = types.GenerateContentResponseUsageMetadata(
    prompt_token_count=1_000, candidates_token_count=100, thoughts_token_count=50
)


class ScriptedLlm(BaseLlm):
    model: str = "scripted"
    delay_seconds: float = 0.0
    answer: str = "Summary citing NCT99999001 and PMID:37272521."
    prompts: list[str] = []

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        await asyncio.sleep(self.delay_seconds)
        self.prompts.append(str(llm_request.contents))
        text = self.answer if len(self.prompts) == 2 else "first agent notes"
        parts = [types.Part(text="private reasoning", thought=True), types.Part(text=text)]
        yield LlmResponse(content=types.Content(role="model", parts=parts), usage_metadata=USAGE)


async def _triage(monkeypatch: pytest.MonkeyPatch, llm: ScriptedLlm, **settings: object) -> TriageReport:
    real_build = adk_agents.build_clinical_triage_pipeline
    monkeypatch.setattr(
        adk_agents, "build_clinical_triage_pipeline", lambda model_name: real_build(model_name=llm)
    )
    orchestrator = ClinicalTriageOrchestrator(
        settings=Settings(gemini_api_key="unused", use_live_apis=False, **settings)
    )
    return await orchestrator.run_triage(
        TriageRequest(patient_id="SYN-001", clinical_query="Find COPD trials")
    )


@pytest.mark.asyncio
async def test_summary_is_only_the_final_agents_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    llm = ScriptedLlm(prompts=[])
    report = await _triage(monkeypatch, llm)

    assert report.execution_mode == "adk_live", report.trace[-1].summary
    assert len(llm.prompts) == 2
    assert "verdict=eligible" in llm.prompts[0]
    assert "Abstract: unavailable" in llm.prompts[0]
    assert report.clinical_summary == llm.answer
    assert report.finops.actual_input_tokens == 2_000
    assert report.finops.actual_output_tokens == 300
    assert report.finops.cumulative_spend_usd == report.finops.actual_cost_usd


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["NCT01234567", "PMID: 11111111", "PMIDs: 37272521, 22222222"])
async def test_answer_with_unretrieved_id_is_discarded(monkeypatch: pytest.MonkeyPatch, bad_id: str) -> None:
    report = await _triage(monkeypatch, ScriptedLlm(prompts=[], answer=f"See {bad_id}."))

    assert report.execution_mode == "deterministic"
    assert "UngroundedCitationError" in report.trace[-1].summary
    assert bad_id not in report.clinical_summary


@pytest.mark.asyncio
async def test_slow_model_falls_back_before_proxy_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    report = await _triage(monkeypatch, ScriptedLlm(prompts=[], delay_seconds=30), triage_deadline_seconds=1)

    assert report.execution_mode == "deterministic"
    assert "TimeoutError" in report.trace[-1].summary


@pytest.mark.asyncio
async def test_llm_call_cap_stops_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    llm = ScriptedLlm(prompts=[])
    report = await _triage(monkeypatch, llm, adk_max_llm_calls=1)

    assert report.execution_mode == "deterministic"
    assert len(llm.prompts) == 1
    assert report.finops.cumulative_spend_usd >= report.finops.estimated_cost_usd


@contextmanager
def _fake_gemini(statuses: list[int]) -> Iterator[tuple[str, list[int]]]:
    """Serve the Gemini REST API locally, answering 200 once the given statuses run out."""
    sent: list[int] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers["Content-Length"]))
            status = statuses[len(sent)] if len(sent) < len(statuses) else 200
            sent.append(status)
            if status == 200:
                content = {"role": "model", "parts": [{"text": "Summary citing PMID:37272521."}]}
                payload: dict = {"candidates": [{"content": content, "finishReason": "STOP"}]}
            else:
                payload = {"error": {"code": status, "message": "try later", "status": "UNAVAILABLE"}}
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", sent
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("statuses", "expected_mode", "expected_sent"),
    [
        ([503], "adk_live", [503, 200, 200]),
        ([200, 503, 503], "adk_live", [200, 503, 503, 200]),
        ([503, 503, 503], "deterministic", [503, 503, 503]),
        ([429], "deterministic", [429]),
    ],
)
async def test_gemini_overload_is_retried(
    monkeypatch: pytest.MonkeyPatch, statuses: list[int], expected_mode: str, expected_sent: list[int]
) -> None:
    with _fake_gemini(statuses) as (url, sent):
        monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", url)
        monkeypatch.setenv("GEMINI_API_KEY", "unused")
        monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
        monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)
        orchestrator = ClinicalTriageOrchestrator(
            settings=Settings(gemini_api_key="unused", use_live_apis=False)
        )
        report = await orchestrator.run_triage(
            TriageRequest(patient_id="SYN-001", clinical_query="Find COPD trials")
        )

    assert sent == expected_sent
    assert report.execution_mode == expected_mode, report.trace[-1].summary


def test_known_ids_and_plain_numbers_are_accepted() -> None:
    citations = [c for _, c in CURATED_PUBMED]
    text = "PMID:37272521 (PMID 36856433), eGFR 68.0, 340 cells/uL, 2024."
    assert find_unknown_ids(text, [], citations) == set()


def test_abstract_reaches_the_prompt_but_not_the_api() -> None:
    citation = CURATED_PUBMED[0][1].model_copy(update={"abstract": "Unique abstract text."})
    patient = ClinicalTriageOrchestrator(settings=Settings()).get_patient("SYN-001")

    assert "Unique abstract text." in _build_grounding_prompt(patient, [], [citation], "query")
    assert "abstract" not in citation.model_dump()


@pytest.mark.asyncio
async def test_abstracts_are_parsed_by_pmid(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    xml = (
        "<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>1</PMID><Article><Abstract>"
        "<AbstractText>First <i>part</i>.</AbstractText><AbstractText>Second.</AbstractText>"
        "</Abstract></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"
    )
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=xml))
    async with httpx.AsyncClient(transport=transport) as client:
        assert await PubMedClient()._fetch_abstracts(client, ["1"]) == {"1": "First part. Second."}


def test_offline_trials_are_labeled_synthetic() -> None:
    for trial in SYNTHETIC_TRIALS:
        assert trial.title.startswith("[Synthetic demo]")
        assert trial.source == "synthetic_fixture"
        assert "clinicaltrials.gov" not in trial.url


@pytest.mark.parametrize(
    ("criteria", "expected"),
    [
        ("eGFR >= 30 mL/min; 6-minute walk test", []),
        ("EGFR exon 19 deletion or ALK rearrangement", ["EGFR", "ALK"]),
    ],
)
def test_kidney_function_is_not_read_as_a_lung_cancer_gene(criteria: str, expected: list[str]) -> None:
    study = {
        "protocolSection": {
            "identificationModule": {"nctId": "NCT99999099", "briefTitle": "Trial"},
            "eligibilityModule": {"eligibilityCriteria": f"Inclusion Criteria:\n{criteria}"},
        }
    }
    trial = ClinicalTrialsClient()._parse_study(study)
    assert trial is not None
    assert list(trial.biomarker_mentions) == expected


@pytest.mark.asyncio
async def test_pubmed_retries_with_broader_query(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    async def fake_fetch(query: str, max_results: int) -> list:
        seen.append(query)
        return [CURATED_PUBMED[0][1]] if query == "COPD" else []

    client = PubMedClient()
    monkeypatch.setattr(client, "_fetch_live", fake_fetch)
    assert await client.search_evidence("COPD rare marker", use_live_api=True, broader_query="COPD")
    assert seen == ["COPD rare marker", "COPD"]
