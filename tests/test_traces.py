"""M6: repeat detection (done_calls), --simulate-transient, --trace-out and the saved traces."""

import json
import os

import pytest

import config
from agents.base_agent import BaseAgent
from main import main
from models.base import DecisionModel
from tools import registry
from tools.errors import ToolError
from tools.mocks import MOCK_Tool, MOCK_REAL, MOCK_spy
from trace_file import TraceRecorder, structure, summarize

ROOT = config.PROJECT_ROOT
TRACES = ROOT / "docs" / "traces"
ANALYZE = {"kind": "tool", "name": "analyze_code", "args": {"file_path": "samples/login.py"}}
FINAL = {"kind": "final", "text": "done"}


class PlanModel(DecisionModel):
    """Plays a fixed list of actions."""

    def __init__(self, *actions):
        self.actions = list(actions)

    def decide(self, state):
        return self.actions.pop(0)


def run_agent(*actions, max_steps=4):
    return BaseAgent("pen_tester", PlanModel(*actions), max_steps=max_steps).run({"observations": []})


# ---------- repeat detection (lesson 4) ----------

def test_the_same_successful_call_again_is_loop_detected(monkeypatch):
    spy = MOCK_spy(registry.FUNCTIONS["analyze_code"])
    monkeypatch.setitem(registry.FUNCTIONS, "analyze_code", spy)

    run = run_agent(ANALYZE, ANALYZE, FINAL)

    assert run["status"] == "loop_detected"
    assert len(spy.calls) == 1  # the repeat never reached the tool
    assert run["trace"][1]["decision"] == "rejected: loop_detected"
    assert "observation" not in run["trace"][1]


def test_the_argument_order_does_not_hide_a_repeat():
    diff_a = {"kind": "tool", "name": "read_snippet",
              "args": {"file_path": "samples/login.py", "start_line": 1, "end_line": 3}}
    diff_b = {"kind": "tool", "name": "read_snippet",
              "args": {"end_line": 3, "start_line": 1, "file_path": "samples/login.py"}}

    run = BaseAgent("developer", PlanModel(diff_a, diff_b, FINAL)).run({"observations": []})

    assert run["status"] == "loop_detected"


def test_the_same_tool_with_other_arguments_is_not_a_repeat():
    other = {"kind": "tool", "name": "analyze_code", "args": {"file_path": "samples/clean.py"}}

    assert run_agent(ANALYZE, other, FINAL)["status"] == "final"


def test_a_failed_call_may_be_asked_again(monkeypatch):
    # Only a call that succeeded is "done". A failed call may be tried again by the model.
    monkeypatch.setitem(registry.FUNCTIONS, "analyze_code",
                        MOCK_Tool(ToolError("file_not_found"), MOCK_REAL, real=registry.FUNCTIONS["analyze_code"]))

    run = run_agent(ANALYZE, ANALYZE, FINAL)

    assert run["status"] == "final"
    assert [entry["observation"]["ok"] for entry in run["trace"][:2]] == [False, True]


def test_the_budget_is_checked_before_the_repeat(monkeypatch):
    # The first call takes two attempts, so both steps are used; the repeat is never even decided.
    monkeypatch.setitem(registry.FUNCTIONS, "analyze_code",
                        MOCK_Tool(ToolError("timeout"), MOCK_REAL, real=registry.FUNCTIONS["analyze_code"]))

    run = run_agent(ANALYZE, ANALYZE, max_steps=2)

    assert run["status"] == "budget_exhausted"
    assert len(run["trace"]) == 1


def test_the_repeat_is_checked_before_the_permission(monkeypatch):
    calls = []
    real_execute = registry.execute
    monkeypatch.setattr("agents.base_agent.execute", lambda *args: calls.append(args) or real_execute(*args))

    run_agent(ANALYZE, ANALYZE)

    assert len(calls) == 1  # the registry (permission, input, run) saw only the first request


def test_on_end_gets_the_stop_status():
    ended = []
    agent = BaseAgent("pen_tester", PlanModel(ANALYZE, ANALYZE))
    agent.on_end = lambda *args: ended.append(args)

    agent.run({"observations": []})

    assert ended == [("pen_tester", None, "loop_detected")]


# ---------- --simulate-transient (MOCK) ----------

@pytest.mark.parametrize("spec", ["run_bandit", "run_bandit:0", "run_bandit:x", "apply:1", "MOCK_Tool:1", "nope:1"])
def test_a_bad_simulate_transient_is_refused(spec):
    with pytest.raises(SystemExit) as stopped:
        main(["review", "samples/login.py", "--simulate-transient", spec])

    assert stopped.value.code == 2


def test_simulate_transient_puts_the_real_tool_back(capsys, tmp_path):
    real = registry.FUNCTIONS["run_bandit"]

    main(["review", "samples/clean.py", "--simulate-transient", "run_bandit:1",
          "--trace-out", str(tmp_path / "t.json")])

    assert registry.FUNCTIONS["run_bandit"] is real
    assert "MOCK: run_bandit fails" in capsys.readouterr().err


# ---------- --trace-out ----------

def write_trace(tmp_path, *flags):
    path = tmp_path / "trace.json"
    main(["review", "samples/login.py", "--model", "scripted", "--trace-out", str(path), *flags])
    return path.read_text(encoding="utf-8"), json.loads(path.read_text(encoding="utf-8"))


def test_every_trace_line_has_the_run_id(capsys, tmp_path):
    _, trace = write_trace(tmp_path)

    assert trace["model"] == "scripted" and trace["simulate_transient"] is None
    assert trace["lines"] and all(line["run_id"] == trace["run_id"] for line in trace["lines"])
    # The report file of the same run carries the same run_id.
    assert json.loads(capsys.readouterr().out)["run_id"] == trace["run_id"]


def test_the_trace_has_every_part_of_a_tool_step(capsys, tmp_path):
    _, trace = write_trace(tmp_path)

    steps = [line for line in trace["lines"] if line["kind"] == "step" and line["action"] == "tool"]
    assert steps
    for line in steps:
        assert {"agent", "step", "tool", "args", "attempts", "decision", "latency_ms", "result"} <= set(line)
        assert all({"attempt", "latency_ms"} <= set(a) for a in line["attempts"])
    ends = [line for line in trace["lines"] if line["kind"] == "end"]
    assert [line["agent"] for line in ends] == ["pen_tester", "developer", "tester", "developer", "tester",
                                                "developer", "tester"]
    assert {line["status"] for line in ends} == {"final"}
    assert trace["lines"][-1]["kind"] == "report"


def test_the_trace_has_no_keys_and_no_paths_outside_the_project(capsys, tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-for-tests-123")

    text, _ = write_trace(tmp_path)

    plain = text.replace("\\\\", "\\")  # JSON writes a backslash as two
    assert "fake-key-for-tests-123" not in plain
    for outside in (str(ROOT), ROOT.as_posix(), str(tmp_path), os.path.expanduser("~")):
        assert outside not in plain


def test_a_result_summary_keeps_only_short_values():
    observation = {"ok": True, "findings": [1, 2, 3], "snippet": "1: x\n2: y", "works": "passed",
                   "output": "a long pytest output " * 10}

    assert summarize(observation) == {"ok": True, "findings": 3, "works": "passed"}


def test_a_rejected_call_shows_no_arguments(tmp_path):
    recorder = TraceRecorder("0123abcd", "scripted")
    entry = {"step": 1, "action": {"kind": "tool", "name": "analyze_code", "args": {"file_path": "/etc/passwd"}},
             "attempts": [], "decision": "rejected: path_outside_project",
             "observation": {"ok": False, "error": "path_outside_project", "retryable": False}}

    recorder.step("pen_tester", None, entry)
    recorder.write(tmp_path / "t.json")

    assert "/etc/passwd" not in (tmp_path / "t.json").read_text(encoding="utf-8")


def test_a_refused_question_shows_its_decision_and_other_steps_have_none():
    recorder = TraceRecorder("0123abcd", "scripted")
    action = {"kind": "clarify", "text": "Please provide the Bandit scan results."}
    observation = {"ok": False, "error": "question_refused", "message": "Call run_bandit now."}

    recorder.step("pen_tester", None, {"step": 1, "action": action, "decision": "rejected: question_refused",
                                       "observation": observation})
    recorder.step("pen_tester", None, {"step": 2, "action": action})

    refused, passed_on = recorder.lines
    assert (refused["action"], refused["decision"]) == ("clarify", "rejected: question_refused")
    assert refused["result"] == action["text"]
    assert "decision" not in passed_on


# ---------- the saved traces in docs/traces/ cannot drift from the code ----------

@pytest.mark.parametrize("name, flags", [
    ("normal_run.json", []),
    ("transient_failure_run.json", ["--simulate-transient", "run_bandit:1"]),
    ("single_agent_run.json", ["--team", "single"]),
])
def test_the_saved_trace_matches_a_new_run(capsys, tmp_path, name, flags):
    _, new = write_trace(tmp_path, *flags)
    saved = json.loads((TRACES / name).read_text(encoding="utf-8"))

    assert structure(new) == structure(saved)


def test_the_transient_trace_shows_the_retry_and_the_run_goes_on():
    trace = json.loads((TRACES / "transient_failure_run.json").read_text(encoding="utf-8"))

    bandit = next(line for line in trace["lines"] if line.get("tool") == "run_bandit")
    assert [a.get("error", "ok") for a in bandit["attempts"]] == ["timeout", "ok"]
    assert bandit["decision"] == "executed"
    assert trace["lines"][-1] == {**trace["lines"][-1], "kind": "report", "status": "complete"}
