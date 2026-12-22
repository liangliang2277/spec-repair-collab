from cfgloader import load_config


def test_nested_dict_deep_merge():
    base = {"db": {"host": "localhost", "port": 5432}}
    prod = {"db": {"host": "db.internal"}}
    cfg = load_config([base, prod])
    assert cfg["db"] == {"host": "db.internal", "port": 5432}
