import pytest

from auth import AuthError, AuthService, InMemoryTokenStore


def test_revoked_user_cannot_refresh():
    store = InMemoryTokenStore()
    svc = AuthService(store)
    _acc, ref = svc.login("u1", ["Admin"])
    store.revoke_user("u1")
    with pytest.raises(AuthError):
        svc.refresh_session(ref)
