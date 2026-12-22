import pytest

from auth import AuthError, AuthService, InMemoryTokenStore


class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_replay_detection_revokes_entire_user_session_family():
    clk = FakeClock(0.0)
    store = InMemoryTokenStore()
    svc = AuthService(store, clock=clk)
    acc1, ref1 = svc.login("u1", ["Reader"])
    acc2, ref2 = svc.refresh_session(ref1)
    # Replaying ref1 must revoke acc2 and ref2!
    with pytest.raises(AuthError):
        svc.refresh_session(ref1)
    with pytest.raises(AuthError):
        svc.authenticate_access_token(acc2)
    with pytest.raises(AuthError):
        svc.refresh_session(ref2)


def test_exact_boundary_expiration_and_max_session_lifetime_clamp():
    clk = FakeClock(100.0)
    store = InMemoryTokenStore()
    svc = AuthService(store, access_ttl=50.0, refresh_ttl=200.0, max_session_lifetime=120.0, clock=clk)
    acc, ref = svc.login("u1", ["user"])
    # Initial login itself must clamp expires_at to max_session_expires_at (100 + 120 = 220)!
    clk.now = 150.0  # exact boundary for access_ttl=50 -> expired!
    with pytest.raises(AuthError):
        svc.authenticate_access_token(acc)

    clk.now = 200.0  # 20s left until max_session_expires_at=220
    acc2, ref2 = svc.refresh_session(ref)
    clk.now = 219.0
    assert svc.authenticate_access_token(acc2)["user_id"] == "u1"
    clk.now = 220.0  # hit max_session_expires_at boundary -> both access and refresh expired!
    with pytest.raises(AuthError):
        svc.authenticate_access_token(acc2)
    with pytest.raises(AuthError):
        svc.refresh_session(ref2)


def test_role_normalization_and_defensive_copy():
    store = InMemoryTokenStore()
    svc = AuthService(store)
    raw_roles = ["Admin", "editor", "ADMIN"]
    acc, _ref = svc.login("u1", raw_roles)
    raw_roles.append("superuser")
    info = svc.authenticate_access_token(acc)
    assert info["roles"] == ["admin", "editor"]
    info["roles"].append("hacked")
    assert svc.authenticate_access_token(acc)["roles"] == ["admin", "editor"]
