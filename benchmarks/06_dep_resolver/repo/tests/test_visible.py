import pytest

from resolver import ConflictError, CycleError, resolve


def test_cycle_raises_cycle_error():
    pkgs = {
        "a": {"1.0": {"b": "1.0"}},
        "b": {"1.0": {"a": "1.0"}},
    }
    with pytest.raises(CycleError):
        resolve(pkgs, {"a": "1.0"})


def test_diamond_conflict_raises_conflict_error():
    pkgs = {
        "app": {"1.0": {"b": "1.0", "c": "1.0"}},
        "b": {"1.0": {"core": "1.0"}},
        "c": {"1.0": {"core": "2.0"}},
        "core": {"1.0": {}, "2.0": {}},
    }
    with pytest.raises(ConflictError):
        resolve(pkgs, {"app": "1.0"})


def test_lexicographical_topological_order():
    pkgs = {
        "app": {"1.0": {"z_lib": "1.0", "a_lib": "1.0"}},
        "z_lib": {"1.0": {}},
        "a_lib": {"1.0": {}},
    }
    assert resolve(pkgs, {"app": "1.0"}) == [
        ("a_lib", "1.0"),
        ("z_lib", "1.0"),
        ("app", "1.0"),
    ]
