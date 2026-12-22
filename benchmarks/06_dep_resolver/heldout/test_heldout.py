import pytest

from resolver import ConflictError, CycleError, ResolutionError, resolve


def test_self_cycle_and_missing_package():
    with pytest.raises(CycleError):
        resolve({"a": {"1.0": {"a": "1.0"}}}, {"a": "1.0"})
    with pytest.raises(ResolutionError):
        resolve({"a": {"1.0": {"missing": "1.0"}}}, {"a": "1.0"})


def test_root_conflict_with_transitive_dep():
    pkgs = {
        "a": {"1.0": {"b": "2.0"}},
        "b": {"1.0": {}, "2.0": {}},
    }
    with pytest.raises(ConflictError):
        resolve(pkgs, {"a": "1.0", "b": "1.0"})


def test_diamond_consistent_and_lex_tiebreak():
    pkgs = {
        "app": {"1.0": {"m": "1.0", "b": "1.0"}},
        "m": {"1.0": {"core": "1.0"}},
        "b": {"1.0": {"core": "1.0", "alpha": "1.0"}},
        "core": {"1.0": {}},
        "alpha": {"1.0": {}},
    }
    assert resolve(pkgs, {"app": "1.0"}) == [
        ("alpha", "1.0"),
        ("core", "1.0"),
        ("b", "1.0"),
        ("m", "1.0"),
        ("app", "1.0"),
    ]
