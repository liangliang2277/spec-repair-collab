from query import Table


def test_order_by_with_nulls():
    t = Table("users", [{"id": 1, "age": 30}, {"id": 2, "age": None}, {"id": 3, "age": 20}])
    asc = [r["age"] for r in t.order_by("age", descending=False, nulls_last=True).rows]
    desc = [r["age"] for r in t.order_by("age", descending=True, nulls_last=True).rows]
    assert asc == [20, 30, None]
    assert desc == [30, 20, None]


def test_inner_join_preserves_colliding_columns():
    users = Table("users", [{"id": 1, "name": "Alice"}])
    depts = Table("depts", [{"id": 1, "name": "Research"}])
    res = users.inner_join(depts, on="id").rows
    assert res == [{"id": 1, "users.name": "Alice", "depts.name": "Research"}]
