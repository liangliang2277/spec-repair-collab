import pytest

from cfgloader import ConfigCycleError, ConfigError, load_config


def test_tombstone_delete_and_immutability():
    b = {"a": {"keep": [1, 2], "drop": 99}, "top_drop": 1}
    o = {"a": {"drop": "__DELETE__"}, "top_drop": "__DELETE__", "extra": "__DELETE__"}
    cfg = load_config([b, o])
    assert cfg == {"a": {"keep": [1, 2]}}
    cfg["a"]["keep"].append(3)
    assert b["a"]["keep"] == [1, 2]


def test_transitive_type_preserving_list_and_escape_interpolation():
    layer = {
        "defaults": {"port": 8080, "flags": [True, False]},
        "alias_port": "${defaults.port}",
        "final_port": "${alias_port}",
        "flags_copy": "${defaults.flags}",
        "url": "http://${ENV:APP_HOST:-127.0.0.1}:${final_port}",
        "empty_env": "${ENV:EMPTY_VAR:-fallback}",
        "literal": "cost is $${not.a.var}",
        "items": ["p=${final_port}", "${defaults.port}"],
    }
    cfg = load_config([layer], env={"EMPTY_VAR": ""})
    assert cfg["final_port"] == 8080 and isinstance(cfg["final_port"], int)
    assert cfg["flags_copy"] == [True, False]
    assert cfg["url"] == "http://127.0.0.1:8080"
    assert cfg["empty_env"] == ""
    assert cfg["literal"] == "cost is ${not.a.var}"
    assert cfg["items"] == ["p=8080", 8080]


def test_cycle_and_error_handling():
    with pytest.raises(ValueError):
        load_config([])
    with pytest.raises(ConfigCycleError):
        load_config([{"a": "${b}", "b": "${a}"}])
    with pytest.raises(ConfigError):
        load_config([{"x": "${ENV:MISSING_NO_DEFAULT}"}])
