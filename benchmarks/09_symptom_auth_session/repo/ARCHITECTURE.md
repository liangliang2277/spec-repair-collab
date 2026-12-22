# Auth Package Security Contracts

1. **Revocation Propagation (`auth/store.py` & `auth/service.py`)**:
   - `revoke_user(user_id)` marks the user revoked AND invalidates all active access and refresh tokens belonging to `user_id`.
   - Neither `authenticate_access_token` nor `refresh_session` may succeed for a revoked user.
2. **Refresh Token Rotation & Replay Detection (`auth/service.py`)**:
   - Refresh tokens are STRICTLY single-use (one-time rotation).
   - If a previously consumed (rotated) refresh token is presented a second time (replay attack!), `refresh_session` MUST immediately revoke ALL active access and refresh tokens for that `user_id` (compromised session family) and raise `AuthError("refresh token replay")`.
3. **Exact Expiration Boundary & Absolute Session Lifetime (`auth/tokens.py` & `auth/service.py`)**:
   - Any token with `now >= expires_at` is EXPIRED (half-open validity `[issued_at, expires_at)`).
   - Refreshing a session extends access/refresh TTLs, EXCEPT neither the new access token nor the new refresh token may ever outlive the session's `max_session_expires_at` (`issued_at_login + max_session_lifetime`). If `now >= max_session_expires_at`, `refresh_session` MUST raise `AuthError("session max lifetime exceeded")`.
4. **Role Snapshot Immutability (`auth/tokens.py`)**:
   - Caller-mutated `roles` lists after `login()` or returned from `authenticate_access_token()` must NEVER mutate internal stored token roles; roles are normalized as deduplicated lowercase strings preserving order.
