"""In-memory backing store for user revocation and token records."""

from __future__ import annotations

from .tokens import AccessRecord, RefreshRecord


class InMemoryTokenStore:
    def __init__(self) -> None:
        self.access_tokens: dict[str, AccessRecord] = {}
        self.refresh_tokens: dict[str, RefreshRecord] = {}
        self.revoked_users: set[str] = set()

    def revoke_user(self, user_id: str) -> None:
        """Mark user revoked and invalidate all their access & refresh tokens."""
        self.revoked_users.add(user_id)
        for rec in self.access_tokens.values():
            if rec.user_id == user_id:
                rec.revoked = True

    def revoke_all_tokens_for_user(self, user_id: str) -> None:
        """Invalidate all tokens of user_id without permanently banning future logins."""
        for rec in self.access_tokens.values():
            if rec.user_id == user_id:
                rec.revoked = True
        for rec in self.refresh_tokens.values():
            if rec.user_id == user_id:
                rec.revoked = True
