"""Outbound URL validator and canonicalizer."""

from __future__ import annotations


def validate_outbound_url(url: str, allowed_hosts: set[str]) -> str:
    if not url.startswith(("http://", "https://")):
        raise ValueError("Only http and https are allowed")
    scheme, rest = url.split("://", 1)
    host_port, _, path = rest.partition("/")
    host = host_port.split(":")[0].lower()
    if host not in {h.lower() for h in allowed_hosts}:
        raise ValueError(f"Host not allowed: {host}")
    return f"{scheme}://{host_port}/{path}"
