"""Role-Based Access Control (RBAC) policy matrix for agent tool execution."""

from app.schemas import UserRole

ROLE_PERMISSIONS: dict[UserRole, set[str]] = {
    "clinician": {
        "triage_patient",
        "search_trials",
        "search_pubmed",
        "view_finops",
        "view_evals",
        "export_report",
    },
    "research_coordinator": {
        "triage_patient",
        "search_trials",
        "search_pubmed",
        "view_finops",
        "view_evals",
    },
    "auditor": {
        "search_trials",
        "view_finops",
        "view_evals",
    },
    "guest": {
        "search_trials",
    },
}


def has_permission(role: UserRole, permission: str) -> bool:
    """Return True if the supplied role is authorized for the requested permission."""
    return permission in ROLE_PERMISSIONS.get(role, set())


def permissions_for_role(role: UserRole) -> list[str]:
    return sorted(ROLE_PERMISSIONS.get(role, set()))
