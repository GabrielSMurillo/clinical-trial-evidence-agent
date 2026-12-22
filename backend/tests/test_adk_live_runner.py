"""Run the real ADK Runner and MCP stdio subprocess against a scripted model (no API key needed)."""

import asyncio
from collections.abc import AsyncGenerator

import pytest
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.genai import types

import app.agents.adk_agents as adk_agents
from app.agents.orchestrator import ClinicalTriageOrchestrator
from app.config import Settings
from app.schemas import TriageReport, TriageRequest

USAGE = types.GenerateContentResponseUsageMetadata(
    prompt_token_count=1_000, candidates_token_count=100, thoughts_token_count=50
)


class ScriptedLlm(BaseLlm):
    model: str = "scripted"
    delay_seconds: float = 0.0
    always_call_tool: bool = False
    calls: list[str] = []

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        await asyncio.sleep(self.delay_seconds)
        tools = llm_request.tools_dict
        self.calls.append(",".join(sorted(tools)))
        last = llm_request.contents[-1].parts[-1] if llm_request.contents else None
        if tools and (self.always_call_tool or not (last and last.function_response)):
            part = types.Part(
                function_call=types.FunctionCall(
                    name="load_synthetic_patient", args={"patient_id": "SYN-001"}
                )
            )
            parts = [part]
        else:
            parts = [
                types.Part(text="private reasoning", thought=True),
                types.Part(text=f"answer-{len(self.calls)}"),
            ]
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
    llm = ScriptedLlm(calls=[])
    report = await _triage(monkeypatch, llm)

    assert report.execution_mode == "adk_live", report.trace[-1].summary
    assert len(llm.calls) == 5
    assert "load_synthetic_patient" in llm.calls[0]
    assert report.clinical_summary == "answer-5"
    assert report.finops.actual_input_tokens == 5_000
    assert report.finops.actual_output_tokens == 750
    assert report.finops.cumulative_spend_usd == report.finops.actual_cost_usd


@pytest.mark.asyncio
async def test_slow_model_falls_back_before_proxy_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    report = await _triage(monkeypatch, ScriptedLlm(calls=[], delay_seconds=30), triage_deadline_seconds=3)

    assert report.execution_mode == "deterministic"
    assert "TimeoutError" in report.trace[-1].summary


@pytest.mark.asyncio
async def test_runaway_tool_loop_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    llm = ScriptedLlm(calls=[], always_call_tool=True)
    report = await _triage(monkeypatch, llm, adk_max_llm_calls=4)

    assert report.execution_mode == "deterministic"
    assert len(llm.calls) == 4
    assert report.finops.cumulative_spend_usd >= report.finops.estimated_cost_usd
