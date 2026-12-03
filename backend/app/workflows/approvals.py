"""Multi-step approval chains. Pure logic (no I/O) so it is unit-testable."""

from datetime import datetime

from app.security.rbac import ROLES


class ApprovalError(ValueError):
    pass


def parse_chain(chain: str | list[str]) -> list[str]:
    roles = [r.strip().lower() for r in (chain.split(",") if isinstance(chain, str) else chain) if r and r.strip()]
    bad = [r for r in roles if r not in ROLES]
    if not roles or bad:
        raise ApprovalError(f"Approval chain must list roles from {', '.join(ROLES)}" + (f"; unknown: {', '.join(bad)}" if bad else ""))
    if len(roles) > 5:
        raise ApprovalError("An approval chain can have at most 5 steps")
    return roles


def new_steps(chain: list[str]) -> list[dict]:
    return [
        {"role": role, "status": "pending" if i == 0 else "waiting", "decided_by": None, "decided_at": None, "comment": ""}
        for i, role in enumerate(chain)
    ]


def can_decide(status: str, steps: list[dict], current: int, user_roles: list[str]) -> bool:
    if status != "pending" or current >= len(steps):
        return False
    return steps[current]["role"] in user_roles or "admin" in user_roles


def apply_decision(steps: list[dict], current: int, decision: str, user: str, comment: str, now: datetime) -> tuple[list[dict], int, str]:
    """Returns (steps, current_step, overall_status)."""
    if decision not in ("approve", "reject"):
        raise ApprovalError("decision must be 'approve' or 'reject'")
    steps = [dict(s) for s in steps]
    step = steps[current]
    step.update(status="approved" if decision == "approve" else "rejected", decided_by=user, decided_at=now.isoformat(), comment=comment)
    if decision == "reject":
        for s in steps[current + 1:]:
            s["status"] = "skipped"
        return steps, current, "rejected"
    if current + 1 < len(steps):
        steps[current + 1]["status"] = "pending"
        return steps, current + 1, "pending"
    return steps, current, "approved"


def is_overdue(status: str, due_at: datetime | None, now: datetime) -> bool:
    return status == "pending" and due_at is not None and due_at < now
