"""Central least-privilege permission matrix.

Authorization is always enforced server-side. UI hiding is usability only.
Deny by default: an unknown role or permission returns False.
"""

from __future__ import annotations

from ..models import User

ROLES = ("employee", "admin", "hr_admin", "ceo")

PERMISSIONS: dict[str, set[str]] = {
    "employee": {
        "chat.ask",
        "chat.own_history",
        "conversations.own",
        "documents.view_authorized",
        "traces.view_own",
        "feedback.own",
    },
    "admin": {
        "chat.ask",
        "chat.own_history",
        "conversations.own",
        "documents.view_authorized",
        "traces.view_own",
        "traces.view_operational",
        "feedback.own",
        "users.manage",
        "users.view",
        "users.create",
        "settings.manage",
        "audit.view",
    },
    "hr_admin": {
        "chat.ask",
        "chat.own_history",
        "conversations.own",
        "documents.view_authorized",
        "documents.manage",
        "escalations.view",
        "escalations.manage",
        "users.view",
        "users.create",
        "traces.view_own",
        "traces.view_permitted",
        "feedback.own",
    },
    # CEO is intentionally read-only and aggregate-only. No individual
    # conversation, trace, case or restricted document access.
    "ceo": {
        "executive.view",
    },
}

ROLE_LABELS = {
    "employee": "Employee",
    "admin": "Admin",
    "hr_admin": "HR Admin",
    "ceo": "CEO",
}


def permissions_for(user: User | None) -> set[str]:
    if user is None or not user.is_active:
        return set()
    return PERMISSIONS.get(user.role, set())


def has_permission(user: User | None, permission: str) -> bool:
    return permission in permissions_for(user)


def is_sensitive_trace(trace) -> bool:
    """Escalated traces can contain private HR case content."""
    return bool(getattr(trace, "escalation_id", None)) or getattr(trace, "decision", "") == "escalate"


def can_view_trace(user: User, trace) -> bool:
    """Owner-scoped by default; HR may audit; admin only operational data."""
    if user.role == "employee":
        return trace.user_id == user.id
    if user.role == "hr_admin":
        return True
    if user.role == "admin":
        if trace.user_id == user.id:
            return True
        same_scope = trace.user_region == user.region and trace.department == user.department
        # Admins get operational visibility only, never private escalated cases.
        return same_scope and not is_sensitive_trace(trace)
    return False


def can_list_all_documents(user: User) -> bool:
    return user.role == "hr_admin"


def can_view_escalations(user: User) -> bool:
    return user.role == "hr_admin"


def can_manage_escalations(user: User) -> bool:
    return user.role == "hr_admin"
