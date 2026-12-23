"""Eligibility rules checked against wording taken from real ClinicalTrials.gov protocols."""

import pytest

from app.agents.eligibility import evaluate_trial_eligibility
from app.connectors.clinicaltrials import SYNTHETIC_TRIALS, ClinicalTrialsClient, _extract_min_egfr
from app.mcp_server.server import load_patient_cohort

PATIENTS = {p.patient_id: p for p in load_patient_cohort()}


def _live_trial(criteria: str, condition: str):
    return ClinicalTrialsClient()._parse_study(
        {
            "protocolSection": {
                "identificationModule": {"nctId": "NCT99999099", "briefTitle": "Trial"},
                "conditionsModule": {"conditions": [condition]},
                "eligibilityModule": {"eligibilityCriteria": criteria, "minimumAge": "18 Years"},
            }
        }
    )


@pytest.mark.parametrize(
    ("line", "floor"),
    [
        ("Chronic kidney disease stage 4 or 5, and", 30),
        ("Renal disease or eGFR < 30 mL/min/1.73m2 (as estimated by the simplified MDRD formula)", 30),
        ("14. Renal disease or eGFR < 30 mL/min/1.73m2 at Screening or history of dialysis.", 30),
        ("Estimated glomerular filtration rate (eGFR) <25 ml/min/1.73m2", 25),
        ("chronic kidney disease (higher than stage III)", 30),
        ("Significant renal disease (Glomerular Filtration Rate < 50 mL/min/1.73m2)", 50),
        ("Chronic kidney disease with eGFR < 60 and UACR > 300 mg/g", None),
        ("Known chronic kidney disease", None),
        ("Stage IV non-small cell lung cancer", None),
    ],
)
def test_renal_exclusion_lines(line: str, floor: float | None) -> None:
    assert _extract_min_egfr([], [line]) == floor


def test_inclusion_of_kidney_disease_is_not_an_exclusion() -> None:
    assert _extract_min_egfr(["Patients with a diagnosis of CKD stage 3-5 non-dialysis"], []) is None


@pytest.mark.parametrize(
    ("line", "floor"),
    [
        ("GFR ≥45 mL/min/1.73 m2.", 45),
        ("Serum creatinine ≤ 1.5 x ULN or eGFR > 60 mL/min", None),
        ("CKD (eGFR <60 mL/min/1.73m2, UACR > 300 mg/g)", None),
    ],
)
def test_renal_inclusion_lines(line: str, floor: float | None) -> None:
    assert _extract_min_egfr([line], []) == floor


def test_escaped_registry_text_excludes_patient_with_low_egfr() -> None:
    trial = _live_trial("Inclusion Criteria:\n\n* Adults\n\nExclusion Criteria:\n\n* eGFR \\< 30", "Heart Failure")
    assert evaluate_trial_eligibility(PATIENTS["SYN-004"], trial).eligibility_verdict == "ineligible"
    assert evaluate_trial_eligibility(PATIENTS["SYN-001"], trial).eligibility_verdict == "potential_match"


def test_marker_mention_is_never_counted_as_met() -> None:
    trial = _live_trial("Inclusion Criteria:\n* EGFR/ALK gene wild type.", "Non-small Cell Lung Cancer")
    match = evaluate_trial_eligibility(PATIENTS["SYN-002"], trial)
    egfr = next(c for c in match.criteria_checks if c.criterion.endswith("EGFR"))

    assert match.eligibility_verdict == "potential_match"
    assert egfr.status == "unknown"
    assert "wild type" in egfr.rationale and "exon 19 deletion" in egfr.rationale


def test_generic_words_do_not_match_conditions() -> None:
    trial = _live_trial("Inclusion Criteria:\n* Adults", "Chronic Kidney Disease")
    match = evaluate_trial_eligibility(PATIENTS["SYN-001"], trial)
    assert match.criteria_checks[1].status == "unknown"


@pytest.mark.parametrize(
    ("patient_id", "condition", "status"),
    [
        ("SYN-002", "Breast Cancer", "unknown"),
        ("SYN-002", "Small Cell Lung Cancer", "unknown"),
        ("SYN-002", "Renal Cell Carcinoma", "unknown"),
        ("SYN-001", "Idiopathic Pulmonary Fibrosis", "unknown"),
        ("SYN-003", "Type 1 Diabetes Mellitus", "unknown"),
        ("SYN-003", "Proliferative Diabetic Retinopathy", "unknown"),
        ("SYN-002", "Non Small Cell Lung Cancer", "met"),
        ("SYN-002", "Lung Cancer", "met"),
        ("SYN-003", "Diabetes Mellitus, Type 2", "met"),
        ("SYN-004", "Heart Failure", "met"),
    ],
)
def test_condition_needs_every_word_in_one_diagnosis(patient_id: str, condition: str, status: str) -> None:
    trial = _live_trial("Inclusion Criteria:\n* Adults", condition)
    match = evaluate_trial_eligibility(PATIENTS[patient_id], trial)
    assert match.criteria_checks[1].status == status


def test_demo_trials_are_never_eligible_without_a_required_value() -> None:
    pairs = [
        (patient, trial)
        for patient in PATIENTS.values()
        for trial in SYNTHETIC_TRIALS
        if evaluate_trial_eligibility(patient, trial).eligibility_verdict == "eligible"
    ]
    assert len(pairs) == 5
    for patient, trial in pairs:
        for missing in ({"ecog_status": None}, {"labs": {}}, {"conditions": []}):
            match = evaluate_trial_eligibility(patient.model_copy(update=missing), trial)
            assert match.eligibility_verdict == "potential_match", (patient.patient_id, trial.nct_id, missing)
