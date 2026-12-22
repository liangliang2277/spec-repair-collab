"""Token data records. Validity interval is [issued_at, expires_at): expired when now >= expires_at."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class AccessRecord:
    token: str
    user_id: str
    roles: list[str]
    expires_at: float
    max_session_expires_at: float
    revoked: bool = False


@dataclass
class RefreshRecord:
    token: str
    user_id: str
    roles: list[str]
    expires_at: float
    max_session_expires_at: float
    consumed: bool = False
    revoked: bool = False
