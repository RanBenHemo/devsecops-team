"""scripts/milestone2_demo.py (the notebook's milestone 2 demos) and the agent subgraph drawing."""

import sys

import config

sys.path.insert(0, str(config.PROJECT_ROOT / "scripts"))
import draw_graph  # noqa: E402
import milestone2_demo  # noqa: E402


def test_review_demo_prints_the_node_log(capsys):
    state = milestone2_demo.review_demo()
    out = capsys.readouterr().out

    assert state["final_report"]["status"] == "complete"
    assert "scan" in out and "3 real finding(s)" in out and "report: complete" in out
    assert f"{len(state['node_log'])} node runs" in out
    for entry in state["node_log"]:
        assert entry["summary"] in out


def test_ask_user_demo_stops_then_resumes_on_the_same_thread(capsys):
    paused, final = milestone2_demo.ask_user_demo()
    out = capsys.readouterr().out

    assert paused["__interrupt__"][0].value["question"].startswith("No file was given.")
    assert "the graph waits before: ('ask_user',)" in out
    assert "tools run so far: none" in out
    assert final["run_id"] == paused["run_id"]
    assert final["final_report"]["status"] == "complete"
    assert final["node_log"][0]["node"] == "ask_user"


def test_two_conversations_demo_keeps_the_runs_apart(capsys):
    state_a, state_b = milestone2_demo.two_conversations_demo()
    out = capsys.readouterr().out

    assert state_a["run_id"] != state_b["run_id"]
    assert {card["file"] for card in state_a["cards"]} == {"samples/login.py"}
    assert {card["file"] for card in state_b["cards"]} == {"samples/injection.py"}
    assert "A still waits before: ('ask_user',)" in out


def test_paths_demo_prints_the_four_saved_paths(capsys):
    results = milestone2_demo.paths_demo()
    out = capsys.readouterr().out

    assert list(results) == ["success", "missing_info", "transient", "budget"]
    for path, (nodes, report) in results.items():
        assert nodes[-1] == "report"
        assert f"{path}: {' -> '.join(nodes)}" in out
    assert results["missing_info"][0][:3] == ["__interrupt__", "ask_user", "scan"]
    assert results["success"][1]["status"] == "complete"
    assert results["budget"][0] == ["scan", "report"]
    assert results["budget"][1]["status"] == "error"
    assert results["budget"][1]["stop_reason"] == "pen_tester: budget_exhausted"
    assert "(None)" not in out


def test_the_agent_subgraph_drawing_has_every_node():
    text = draw_graph.agent_graph().draw_mermaid()

    for node in ("decide", "execute", "finish", "ask_human", "invalid", "stop_loop", "stop_budget"):
        assert f"{node}({node})" in text
