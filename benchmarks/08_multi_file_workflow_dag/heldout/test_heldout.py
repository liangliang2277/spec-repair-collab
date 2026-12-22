import pytest

from dag import (
    DAGNode,
    DAGValidationError,
    NodeStatus,
    compute_backoff_delays,
    execute_dag,
    validate_and_order,
)


def test_validation_duplicate_cycle_and_trigger_rule():
    with pytest.raises(DAGValidationError):
        validate_and_order([DAGNode("a", fn=lambda c: 1), DAGNode("a", fn=lambda c: 2)])
    with pytest.raises(DAGValidationError):
        validate_and_order([DAGNode("a", fn=lambda c: 1, deps=("b",)), DAGNode("b", fn=lambda c: 2, deps=("a",))])
    with pytest.raises(DAGValidationError):
        validate_and_order([DAGNode("a", fn=lambda c: 1, trigger_rule="invalid_rule")])
    with pytest.raises(ValueError):
        compute_backoff_delays(-1, 0.1, 1.0)
    with pytest.raises(ValueError):
        compute_backoff_delays(2, 2.0, 1.0)


def test_deep_context_isolation_and_upstream_filtering():
    init = {"config": {"items": [1, 2]}}

    def producer(ctx):
        ctx["config"]["items"].append(999)
        return {"payload": [10]}

    def mutating_branch(ctx):
        ctx["upstream"]["prod"]["payload"].append(888)
        return "mutated"

    def reader_branch(ctx):
        return (list(ctx["config"]["items"]), list(ctx["upstream"]["prod"]["payload"]))

    nodes = [
        DAGNode("z_reader", fn=reader_branch, deps=("prod", "a_mutator")),
        DAGNode("a_mutator", fn=mutating_branch, deps=("prod",)),
        DAGNode("prod", fn=producer),
    ]
    res = execute_dag(nodes, initial_context=init)
    assert init == {"config": {"items": [1, 2]}}
    assert res["z_reader"].output == ([1, 2], [10])


def test_failure_takes_precedence_over_skip_and_all_done_omits_failed_upstream():
    nodes = [
        DAGNode("f", fn=lambda c: (_ for _ in ()).throw(RuntimeError("err"))),
        DAGNode("s", fn=lambda c: 1, when=lambda c: False),
        DAGNode("join_default", fn=lambda c: 1, deps=("s", "f")),
        DAGNode("join_done", fn=lambda c: sorted(c["upstream"].keys()), deps=("s", "f"), trigger_rule="all_done"),
    ]
    res = execute_dag(nodes)
    assert res["join_default"].status == NodeStatus.UPSTREAM_FAILED
    assert res["join_default"].attempts == 0
    assert res["join_done"].status == NodeStatus.SUCCESS
    assert res["join_done"].output == []
