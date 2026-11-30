"""M2: temporary tool errors are retried a limited number of times, permanent ones never (lesson 4).

The tools here are replaced in registry.FUNCTIONS by small fakes, so no real tool runs.
"""

import hashlib
import json
import os

import pytest

import config
from agents.base_agent import BaseAgent
from agents.pen_tester import PenTester
from main import main
from models.base import DecisionModel
from models.scripted import ScriptedPenTesterModel
from tools import apply_fixes, registry
from tools.contracts import CONTRACTS
from tools.errors import ERRORS, ToolError, failure
from tools.registry import execute

ROOT = config.PROJECT_ROOT
LOGIN = ROOT / "samples" / "login.py"
ANALYZE = {"kind": "tool", "name": "analyze_code", "args": {"file_path": "samples/login.py"}}
OK = {"ok": True, "findings": []}


class FlakyTool:
    """A fake tool: raises or returns the given outcomes in order, then the last one again."""

    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), 0

    def __call__(self, **args):
        outcome = self.outcomes[min(self.calls, len(self.outcomes) - 1)]
        self.calls += 1
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture
def waits(monkeypatch):
    """The waits between attempts, recorded instead of slept."""
    recorded = []
    monkeypatch.setattr(registry, "sleep", recorded.append)
    return recorded


def run_analyze(monkeypatch, tool, agent="pen_tester", max_attempts=None):
    monkeypatch.setitem(registry.FUNCTIONS, "analyze_code", tool)
    attempts = []
    result = execute(agent, ANALYZE, ROOT, max_attempts, attempts)
    return result, attempts


# ---------- the error table ----------

def test_only_timeout_and_temporarily_unavailable_are_retryable():
    assert {code for code, (retryable, message) in ERRORS.items() if retryable} == {
        "timeout", "temporarily_unavailable"}


def test_every_message_is_short_and_has_no_path():
    for code, (retryable, message) in ERRORS.items():
        assert message and len(message) < 120 and "/" not in message and "\\" not in message, code


def test_a_failure_has_the_five_fields_and_matches_the_error_schema():
    result = failure("timeout", 3)

    assert result == {"ok": False, "error": "timeout", "message": ERRORS["timeout"][1],
                      "retryable": True, "attempts": 3}
    CONTRACTS["analyze_code"].check_output(result)
    assert json.loads(json.dumps(result)) == result


def test_tool_error_takes_retryable_from_the_table_unless_given():
    assert ToolError("timeout").retryable is True
    assert ToolError("file_not_found").retryable is False
    assert ToolError("timeout", retryable=False).retryable is False


def test_every_tool_allows_max_attempts():
    assert config.MAX_ATTEMPTS == 3
    assert {c.max_attempts for c in CONTRACTS.values()} == {config.MAX_ATTEMPTS}


# ---------- the registry: retries ----------

def test_transient_error_is_retried_then_succeeds(monkeypatch, waits):
    tool = FlakyTool(ToolError("timeout"), OK)

    result, attempts = run_analyze(monkeypatch, tool)

    assert result == OK
    assert tool.calls == 2
    assert [a.get("error", "ok") for a in attempts] == ["timeout", "ok"]
    assert all(type(a["latency_ms"]) is int and a["latency_ms"] >= 0 for a in attempts)
    assert waits == [0.5]


def test_transient_error_exhausts_attempts(monkeypatch, waits):
    tool = FlakyTool(ToolError("timeout"))

    result, attempts = run_analyze(monkeypatch, tool)

    assert result == failure("timeout", config.MAX_ATTEMPTS)
    assert tool.calls == config.MAX_ATTEMPTS == len(attempts)
    assert waits == [0.5, 1.0]


def test_permanent_error_fails_without_retry(monkeypatch, waits):
    tool = FlakyTool({"ok": False, "error": "file_not_found"}, OK)

    result, attempts = run_analyze(monkeypatch, tool)

    assert result == failure("file_not_found", 1)
    assert tool.calls == 1 and waits == []


def test_a_raised_permanent_tool_error_is_not_retried(monkeypatch, waits):
    tool = FlakyTool(ToolError("syntax_error"), OK)

    result, attempts = run_analyze(monkeypatch, tool)

    assert result == failure("syntax_error", 1)
    assert tool.calls == 1


def test_an_os_error_is_temporarily_unavailable_and_retried(monkeypatch, waits):
    tool = FlakyTool(PermissionError("C:/secret/path is locked"), OK)

    result, attempts = run_analyze(monkeypatch, tool)

    assert result == OK
    assert attempts[0]["error"] == "temporarily_unavailable"
    assert "secret" not in json.dumps(attempts)  # the OSError text (with its path) is never kept


def test_the_caller_can_allow_fewer_attempts(monkeypatch, waits):
    tool = FlakyTool(ToolError("timeout"))

    result, attempts = run_analyze(monkeypatch, tool, max_attempts=2)

    assert result == failure("timeout", 2) and tool.calls == 2


def test_a_refused_call_never_runs_and_has_zero_attempts(monkeypatch, waits):
    tool = FlakyTool(OK)

    result, attempts = run_analyze(monkeypatch, tool, agent="developer")

    assert result == failure("tool_not_allowed", 0)
    assert tool.calls == 0 and attempts == []


# ---------- the agent loop: every attempt costs a step ----------

class AlwaysAnalyze(DecisionModel):
    def decide(self, state):
        return ANALYZE


def test_a_failed_attempt_costs_one_step_of_the_budget(monkeypatch):
    monkeypatch.setitem(registry.FUNCTIONS, "analyze_code", FlakyTool(ToolError("timeout"), OK))

    run = BaseAgent("pen_tester", AlwaysAnalyze(), max_steps=3).run({"observations": []})

    # Step 1 took two attempts (two steps of the budget), so only one more decision was left.
    assert run["status"] == "budget_exhausted"
    assert [entry["step"] for entry in run["trace"]] == [1, 3]
    assert [a.get("error", "ok") for a in run["trace"][0]["attempts"]] == ["timeout", "ok"]
    assert run["trace"][0]["decision"] == "executed"


def test_the_budget_ends_during_the_retries(monkeypatch):
    tool = FlakyTool(ToolError("timeout"))
    monkeypatch.setitem(registry.FUNCTIONS, "analyze_code", tool)

    run = BaseAgent("pen_tester", AlwaysAnalyze(), max_steps=2).run({"observations": []})

    assert run["status"] == "budget_exhausted"
    assert tool.calls == 2  # not MAX_ATTEMPTS: only two steps were left
    assert run["trace"][0]["observation"] == failure("timeout", 2)


def test_a_tool_that_fails_every_attempt_ends_the_run(monkeypatch):
    monkeypatch.setitem(registry.FUNCTIONS, "analyze_code", FlakyTool(ToolError("timeout")))

    run = BaseAgent("pen_tester", AlwaysAnalyze(), max_steps=4).run({"observations": []})

    assert run["status"] == "final"
    assert run["result"] == "analyze_code: timeout after 3 attempts"
    assert len(run["trace"]) == 1


def test_a_refused_call_is_recorded_as_rejected(monkeypatch):
    run = BaseAgent("developer", AlwaysAnalyze(), max_steps=1).run({"observations": []})

    assert run["trace"][0]["attempts"] == []
    assert run["trace"][0]["decision"] == "rejected: tool_not_allowed"


def test_p3_bandit_times_out_on_every_attempt(monkeypatch):
    """P3 after M2: Bandit is retried, and after the last attempt the run stops with input_error."""
    bandit = FlakyTool(ToolError("timeout"))
    monkeypatch.setitem(registry.FUNCTIONS, "run_bandit", bandit)

    run = PenTester(ScriptedPenTesterModel()).review("samples/login.py")

    assert run["status"] == "final"
    assert run["result"]["status"] == "input_error"
    assert run["result"]["error"] == "run_bandit: timeout after 3 attempts"
    assert run["result"]["findings"] == []
    assert bandit.calls == config.MAX_ATTEMPTS


def test_one_bandit_timeout_is_retried_and_the_review_goes_on(monkeypatch):
    real_bandit = registry.FUNCTIONS["run_bandit"]
    bandit = FlakyTool(ToolError("timeout"), real_bandit(file_path=LOGIN))
    monkeypatch.setitem(registry.FUNCTIONS, "run_bandit", bandit)

    run = PenTester(ScriptedPenTesterModel()).review("samples/login.py")

    assert run["status"] == "final" and run["result"]["status"] == "findings"
    assert [f["line"] for f in run["result"]["findings"]] == [5, 10, 18]


# ---------- apply writes atomically ----------

SECRET_FIX = {"start_line": 5, "end_line": 5, "replacement": 'import os\nDB_PASSWORD = os.environ.get("DB_PASSWORD", "")'}


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "project"
    target = root / ".work" / "target" / "login.py"
    target.parent.mkdir(parents=True)
    target.write_bytes(LOGIN.read_bytes())
    monkeypatch.setattr(config, "PROJECT_ROOT", root)
    monkeypatch.setattr(config, "WORK_DIR", root / ".work")
    report = {"file": ".work/target/login.py", "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
              "cards": [{"id": "F1", "status": "ready", "rule": "hardcoded_secret", "line": 5,
                         "change": SECRET_FIX}]}
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    return {"target": target, "report": str(path)}


def test_a_write_that_always_fails_leaves_the_file_unchanged(project, monkeypatch, capsys):
    before = project["target"].read_bytes()

    def broken_replace(source, destination):
        raise PermissionError("locked")

    monkeypatch.setattr(apply_fixes.os, "replace", broken_replace)

    assert main(["apply", project["report"], "--ids", "F1"]) == 3
    assert "could not write the file after 3 attempts" in capsys.readouterr().out
    assert project["target"].read_bytes() == before  # byte for byte
    assert list(project["target"].parent.glob(".*apply-tmp")) == []  # the temporary file was removed


def test_a_write_that_fails_once_is_retried(project, monkeypatch, capsys):
    calls = []

    def flaky_replace(source, destination):
        calls.append(source)
        if len(calls) == 1:
            raise PermissionError("locked for a moment")
        real_replace(source, destination)

    real_replace = os.replace
    monkeypatch.setattr(apply_fixes.os, "replace", flaky_replace)

    assert main(["apply", project["report"], "--ids", "F1"]) == 0
    assert "hunter2" not in project["target"].read_text(encoding="utf-8")
    assert len(calls) == 2
