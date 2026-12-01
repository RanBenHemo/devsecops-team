"""run_behavior_tests through the registry: valid, invalid, temporary and permanent failures, permission.

The copies are made in WORK_DIR, which tests/conftest.py points to a temporary folder.
"""

import subprocess

import pytest

from tools import verify_tools
from tools.contracts import CONTRACTS
from tools.errors import failure
from tools.mocks import MOCK_Tool, MOCK_failing, MOCK_spy, MOCK_transient
from tools.verify_tools import run_behavior_tests
from tests.tools.helpers import exhausted, fixed_login_copy, invalid_cases, outcomes, outsider

NAME = "run_behavior_tests"
SOME_COPY = {"copy_id": "run-00000000"}  # well formed; only used where the tool never runs


def test_valid_input(run_tool):
    result, attempts = run_tool(NAME, {"copy_id": fixed_login_copy()})

    CONTRACTS[NAME].check_output(result)
    assert (result["works"], result["attack"]) == ("passed", "passed")
    assert outcomes(attempts) == ["ok"]


@pytest.mark.parametrize("args", invalid_cases(SOME_COPY, "copy_id", None, "run-XYZ"))
def test_invalid_input(run_tool, args):
    spy = MOCK_spy(run_behavior_tests)

    result, attempts = run_tool(NAME, args, mock=spy)

    assert result == failure("invalid_arguments", 0)
    assert spy.calls == [] and attempts == []


def test_transient_error_is_retried_then_succeeds(run_tool, waits):
    # pytest could not be started for a moment (an OSError), then it ran.
    tool = MOCK_transient(run_behavior_tests, failures=1, code="temporarily_unavailable")

    result, attempts = run_tool(NAME, {"copy_id": fixed_login_copy()}, mock=tool)

    CONTRACTS[NAME].check_output(result)
    assert result["ok"] is True and result["works"] == "passed"
    assert len(attempts) == 2 and outcomes(attempts) == ["temporarily_unavailable", "ok"]


def test_transient_error_exhausts_attempts(run_tool, waits):
    tool = MOCK_failing("temporarily_unavailable")

    result, attempts = run_tool(NAME, {"copy_id": fixed_login_copy()}, mock=tool)

    assert result == exhausted("temporarily_unavailable")
    assert result["retryable"] is True and len(tool.calls) == 3


def test_permanent_error_fails_without_retry(run_tool, waits):
    # A permanent error returned as a result, the way the real tools return them.
    tool = MOCK_Tool({"ok": False, "error": "unknown_copy"})

    result, attempts = run_tool(NAME, {"copy_id": fixed_login_copy()}, mock=tool)

    assert result == failure("unknown_copy", 1)
    assert len(tool.calls) == 1 and waits == []


def test_permission(run_tool):
    spy = MOCK_spy(run_behavior_tests)

    result, attempts = run_tool(NAME, {"copy_id": fixed_login_copy()}, mock=spy, agent=outsider(NAME))

    assert result == failure("tool_not_allowed", 0)
    assert spy.calls == []


def test_a_test_timeout_is_a_failed_result_not_a_retry(run_tool, waits, monkeypatch):
    """The fixed code itself may hang, so a pytest timeout is "failed", not a temporary error."""
    copy_id = fixed_login_copy()

    def hanging_pytest(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs.get("timeout"))

    monkeypatch.setattr(verify_tools.subprocess, "run", hanging_pytest)

    result, attempts = run_tool(NAME, {"copy_id": copy_id})

    assert result["ok"] is True and (result["works"], result["attack"]) == ("failed", "failed")
    assert outcomes(attempts) == ["ok"] and waits == []
