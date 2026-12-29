"""scripts/milestone2_demo.py (the notebook's demos) and the agent subgraph drawing."""

import json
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


def test_rag_demo_prints_one_short_row_per_card(capsys):
    state = milestone2_demo.rag_demo()
    title, *rows, seconds = capsys.readouterr().out.splitlines()

    assert "samples/login.py" in title and "--rag" in title and seconds.startswith("  time: ")
    assert [row.strip() for row in rows] == [
        "F1 ready full cwe-798/fix", "F2 ready full cwe-89/fix", "F3 ready full cwe-78/fix"]
    assert state["final_report"]["status"] == "complete"


def test_rag_demo_leaves_review_demo_without_notes(capsys):
    milestone2_demo.rag_demo()
    capsys.readouterr()

    state = milestone2_demo.review_demo()

    assert "notes" not in state and not any("notes" in card for card in state["cards"])
    out = capsys.readouterr().out
    assert "cwe-" not in out and "report: complete | file: samples/login.py | cards: F1 ready, F2 ready, F3 ready" in out


def test_the_notebook_has_the_notes_section_after_section_5_and_the_new_tag():
    path = config.PROJECT_ROOT / "colab" / "devsecops_final.ipynb"
    cells = json.loads(path.read_text(encoding="utf-8"))["cells"]
    sources = ["".join(cell["source"]) for cell in cells]
    titles = {line[len("## "):].split(".")[0]: number for number, source in enumerate(sources)
              for line in source.splitlines() if line.startswith("## ")}

    assert list(titles) == ["1", "2", "3", "4", "5", "5ב", "6", "7", "8", "9", "10"]
    assert "## 5ב. פתקים ורמות הוכחה · חי, אם נשאר זמן" in sources[titles["5ב"]]
    assert cells[titles["5ב"] + 1]["cell_type"] == "code"
    assert 'rag_demo("samples/login.py")' in sources[titles["5ב"] + 1]
    assert [line for source in sources for line in source.splitlines() if line.startswith("REF = ")] == [
        'REF = "presentation-2"']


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


def test_paths_demo_shows_the_retry_of_the_transient_path(capsys):
    milestone2_demo.paths_demo()
    lines = capsys.readouterr().out.splitlines()

    after = {path: lines[number + 1] for path in milestone2_demo.PATHS
             for number, line in enumerate(lines) if line.startswith(f"{path}: ")}
    assert after["transient"] == "  run_bandit attempts: 1: timeout, 2: ok"
    assert after["success"] == after["missing_info"] == "  run_bandit attempts: 1: ok"
    assert after["budget"] == "  run_bandit attempts: it did not run"


def test_the_live_demos_print_their_seconds(capsys):
    milestone2_demo.review_demo()
    assert "  time: " in capsys.readouterr().out
    milestone2_demo.ask_user_demo()
    assert "  time: " in capsys.readouterr().out


def save_run(folder, name, matched, state="COMPLETE", **header):
    """A small hand-made result file, with only the fields that the table reads."""
    totals = {"cases_total": 13, "cases_matched": matched, "target_met": matched >= 12,
              "TP": 11, "FN": 2, "TN": 6, "FP": 0, "requests": {"pen_tester": 30, "tester": 12}, "seconds": 100.4}
    saved = {"state": state, "started": "2026-12-22T17:25:53+02:00", "runs": [{"totals": totals}], **header}
    (folder / name).write_text(json.dumps(saved), encoding="utf-8")


def test_evaluation_demo_has_one_row_per_finished_run(tmp_path, capsys):
    save_run(tmp_path, "results-llm-team-20261225-232921.json", 13, days=[{"commit": "aaa1111"}])
    save_run(tmp_path, "results-llm-team-20261227-123050.json", 11, days=[{"commit": "bbb2222"}, {"commit": "ccc3333"}])
    save_run(tmp_path, "results-llm-single-20270101-000000.json", 12, days=[{"commit": "ddd4444"}])
    save_run(tmp_path, "results-scripted-team-20261222-032412.json", 11)

    rows = milestone2_demo.evaluation_demo(tmp_path)
    out = capsys.readouterr().out
    lines = {line[:9].strip(): line for line in out.splitlines()}

    assert [(row["run"], row["fix"]) for row in rows] == [
        ("team 1", "before the fix"), ("team 2", "after the fix"), ("single 1", "not labelled")]
    assert " 13/13 met " in lines["team 1"] and " 42 " in lines["team 1"]
    assert " 11/13 NOT met " in lines["team 2"] and "bbb2222, ccc3333" in lines["team 2"]
    assert out.splitlines()[-1] == milestone2_demo.EVALUATION_NOTE


def test_evaluation_demo_shows_the_label_of_a_run_after_both_fixes(tmp_path, monkeypatch, capsys):
    before, both = "results-llm-team-20261225-232921.json", "results-llm-team-20270101-000000.json"
    save_run(tmp_path, before, 13)
    save_run(tmp_path, both, 12)
    monkeypatch.setitem(milestone2_demo.FIX_LABELS, both, milestone2_demo.AFTER_BOTH)

    rows = milestone2_demo.evaluation_demo(tmp_path)
    header, first, second = capsys.readouterr().out.splitlines()[1:4]

    assert [row["fix"] for row in rows] == ["before the fix", "after both fixes"]
    # The longest label still fits its column: the numbers stay under their titles.
    assert first.index("13/13") == second.index("12/13") == header.index("cases")


def test_evaluation_demo_skips_an_unfinished_run(tmp_path, capsys):
    save_run(tmp_path, "results-llm-single-20270102-000000.json", 6, state="INCOMPLETE")

    assert milestone2_demo.evaluation_demo(tmp_path) == []
    out = capsys.readouterr().out
    assert "the run is not finished: results-llm-single-20270102-000000.json" in out
    assert "6/13" not in out


def test_evaluation_demo_reads_an_older_file_without_days(tmp_path, capsys):
    save_run(tmp_path, "results-llm-team-20261222-172553.json", 11)

    [row] = milestone2_demo.evaluation_demo(tmp_path)
    assert row["commit"] == "-"
    assert " 11/13 NOT met " in capsys.readouterr().out


def test_the_evaluation_note_is_true_for_the_saved_runs_4_and_5():
    for name, label in (("results-llm-team-20261225-232921.json", "before the fix"),
                        ("results-llm-team-20261227-123050.json", "after the fix")):
        saved = json.loads((config.PROJECT_ROOT / "eval" / name).read_text(encoding="utf-8"))
        assert saved["state"] == "COMPLETE"
        assert saved["runs"][0]["totals"]["cases_matched"] == saved["runs"][0]["totals"]["cases_total"] == 13
        assert milestone2_demo.FIX_LABELS[name] == label


def test_the_evaluation_note_is_true_for_the_saved_run_6():
    name = "results-llm-team-20261228-214702.json"
    saved = json.loads((config.PROJECT_ROOT / "eval" / name).read_text(encoding="utf-8"))

    assert saved["state"] == "COMPLETE" and saved["runs"][0]["totals"]["cases_matched"] == 13
    assert milestone2_demo.FIX_LABELS[name] == "after both fixes"


def test_the_agent_subgraph_drawing_has_every_node():
    text = draw_graph.agent_graph().draw_mermaid()

    for node in ("decide", "execute", "finish", "ask_human", "invalid", "stop_loop", "stop_budget"):
        assert f"{node}({node})" in text
