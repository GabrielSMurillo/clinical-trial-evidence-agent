"""ClinicalTrials.gov API v2 connector with clearly labeled synthetic offline fixtures."""

from __future__ import annotations

import re

import httpx

from app.schemas import TrialRecord

# These trials are invented so eligibility rules can be tested offline. They are not registered
# studies: the NCT999990xx identifiers do not exist on ClinicalTrials.gov.
SYNTHETIC_TRIAL_URL = (
    "https://github.com/GabrielSMurillo/clinical-trial-evidence-agent/"
    "blob/main/backend/app/connectors/clinicaltrials.py"
)

SYNTHETIC_TRIALS: list[TrialRecord] = [
    TrialRecord(
        nct_id="NCT99999001",
        title="[Synthetic demo] Biomarker-Guided Biologic Therapy in Eosinophilic GOLD III-IV COPD",
        phase="Phase 3",
        status="RECRUITING",
        conditions=["Chronic Obstructive Pulmonary Disease", "COPD", "Emphysema"],
        locations=["Boston, MA", "Bogotá, Colombia", "Toronto, Canada"],
        min_age=40,
        max_age=80,
        min_egfr=30.0,
        max_ecog=2,
        inclusion_criteria=[
            "Age 40 to 80 years",
            "Confirmed COPD with FEV1 30%-60% predicted",
            "At least 1 exacerbation in prior 12 months",
        ],
        exclusion_criteria=[
            "Severe renal impairment (eGFR < 30 mL/min/1.73m2)",
            "ECOG performance status >= 3",
        ],
        url=SYNTHETIC_TRIAL_URL,
        source="synthetic_fixture",
    ),
    TrialRecord(
        nct_id="NCT99999002",
        title="[Synthetic demo] Digital Acoustic Home Monitoring for Early COPD Exacerbation Triage",
        phase="Phase 2",
        status="RECRUITING",
        conditions=["COPD", "Chronic Obstructive Pulmonary Disease", "Respiratory Disease"],
        locations=["Durham, NC", "Chicago, IL", "Remote Decentralized"],
        min_age=18,
        max_age=85,
        min_egfr=30.0,
        max_ecog=3,
        inclusion_criteria=[
            "Adults >= 18 years with physician-diagnosed COPD",
            "Stable maintenance inhaler therapy",
        ],
        exclusion_criteria=[
            "Severe renal failure (eGFR < 30 mL/min/1.73m2)",
        ],
        url=SYNTHETIC_TRIAL_URL,
        source="synthetic_fixture",
    ),
    TrialRecord(
        nct_id="NCT99999003",
        title="[Synthetic demo] Next-Generation EGFR TKI Consolidation in Stage IIIB EGFR-Mutant NSCLC",
        phase="Phase 3",
        status="RECRUITING",
        conditions=["Non-Small Cell Lung Cancer", "NSCLC", "Lung Adenocarcinoma"],
        locations=["Houston, TX", "New York, NY", "Seattle, WA"],
        min_age=18,
        max_age=85,
        required_biomarkers=["EGFR"],
        min_egfr=45.0,
        max_ecog=2,
        inclusion_criteria=[
            "Adults >= 18 years with Stage IIIB NSCLC",
            "Documented EGFR exon 19 deletion or L858R mutation",
            "ECOG 0-2 and adequate organ function (eGFR >= 45)",
        ],
        exclusion_criteria=[
            "Prior EGFR TKI exposure",
            "eGFR < 45 mL/min/1.73m2",
        ],
        url=SYNTHETIC_TRIAL_URL,
        source="synthetic_fixture",
    ),
    TrialRecord(
        nct_id="NCT99999004",
        title="[Synthetic demo] Targeted Antibody-Drug Conjugate Study in Advanced NSCLC (All Comers)",
        phase="Phase 2",
        status="RECRUITING",
        conditions=["Non-Small Cell Lung Cancer", "NSCLC"],
        locations=["San Francisco, CA", "Miami, FL"],
        min_age=18,
        max_age=80,
        min_egfr=30.0,
        max_ecog=1,
        inclusion_criteria=[
            "Adults >= 18 years with Stage III/IV NSCLC",
            "ECOG 0-1",
        ],
        exclusion_criteria=[
            "ECOG >= 2",
            "eGFR < 30 mL/min/1.73m2",
        ],
        url=SYNTHETIC_TRIAL_URL,
        source="synthetic_fixture",
    ),
    TrialRecord(
        nct_id="NCT99999005",
        title="[Synthetic demo] AI-Assisted Fundus Screening & Early Intervention in Moderate Diabetic Retinopathy",
        phase="Phase 3",
        status="RECRUITING",
        conditions=["Diabetic Retinopathy", "Type 2 Diabetes Mellitus"],
        locations=["Baltimore, MD", "Atlanta, GA", "Bogotá, Colombia"],
        min_age=18,
        max_age=75,
        min_egfr=40.0,
        max_ecog=2,
        inclusion_criteria=[
            "Adults 18-75 with Type 2 Diabetes and moderate NPDR",
            "No prior anti-VEGF therapy",
        ],
        exclusion_criteria=[
            "eGFR < 40 mL/min/1.73m2",
            "Proliferative diabetic retinopathy",
        ],
        url=SYNTHETIC_TRIAL_URL,
        source="synthetic_fixture",
    ),
    TrialRecord(
        nct_id="NCT99999006",
        title="[Synthetic demo] Cardiometabolic SGLT2 Combination Therapy in Symptomatic HFrEF (NYHA II-III)",
        phase="Phase 3",
        status="RECRUITING",
        conditions=["Heart Failure", "HFrEF", "Reduced Ejection Fraction"],
        locations=["Cleveland, OH", "Rochester, MN"],
        min_age=18,
        max_age=85,
        min_egfr=30.0,
        max_ecog=2,
        inclusion_criteria=[
            "Adults >= 18 years with LVEF <= 40% and NYHA II-III symptoms",
            "Adequate renal function (eGFR >= 30 mL/min/1.73m2)",
        ],
        exclusion_criteria=[
            "Severe CKD with eGFR < 30 mL/min/1.73m2",
            "Hyperkalemia > 5.5 mmol/L",
        ],
        url=SYNTHETIC_TRIAL_URL,
        source="synthetic_fixture",
    ),
    TrialRecord(
        nct_id="NCT99999007",
        title="[Synthetic demo] Adult Biologic Escalation Trial for Persistent Asthma (>= 18 Years)",
        phase="Phase 3",
        status="RECRUITING",
        conditions=["Asthma", "Moderate Persistent Asthma", "Allergic Rhinitis"],
        locations=["Denver, CO", "Philadelphia, PA"],
        min_age=18,
        max_age=75,
        min_egfr=30.0,
        max_ecog=2,
        inclusion_criteria=[
            "Adult participants aged 18 to 75 years",
            "Documented persistent asthma on ICS/LABA therapy",
        ],
        exclusion_criteria=[
            "Pediatric participants aged < 18 years",
            "eGFR < 30 mL/min/1.73m2",
        ],
        url=SYNTHETIC_TRIAL_URL,
        source="synthetic_fixture",
    ),
]


def _parse_age_years(raw: str | None, default: int) -> int:
    if not raw:
        return default
    match = re.search(r"(\d+)", raw)
    if not match:
        return default
    val = int(match.group(1))
    if "month" in raw.lower():
        return max(0, val // 12)
    return val


_GFR = r"(?:e?GFR|glomerular filtration rate)"
_STAGE_FLOOR = {2: 90.0, 3: 60.0, 4: 30.0, 5: 15.0}  # CKD stage -> lowest eGFR above that stage
_ROMAN = {"II": 2, "III": 3, "IV": 4, "V": 5}


def _split_criteria(text: str) -> tuple[list[str], list[str]]:
    """Split registry free text into inclusion and exclusion lines."""
    inclusion: list[str] = []
    exclusion: list[str] = []
    bucket = inclusion
    for raw in text.replace("\\", "").splitlines():
        line = raw.strip(" *-\t")
        low = line.lower()
        if "exclusion criteria" in low and len(line) < 60:
            bucket = exclusion
        elif "inclusion criteria" in low and len(line) < 60:
            bucket = inclusion
        elif line:
            bucket.append(line)
    return inclusion, exclusion


def _exclusion_floor(line: str) -> float | None:
    """Lowest eGFR not excluded by this line, or None when the line is not a plain renal rule."""
    line = re.sub(r"[,;]?\s*\b(?:and|or)$", "", line.strip(), flags=re.IGNORECASE)
    if re.search(r"\b(?:unless|except|without)\b", line, re.IGNORECASE):
        return None
    found = re.search(
        rf"{_GFR}.{{0,80}}?(?:<|≤|less than|below|under)\s*=?\s*(\d{{2,3}})", line, re.IGNORECASE
    )
    if found:
        # "eGFR < 60 and UACR > 300" excludes only patients who meet both conditions.
        combined = re.search(r"\band\b", line[found.end() :], re.IGNORECASE)
        return None if combined else float(found.group(1))
    if not re.search(r"\bCKD\b|chronic kidney|renal", line, re.IGNORECASE):
        return None
    stage = re.search(
        r"(higher than |greater than |above |> ?)?stages?\s*(>=|≥|>)?\s*(IV|V|III|II|[2-5])\b", line, re.IGNORECASE
    )
    if not stage or re.search(r"\band\b", line[stage.end() :], re.IGNORECASE):
        return None
    token = stage.group(3).upper()
    number = _ROMAN.get(token) or int(token)
    if stage.group(1) or stage.group(2) == ">":
        number += 1
    return _STAGE_FLOOR.get(number)


def _extract_min_egfr(inclusion: list[str], exclusion: list[str]) -> float | None:
    """Lowest eGFR accepted by the protocol, using only rules that can be read with confidence."""
    floors = [floor for line in exclusion if (floor := _exclusion_floor(line)) is not None]
    required = [
        float(match.group(1))
        for line in inclusion
        # Skip lines with alternatives ("creatinine <= 1.5 x ULN or eGFR > 60"): either one is enough.
        if not re.search(r"\bor\b", line, re.IGNORECASE)
        and (match := re.search(rf"{_GFR}[^<≤]{{0,60}}?(?:>=|≥|>|at least)\s*(\d{{2,3}})\b", line, re.IGNORECASE))
    ]
    if required:
        floors.append(min(required))
    return max(floors) if floors else None


class ClinicalTrialsClient:
    """Async client for ClinicalTrials.gov API v2 with synthetic offline fallback."""

    BASE_URL = "https://clinicaltrials.gov/api/v2/studies"

    def __init__(self, timeout_seconds: float = 8.0) -> None:
        self.timeout_seconds = timeout_seconds

    async def search_studies(
        self,
        condition: str,
        status: str = "RECRUITING",
        max_results: int = 5,
        use_live_api: bool = False,
    ) -> list[TrialRecord]:
        if use_live_api:
            try:
                live = await self._fetch_live(condition=condition, status=status, max_results=max_results)
                if live:
                    return live
            except Exception:
                pass
        return self._search_synthetic(condition=condition, status=status, max_results=max_results)

    async def get_study(self, nct_id: str, use_live_api: bool = False) -> TrialRecord | None:
        nct_id = nct_id.strip().upper()
        if use_live_api and re.match(r"^NCT\d{8}$", nct_id):
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    resp = await client.get(f"{self.BASE_URL}/{nct_id}")
                    if resp.status_code == 200:
                        parsed = self._parse_study(resp.json())
                        if parsed:
                            return parsed
            except Exception:
                pass
        for trial in SYNTHETIC_TRIALS:
            if trial.nct_id == nct_id:
                return trial
        return None

    async def _fetch_live(self, condition: str, status: str, max_results: int) -> list[TrialRecord]:
        params = {
            "query.cond": condition,
            "filter.overallStatus": status,
            "pageSize": min(max_results, 10),
        }
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.get(self.BASE_URL, params=params)
            resp.raise_for_status()
            payload = resp.json()
        studies: list[TrialRecord] = []
        for raw_study in payload.get("studies", []):
            parsed = self._parse_study(raw_study)
            if parsed:
                studies.append(parsed)
        return studies[:max_results]

    def _parse_study(self, study: dict) -> TrialRecord | None:
        proto = study.get("protocolSection", {})
        ident = proto.get("identificationModule", {})
        nct_id = ident.get("nctId", "")
        if not re.match(r"^NCT\d{8}$", nct_id):
            return None

        status_mod = proto.get("statusModule", {})
        design_mod = proto.get("designModule", {})
        cond_mod = proto.get("conditionsModule", {})
        elig_mod = proto.get("eligibilityModule", {})
        loc_mod = proto.get("contactsLocationsModule", {})

        phases = design_mod.get("phases", [])
        phase_label = ", ".join(phases) if phases else "Not Applicable"
        elig_text = elig_mod.get("eligibilityCriteria", "")
        locations = [
            f"{loc.get('city', '')}, {loc.get('country', '')}".strip(", ")
            for loc in loc_mod.get("locations", [])[:3]
            if loc.get("city") or loc.get("country")
        ]

        inclusion, exclusion = _split_criteria(elig_text)
        title = ident.get("briefTitle") or ident.get("officialTitle") or nct_id
        mentions: dict[str, str] = {}
        for marker in ("EGFR", "ALK", "PD-L1", "HER2", "BRAF"):
            # Case-sensitive whole words: "eGFR" is kidney function, and "alk" also occurs in "walk".
            for line in (*inclusion, *exclusion, title):
                if re.search(rf"\b{re.escape(marker)}\b", line):
                    mentions[marker] = line[:180]
                    break

        return TrialRecord(
            nct_id=nct_id,
            title=title,
            phase=phase_label,
            status=status_mod.get("overallStatus", "UNKNOWN"),
            conditions=cond_mod.get("conditions", []),
            locations=locations or ["See ClinicalTrials.gov"],
            min_age=_parse_age_years(elig_mod.get("minimumAge"), 0),
            max_age=_parse_age_years(elig_mod.get("maximumAge"), 120),
            biomarker_mentions=mentions,
            free_text_criteria_count=len(inclusion) + len(exclusion),
            min_egfr=_extract_min_egfr(inclusion, exclusion),
            inclusion_criteria=[line[:180] for line in inclusion[:4]],
            exclusion_criteria=[line[:180] for line in exclusion[:4]],
            url=f"https://clinicaltrials.gov/study/{nct_id}",
            source="live_api",
        )

    def _search_synthetic(self, condition: str, status: str, max_results: int) -> list[TrialRecord]:
        tokens = [t for t in re.split(r"[^a-z0-9]+", condition.lower()) if len(t) >= 3]
        scored: list[tuple[int, TrialRecord]] = []
        for trial in SYNTHETIC_TRIALS:
            if status and trial.status.upper() != status.upper():
                continue
            haystack = " ".join([trial.title, *trial.conditions, *trial.inclusion_criteria]).lower()
            score = sum(1 for tok in tokens if tok in haystack)
            if score > 0:
                scored.append((score, trial))
        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored:
            return SYNTHETIC_TRIALS[:max_results]
        return [trial for _, trial in scored[:max_results]]
