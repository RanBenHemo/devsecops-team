"""run_bandit through the registry: valid, invalid, temporary and permanent failures, permission."""

import pytest

from tools.contracts import CONTRACTS
from tools.errors import failure
from tools.mocks import MOCK_failing, MOCK_spy, MOCK_transient
from tools.run_bandit import run_bandit
from tests.tools.helpers import LOGIN, exhausted, invalid_cases, outcomes, outsider

NAME = "run_bandit"
GOOD = {"file_path": LOGIN}


def test_valid_input(run_tool):
    result, attempts = run_tool(NAME, GOOD)

    CONTRACTS[NAME].check_output(result)
    assert result["findings"]  # login.py has real weaknesses
    assert outcomes(attempts) == ["ok"]


@pytest.mark.parametrize("args", invalid_cases(GOOD, "file_path", ["samples/login.py"], "x" * 300))
def test_invalid_input(run_tool, args):
    spy = MOCK_spy(run_bandit)

    result, attempts = run_tool(NAME, args, mock=spy)

    assert result == failure("invalid_arguments", 0)
    assert spy.calls == [] and attempts == []


def test_transient_error_is_retried_then_succeeds(run_tool, waits):
    tool = MOCK_transient(run_bandit, failures=1, code="timeout")  # Bandit hung once

    result, attempts = run_tool(NAME, GOOD, mock=tool)

    CONTRACTS[NAME].check_output(result)
    assert result["ok"] is True
    assert len(attempts) == 2 and outcomes(attempts) == ["timeout", "ok"]
    assert waits == [0.5]


def test_transient_error_exhausts_attempts(run_tool, waits):
    tool = MOCK_failing("timeout")

    result, attempts = run_tool(NAME, GOOD, mock=tool)

    assert result == exhausted("timeout")
    assert result["retryable"] is True and len(tool.calls) == 3
    assert waits == [0.5, 1.0]


def test_permanent_error_fails_without_retry(run_tool, waits):
    tool = MOCK_failing("bandit_failed")  # Bandit ran but gave no JSON: running it again will not help

    result, attempts = run_tool(NAME, GOOD, mock=tool)

    assert result == failure("bandit_failed", 1)
    assert result["retryable"] is False
    assert len(tool.calls) == 1 and waits == []


def test_permission(run_tool):
    spy = MOCK_spy(run_bandit)

    result, attempts = run_tool(NAME, GOOD, mock=spy, agent=outsider(NAME))

    assert result == failure("tool_not_allowed", 0)
    assert spy.calls == []


def test_a_file_that_is_not_python_is_refused_before_bandit_runs(run_tool):
    spy = MOCK_spy(run_bandit)

    result, attempts = run_tool(NAME, {"file_path": "README.md"}, mock=spy)

    assert result == failure("unsupported_language", 0)
    assert spy.calls == []
