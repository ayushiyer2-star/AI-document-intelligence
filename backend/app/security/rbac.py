"""Role-based access control. Pure logic (no I/O) so it is unit-testable."""

from dataclasses import dataclass, field

_VIEWER = {"documents:read", "chat:use", "search:use", "comments:write", "analytics:read"}
_ANALYST = _VIEWER | {
    "documents:write",
    "extract:run",
    "workflows:read",
    "workflows:run",
    "approvals:request",
    "approvals:decide",
    "exports:read",
    "data:query",  # run read-only SQL on the admin-configured live-data connections
}
_ADMIN = _ANALYST | {
    "documents:delete",
    "workflows:manage",
    "eval:run",
    "audit:read",
    "integrations:manage",
    "apikeys:manage",
    "doctypes:manage",
}

ROLE_PERMISSIONS: dict[str, set[str]] = {"viewer": _VIEWER, "analyst": _ANALYST, "admin": _ADMIN}
ROLES = ("viewer", "analyst", "admin")


def permissions_for(roles: list[str] | set[str]) -> set[str]:
    perms: set[str] = set()
    for role in roles:
        perms |= ROLE_PERMISSIONS.get(role, set())
    return perms


@dataclass
class User:
    id: str
    username: str
    email: str | None = None
    roles: list[str] = field(default_factory=list)

    @property
    def permissions(self) -> set[str]:
        return permissions_for(self.roles)

    def can(self, permission: str) -> bool:
        return permission in self.permissions
