from query import Table


def test_order_by_nulls_first():
    t = Table("items", [{"v": 10}, {"v": None}, {"v": 5}])
    asc = [r["v"] for r in t.order_by("v", descending=False, nulls_last=False).rows]
    desc = [r["v"] for r in t.order_by("v", descending=True, nulls_last=False).rows]
    assert asc == [None, 5, 10]
    assert desc == [None, 10, 5]


def test_group_by_count_includes_none():
    t = Table("logs", [{"tag": "a"}, {"tag": None}, {"tag": "a"}, {"tag": None}])
    assert t.group_by_count("tag") == {"a": 2, None: 2}


def test_inner_join_does_not_match_null_keys():
    a = Table("a", [{"k": None, "x": 1}, {"k": 2, "x": 2}])
    b = Table("b", [{"k": None, "y": 10}, {"k": 2, "y": 20}])
    res = a.inner_join(b, on="k").rows
    assert res == [{"k": 2, "x": 2, "y": 20}]
