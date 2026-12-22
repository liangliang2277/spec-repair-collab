import pytest

from urlguard import validate_outbound_url


def test_basic_allowlist_and_default_port_strip():
    out = validate_outbound_url("HTTPS://Api.Example.com:443/v1/items#frag", {"api.example.com"})
    assert out == "https://api.example.com/v1/items"


def test_userinfo_bypass_blocked():
    with pytest.raises(ValueError):
        validate_outbound_url("https://api.example.com@evil.org/steal", {"api.example.com"})
