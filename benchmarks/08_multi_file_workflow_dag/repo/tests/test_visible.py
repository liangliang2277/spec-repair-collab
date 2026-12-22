from dag import DAGNode, NodeStatus, execute_dag


def test_upstream_failure_vs_skip_and_all_done_cleanup():
    nodes = [
        DAGNode("cleanup", fn=lambda ctx: "cleaned", deps=("fail_branch", "skip_branch"), trigger_rule="all_done"),
        DAGNode("after_fail", fn=lambda ctx: 1, deps=("fail_branch",)),
        DAGNode("after_skip", fn=lambda ctx: 2, deps=("skip_branch",)),
        DAGNode("fail_branch", fn=lambda ctx: (_ for _ in ()).throw(RuntimeError("boom"))),
        DAGNode("skip_branch", fn=lambda ctx: "x", when=lambda ctx: False),
    ]
    res = execute_dag(nodes)
    assert res["fail_branch"].status == NodeStatus.FAILED
    assert res["after_fail"].status == NodeStatus.UPSTREAM_FAILED
    assert res["skip_branch"].status == NodeStatus.SKIPPED
    assert res["after_skip"].status == NodeStatus.SKIPPED
    assert res["cleanup"].status == NodeStatus.SUCCESS
    assert res["cleanup"].output == "cleaned"


def test_retries_and_backoff_cap():
    slept: list[float] = []
    calls = 0

    def flaky(_ctx):
        nonlocal calls
        calls += 1
        if calls < 3:
            raise ValueError("transient")
        return "ok"

    nodes = [DAGNode("job", fn=flaky, max_retries=3, base_delay=0.2, max_delay=0.3)]
    res = execute_dag(nodes, sleep_fn=slept.append)
    assert res["job"].status == NodeStatus.SUCCESS
    assert res["job"].attempts == 3
    assert slept == [0.2, 0.3]
