"""Deterministic clinical eligibility verification engine for inclusion/exclusion rules."""

from __future__ import annotations

import re

from app.schemas import (
    CriterionAssessment,
    EligibilityVerdict,
    SyntheaPatient,
    TrialMatch,
    TrialRecord,
)

_FILLER_WORDS = {"and", "in", "of", "or", "the", "with"}


def _condition_words(text: str) -> set[str]:
    # "Non-Small" becomes "nonsmall", so it never matches "Small Cell Lung Cancer".
    joined = re.sub(r"\bnon[-\s]+", "non", text.lower())
    return set(re.findall(r"[a-z0-9]+", joined)) - _FILLER_WORDS


def _condition_matches(trial_condition: str, patient_conditions: list[str]) -> bool:
    """Require every word of the trial condition in one patient diagnosis; a shared word is not enough."""
    required = _condition_words(trial_condition)
    return bool(required) and any(required <= _condition_words(cond) for cond in patient_conditions)


def _extract_egfr(patient: SyntheaPatient) -> float | None:
    val = patient.labs.get("egfr_ml_min")
    if isinstance(val, (int, float)):
        return float(val)
    return None


def evaluate_trial_eligibility(patient: SyntheaPatient, trial: TrialRecord) -> TrialMatch:
    """Evaluate a synthetic patient against structured trial inclusion & exclusion rules."""
    checks: list[CriterionAssessment] = []
    hard_fail = False
    unknown_count = 0

    # 1. Age window
    if trial.min_age <= patient.age <= trial.max_age:
        checks.append(
            CriterionAssessment(
                criterion=f"Age {trial.min_age}-{trial.max_age} years",
                type="inclusion",
                status="met",
                rationale=f"Patient age ({patient.age}) falls within protocol range.",
            )
        )
    else:
        hard_fail = True
        checks.append(
            CriterionAssessment(
                criterion=f"Age {trial.min_age}-{trial.max_age} years",
                type="exclusion" if patient.age < trial.min_age else "inclusion",
                status="not_met",
                rationale=(
                    f"Patient age ({patient.age}) is outside required bounds "
                    f"[{trial.min_age}, {trial.max_age}]."
                ),
            )
        )

    # 2. Condition alignment
    if any(_condition_matches(cond, patient.conditions) for cond in trial.conditions):
        checks.append(
            CriterionAssessment(
                criterion=f"Target condition match ({', '.join(trial.conditions[:2])})",
                type="inclusion",
                status="met",
                rationale=f"Matches synthetic profile conditions: {', '.join(patient.conditions[:2])}.",
            )
        )
    else:
        unknown_count += 1
        checks.append(
            CriterionAssessment(
                criterion=f"Target condition match ({', '.join(trial.conditions[:2])})",
                type="inclusion",
                status="unknown",
                rationale="Requires clinician confirmation of primary diagnosis alignment.",
            )
        )

    # 3. Required biomarkers
    patient_bio_text = " ".join(patient.biomarkers).lower()
    for marker in trial.required_biomarkers:
        if marker.lower() in patient_bio_text:
            checks.append(
                CriterionAssessment(
                    criterion=f"Biomarker requirement: {marker}",
                    type="inclusion",
                    status="met",
                    rationale=f"Synthetic profile documents {marker} biomarker status.",
                )
            )
        else:
            unknown_count += 1
            checks.append(
                CriterionAssessment(
                    criterion=f"Biomarker requirement: {marker}",
                    type="inclusion",
                    status="unknown",
                    rationale=f"{marker} status not documented in synthetic profile.",
                )
            )

    for marker, line in trial.biomarker_mentions.items():
        documented = [b for b in patient.biomarkers if marker.lower() in b.lower()]
        unknown_count += 1
        checks.append(
            CriterionAssessment(
                criterion=f"Biomarker mentioned in protocol: {marker}",
                type="inclusion",
                status="unknown",
                rationale=f"Patient: {', '.join(documented) or 'not documented'}. Protocol: {line}",
            )
        )

    # 4. Renal function (eGFR) exclusion check
    if trial.min_egfr is not None:
        egfr = _extract_egfr(patient)
        if egfr is None:
            unknown_count += 1
            checks.append(
                CriterionAssessment(
                    criterion=f"Renal safety threshold (eGFR >= {trial.min_egfr:.0f})",
                    type="exclusion",
                    status="unknown",
                    rationale="Missing eGFR lab measurement.",
                )
            )
        elif egfr >= trial.min_egfr:
            checks.append(
                CriterionAssessment(
                    criterion=f"Renal safety threshold (eGFR >= {trial.min_egfr:.0f})",
                    type="exclusion",
                    status="met",
                    rationale=f"Patient eGFR ({egfr:.0f} mL/min/1.73m2) clears exclusion floor.",
                )
            )
        else:
            hard_fail = True
            checks.append(
                CriterionAssessment(
                    criterion=f"Renal safety threshold (eGFR >= {trial.min_egfr:.0f})",
                    type="exclusion",
                    status="not_met",
                    rationale=(
                        f"Excluded due to renal impairment: eGFR {egfr:.0f} < "
                        f"minimum required {trial.min_egfr:.0f} mL/min/1.73m2."
                    ),
                )
            )

    # 5. ECOG performance status check
    if trial.max_ecog is not None:
        if patient.ecog_status is None:
            unknown_count += 1
            checks.append(
                CriterionAssessment(
                    criterion=f"ECOG performance status <= {trial.max_ecog}",
                    type="inclusion",
                    status="unknown",
                    rationale="Missing ECOG performance status.",
                )
            )
        elif patient.ecog_status <= trial.max_ecog:
            checks.append(
                CriterionAssessment(
                    criterion=f"ECOG performance status <= {trial.max_ecog}",
                    type="inclusion",
                    status="met",
                    rationale=f"Patient ECOG ({patient.ecog_status}) satisfies protocol ceiling.",
                )
            )
        else:
            hard_fail = True
            checks.append(
                CriterionAssessment(
                    criterion=f"ECOG performance status <= {trial.max_ecog}",
                    type="exclusion",
                    status="not_met",
                    rationale=f"Patient ECOG ({patient.ecog_status}) exceeds max {trial.max_ecog}.",
                )
            )

    # 6. A live protocol always has free-text criteria that these rules do not evaluate.
    if trial.source == "live_api":
        unknown_count += 1
        checks.append(
            CriterionAssessment(
                criterion="Remaining protocol criteria",
                type="inclusion",
                status="unknown",
                rationale=(
                    f"The registry lists {trial.free_text_criteria_count} free-text criteria lines. "
                    "Only the checks shown here were evaluated; review the full protocol."
                ),
            )
        )

    met_count = sum(1 for c in checks if c.status == "met")
    score = round(met_count / max(1, len(checks)), 2)

    verdict: EligibilityVerdict
    if hard_fail:
        verdict = "ineligible"
        score = round(min(score, 0.45), 2)
    elif unknown_count == 0:
        verdict = "eligible"
    else:
        verdict = "potential_match"

    return TrialMatch(
        nct_id=trial.nct_id,
        title=trial.title,
        phase=trial.phase,
        status=trial.status,
        conditions=trial.conditions,
        locations=trial.locations,
        eligibility_score=score,
        eligibility_verdict=verdict,
        criteria_checks=checks,
        url=trial.url,
        source=trial.source,
    )
