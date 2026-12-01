"""apply (main.py apply): valid, invalid, temporary and permanent failures, permission.

apply is the only tool that writes, and only a human runs it. It only ever writes
here to a copy of login.py inside a temporary project, never to samples/.
"""

import hashlib
import json
import os

import pytest

import config
import main as main_module
from main import main
from tools import apply_fixes, registry
from tools.apply_fixes import apply_report
from tools.contracts import CONTRACTS, validate_input
from tools.errors import failure
from tools.mocks import MOCK_failing, MOCK_spy, MOCK_transient
from tools.registry import execute
from tools.verify_tools import rescan

LOGIN = config.PROJECT_ROOT / "samples" / "login.py"
TARGET = ".work/target/login.py"
SECRET_FIX = {"start_line": 5, "end_line": 5,
              "replacement": 'import os\nDB_PASSWORD = os.environ.get("DB_PASSWORD", "")'}


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A temporary project root whose only Python file is a copy of login.py, and a report with one ready card."""
    root = tmp_path / "project"
    target = root / TARGET
    target.parent.mkdir(parents=True)
    target.write_bytes(LOGIN.read_bytes())
    monkeypatch.setattr(config, "PROJECT_ROOT", root)
    monkeypatch.setattr(config, "WORK_DIR", root / ".work")
    report = {"file": TARGET, "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
              "cards": [{"id": "F1", "status": "ready", "rule": "hardcoded_secret", "line": 5, "change": SECRET_FIX}]}
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    return {"target": target, "report": str(path), "before": target.read_bytes()}


def unchanged(project):
    """The original file is byte for byte as it was, and no temporary file is left next to it."""
    return (project["target"].read_bytes() == project["before"]
            and list(project["target"].parent.glob(".*apply-tmp")) == [])


def test_valid_input(project):
    assert validate_input("apply", {"report_path": project["report"], "ids": ["F1"]}, config.PROJECT_ROOT)["ok"]

    result = apply_report(project["report"], ["F1"])

    CONTRACTS["apply"].check_output(result)
    assert result["ok"] is True and result["ids"] == ["F1"]
    assert "hunter2" not in project["target"].read_text(encoding="utf-8")


@pytest.mark.parametrize("args", [
    pytest.param({"report_path": "r.json", "ids": "F1"}, id="wrong_type"),
    pytest.param({"report_path": "r.json"}, id="missing_field"),
    pytest.param({"report_path": "r.json", "ids": ["F1"], "force": True}, id="extra_field"),
    pytest.param({"report_path": "r.json", "ids": ["f1"]}, id="bad_value"),
])
def test_invalid_input(args):
    """main.py apply checks this contract first; the next test shows apply is then never called."""
    result = validate_input("apply", args, config.PROJECT_ROOT)

    assert result["ok"] is False and result["error"] == "invalid_arguments"


@pytest.mark.parametrize("ids", ["f1", "F1,F1", "../F1"])
def test_invalid_input_from_the_command_line_never_reaches_apply(project, monkeypatch, capsys, ids):
    spy = MOCK_spy(apply_report)
    monkeypatch.setattr(main_module, "apply_report", spy)

    assert main(["apply", project["report"], "--ids", ids]) == 3
    assert "refused: invalid_arguments" in capsys.readouterr().out
    assert spy.calls == [] and unchanged(project)


def test_transient_error_is_retried_then_succeeds(project, monkeypatch, waits):
    """The write fails once (the file is locked for a moment); the second attempt writes it."""
    real_replace, calls = os.replace, []

    def flaky_replace(source, destination):
        calls.append(source)
        if len(calls) == 1:
            raise PermissionError("locked for a moment")
        real_replace(source, destination)

    monkeypatch.setattr(apply_fixes.os, "replace", flaky_replace)

    assert main(["apply", project["report"], "--ids", "F1"]) == 0
    assert len(calls) == 2  # attempts == 2
    assert "hunter2" not in project["target"].read_text(encoding="utf-8")


def test_a_transient_check_error_inside_apply_is_retried(project, monkeypatch, waits):
    """apply runs rescan through the registry, so a Bandit timeout there is retried too."""
    tool = MOCK_transient(rescan, failures=1, code="timeout")
    monkeypatch.setitem(registry.FUNCTIONS, "rescan", tool)

    assert main(["apply", project["report"], "--ids", "F1"]) == 0
    assert len(tool.calls) == 2


def test_transient_error_exhausts_attempts(project, monkeypatch, capsys, waits):
    """Every write attempt fails: apply refuses, and the original file is byte for byte unchanged."""
    calls = []

    def broken_replace(source, destination):
        calls.append(source)
        raise PermissionError("locked")

    monkeypatch.setattr(apply_fixes.os, "replace", broken_replace)

    assert main(["apply", project["report"], "--ids", "F1"]) == 3
    assert f"could not write the file after {config.MAX_ATTEMPTS} attempts" in capsys.readouterr().out
    assert len(calls) == config.MAX_ATTEMPTS
    assert waits == [0.5, 1.0]
    assert unchanged(project)


def test_permanent_error_fails_without_retry(project, monkeypatch, capsys, waits):
    """A permanent error in a check is not retried, and apply writes nothing."""
    tool = MOCK_failing("bandit_failed")
    monkeypatch.setitem(registry.FUNCTIONS, "rescan", tool)

    assert main(["apply", project["report"], "--ids", "F1"]) == 3
    assert "rescan: bandit_failed" in capsys.readouterr().out
    assert len(tool.calls) == 1
    assert unchanged(project)


@pytest.mark.parametrize("agent", ["pen_tester", "developer", "tester", "solo"])
def test_permission(project, monkeypatch, agent):
    spy = MOCK_spy(apply_report)
    monkeypatch.setattr(apply_fixes, "apply_report", spy)
    action = {"kind": "tool", "name": "apply", "args": {"report_path": project["report"], "ids": ["F1"]}}

    result = execute(agent, action, config.PROJECT_ROOT)

    assert result == failure("tool_not_allowed", 0)
    assert "apply" not in registry.FUNCTIONS  # no agent can reach it at all
    assert spy.calls == [] and unchanged(project)
