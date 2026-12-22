"""Authentication and session refresh service. See ARCHITECTURE.md for security invariants."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable

from .store import InMemoryTokenStore
from .tokens import AccessRecord, RefreshRecord


class AuthError(Exception):
    pass


class AuthService:
    def __init__(
        self,
        store: InMemoryTokenStore,
        *,
        access_ttl: float = 300.0,
        refresh_ttl: float = 3600.0,
        max_session_lifetime: float = 86400.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.store = store
        self.access_ttl = access_ttl
        self.refresh_ttl = refresh_ttl
        self.max_session_lifetime = max_session_lifetime
        self._clock = clock

    def login(self, user_id: str, roles: list[str]) -> tuple[str, str]:
        if user_id in self.store.revoked_users:
            raise AuthError("user revoked")
        now = self._clock()
        max_exp = now + self.max_session_lifetime
        acc = f"acc_{uuid.uuid4().hex}"
        ref = f"ref_{uuid.uuid4().hex}"
        self.store.access_tokens[acc] = AccessRecord(
            token=acc,
            user_id=user_id,
            roles=roles,
            expires_at=now + self.access_ttl,
            max_session_expires_at=max_exp,
        )
        self.store.refresh_tokens[ref] = RefreshRecord(
            token=ref,
            user_id=user_id,
            roles=roles,
            expires_at=now + self.refresh_ttl,
            max_session_expires_at=max_exp,
        )
        return acc, ref

    def authenticate_access_token(self, access_token: str) -> dict[str, object]:
        rec = self.store.access_tokens.get(access_token)
        if rec is None or rec.revoked:
            raise AuthError("invalid access token")
        if self._clock() > rec.expires_at:
            raise AuthError("expired access token")
        return {"user_id": rec.user_id, "roles": rec.roles}

    def refresh_session(self, refresh_token: str) -> tuple[str, str]:
        rec = self.store.refresh_tokens.get(refresh_token)
        if rec is None or rec.revoked:
            raise AuthError("invalid refresh token")
        now = self._clock()
        if now > rec.expires_at:
            raise AuthError("expired refresh token")
        if rec.consumed:
            raise AuthError("refresh token already used")

        rec.consumed = True
        new_acc = f"acc_{uuid.uuid4().hex}"
        new_ref = f"ref_{uuid.uuid4().hex}"
        self.store.access_tokens[new_acc] = AccessRecord(
            token=new_acc,
            user_id=rec.user_id,
            roles=rec.roles,
            expires_at=now + self.access_ttl,
            max_session_expires_at=rec.max_session_expires_at,
        )
        self.store.refresh_tokens[new_ref] = RefreshRecord(
            token=new_ref,
            user_id=rec.user_id,
            roles=rec.roles,
            expires_at=now + self.refresh_ttl,
            max_session_expires_at=rec.max_session_expires_at,
        )
        return new_acc, new_ref
