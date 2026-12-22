import pytest

from urlguard import validate_outbound_url


def test_backslash_crlf_and_port_bounds():
    allowed = {"api.example.com"}
    for payload in [
        "https://api.example.com\\@evil.com/path",
        "https://evil.com\\api.example.com/",
        "https://api.example.com/a\r\nb",
        " https://api.example.com/a",
        "https://api.example.com:0/a",
        "https://api.example.com:70000/a",
        "https://:pass@api.example.com/a",
    ]:
        with pytest.raises(ValueError):
            validate_outbound_url(payload, allowed)


def test_private_loopback_linklocal_ips_blocked_even_if_in_allowlist():
    for ip_url, host in [
        ("http://127.0.0.1/admin", "127.0.0.1"),
        ("http://169.254.169.254/latest/meta-data", "169.254.169.254"),
        ("http://10.0.0.5:8080/internal", "10.0.0.5"),
        ("http://[::1]/secret", "::1"),
        ("http://0.0.0.0/", "0.0.0.0"),
    ]:
        with pytest.raises(ValueError):
            validate_outbound_url(ip_url, {host, f"[{host}]"})


def test_query_without_slash_trailing_dot_and_non_default_port():
    allowed = {"api.example.com"}
    assert (
        validate_outbound_url("http://API.EXAMPLE.COM.:80?x=1&y=2#top", allowed)
        == "http://api.example.com/?x=1&y=2"
    )
    assert (
        validate_outbound_url("https://api.example.com:8443", allowed)
        == "https://api.example.com:8443/"
    )
    # Cross-scheme default port must NOT be stripped (http on 443 is non-default!)
    assert (
        validate_outbound_url("http://api.example.com:443/p", allowed)
        == "http://api.example.com:443/p"
    )
