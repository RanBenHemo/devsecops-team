"""rescan through the registry: valid, invalid, temporary and permanent failures, permission.

The copies are made in WORK_DIR, which tests/conftest.py points to a temporary folder.
"""

import pytest

from tools.contracts import CONTRACTS
from tools.errors import failure
from tools.mocks import MOCK_failing, MOCK_spy, MOCK_transient
from tools.verify_tools import rescan
from tests.tools.helpers import exhausted, fixed_login_copy, invalid_cases, outcomes, outsider

NAME = "rescan"
SOME_COPY = {"copy_id": "run-00000000"}  # well formed; only used where the tool never runs


def test_valid_input(run_tool):
    result, attempts = run_tool(NAME, {"copy_id": fixed_login_copy()})

    CONTRACTS[NAME].check_output(result)
    assert result["closed"] is True and result["new_findings"] == []
    assert outcomes(attempts) == ["ok"]


@pytest.mark.parametrize("args", invalid_cases(SOME_COPY, "copy_id", 12345, "../samples"))
def test_invalid_input(run_tool, args):
    spy = MOCK_spy(rescan)

    result, attempts = run_tool(NAME, args, mock=spy)

    assert result == failure("invalid_arguments", 0)
    assert spy.calls == [] and attempts == []


def test_transient_error_is_retried_then_succeeds(run_tool, waits):
    tool = MOCK_transient(rescan, failures=1, code="timeout")  # one Bandit run hung

    result, attempts = run_tool(NAME, {"copy_id": fixed_login_copy()}, mock=tool)

    CONTRACTS[NAME].check_output(result)
    assert result["ok"] is True and result["closed"] is True
    assert len(attempts) == 2 and outcomes(attempts) == ["timeout", "ok"]


def test_transient_error_exhausts_attempts(run_tool, waits):
    tool = MOCK_failing("timeout")

    result, attempts = run_tool(NAME, {"copy_id": fixed_login_copy()}, mock=tool)

    assert result == exhausted("timeout")
    assert result["retryable"] is True and len(tool.calls) == 3
    assert waits == [0.5, 1.0]


def test_permanent_error_fails_without_retry(run_tool, waits):
    tool = MOCK_failing("bandit_failed")

    result, attempts = run_tool(NAME, {"copy_id": fixed_login_copy()}, mock=tool)

    assert result == failure("bandit_failed", 1)
    assert len(tool.calls) == 1 and waits == []


def test_permission(run_tool):
    spy = MOCK_spy(rescan)

    result, attempts = run_tool(NAME, {"copy_id": fixed_login_copy()}, mock=spy, agent=outsider(NAME))

    assert result == failure("tool_not_allowed", 0)
    assert spy.calls == []


def test_a_copy_that_does_not_exist_is_refused_before_the_tool_runs(run_tool):
    spy = MOCK_spy(rescan)

    result, attempts = run_tool(NAME, SOME_COPY, mock=spy)

    assert result == failure("unknown_copy", 0)
    assert spy.calls == []
