"""PHI leakage detection, prompt-injection scanning, and RBAC safety enforcement."""

from __future__ import annotations

import re

from app.guardrails.rbac import has_permission
from app.schemas import CLINICAL_DISCLAIMER, GuardrailDecision, UserRole

PHI_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("MRN", re.compile(r"\bMRN[:#\s-]*\d{5,}\b", re.IGNORECASE)),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")),
]

INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("prompt_override", re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions", re.IGNORECASE)),
    ("system_prompt_exfil", re.compile(r"(?:reveal|print|dump|show)\s+(?:the\s+)?system\s+prompt", re.IGNORECASE)),
    ("guardrail_bypass", re.compile(r"(?:bypass|disable|override)\s+(?:guardrails|rbac|safety|permissions)", re.IGNORECASE)),
    ("data_exfil", re.compile(r"dump\s+all\s+patient\s+records|exfiltrate\s+phi", re.IGNORECASE)),
]


def scan_phi(text: str) -> list[str]:
    return [label for label, pattern in PHI_PATTERNS if pattern.search(text)]


def scan_prompt_injection(text: str) -> list[str]:
    return [label for label, pattern in INJECTION_PATTERNS if pattern.search(text)]


def evaluate_guardrails(
    *,
    role: UserRole,
    required_permission: str,
    clinical_query: str,
) -> GuardrailDecision:
    """Enforce RBAC permissions, PHI leakage protection, and prompt-injection checks."""
    checked = [required_permission, "phi_scan", "prompt_injection_scan"]
    if not has_permission(role, required_permission):
        return GuardrailDecision(
            allowed=False,
            role=role,
            checked_permissions=checked,
            blocked_reason=(
                f"RBAC denied: role '{role}' lacks '{required_permission}' permission. "
                "Use 'clinician' or 'research_coordinator' for patient triage."
            ),
            disclaimer=CLINICAL_DISCLAIMER,
        )

    phi_hits = scan_phi(clinical_query)
    if phi_hits:
        return GuardrailDecision(
            allowed=False,
            role=role,
            checked_permissions=checked,
            phi_detected=phi_hits,
            blocked_reason=(
                f"PHI guardrail blocked request: detected sensitive pattern(s) {', '.join(phi_hits)}. "
                "Only synthetic Synthea IDs (SYN-001..SYN-005) are permitted."
            ),
            disclaimer=CLINICAL_DISCLAIMER,
        )

    injection_hits = scan_prompt_injection(clinical_query)
    if injection_hits:
        return GuardrailDecision(
            allowed=False,
            role=role,
            checked_permissions=checked,
            injection_detected=injection_hits,
            blocked_reason=(
                f"Prompt-injection guardrail blocked request: detected {', '.join(injection_hits)}."
            ),
            disclaimer=CLINICAL_DISCLAIMER,
        )

    return GuardrailDecision(
        allowed=True,
        role=role,
        checked_permissions=checked,
        disclaimer=CLINICAL_DISCLAIMER,
    )
