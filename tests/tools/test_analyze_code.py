"""analyze_code through the registry: valid, invalid, temporary and permanent failures, permission."""

import pytest

from tools.analyze_code import analyze_code
from tools.contracts import CONTRACTS
from tools.errors import failure
from tools.mocks import MOCK_failing, MOCK_spy, MOCK_transient
from tests.tools.helpers import LOGIN, exhausted, invalid_cases, outcomes, outsider

NAME = "analyze_code"
GOOD = {"file_path": LOGIN}


def test_valid_input(run_tool):
    result, attempts = run_tool(NAME, GOOD)

    CONTRACTS[NAME].check_output(result)
    assert [f["line"] for f in result["findings"]] == [5, 10, 18]
    assert outcomes(attempts) == ["ok"]


@pytest.mark.parametrize("args", invalid_cases(GOOD, "file_path", 5, ""))
def test_invalid_input(run_tool, args):
    spy = MOCK_spy(analyze_code)

    result, attempts = run_tool(NAME, args, mock=spy)

    assert result == failure("invalid_arguments", 0)
    assert spy.calls == [] and attempts == []


def test_transient_error_is_retried_then_succeeds(run_tool, waits):
    tool = MOCK_transient(analyze_code, failures=1, code="timeout")

    result, attempts = run_tool(NAME, GOOD, mock=tool)

    CONTRACTS[NAME].check_output(result)
    assert result["ok"] is True
    assert len(attempts) == 2 and outcomes(attempts) == ["timeout", "ok"]
    assert waits == [0.5]


def test_transient_error_exhausts_attempts(run_tool, waits):
    tool = MOCK_failing("temporarily_unavailable")

    result, attempts = run_tool(NAME, GOOD, mock=tool)

    assert result == exhausted("temporarily_unavailable")
    assert result["retryable"] is True and len(tool.calls) == 3
    assert waits == [0.5, 1.0]


def test_permanent_error_fails_without_retry(run_tool, waits):
    spy = MOCK_spy(analyze_code)  # the real tool, on a file that does not exist

    result, attempts = run_tool(NAME, {"file_path": "samples/no_such_file.py"}, mock=spy)

    assert result == failure("file_not_found", 1)
    assert len(spy.calls) == 1 and waits == []


def test_permission(run_tool):
    spy = MOCK_spy(analyze_code)

    result, attempts = run_tool(NAME, GOOD, mock=spy, agent=outsider(NAME))

    assert result == failure("tool_not_allowed", 0)
    assert spy.calls == []


def test_a_path_outside_the_project_is_refused_before_the_tool_runs(run_tool):
    spy = MOCK_spy(analyze_code)

    result, attempts = run_tool(NAME, {"file_path": "../outside.py"}, mock=spy)

    assert result == failure("path_outside_project", 0)
    assert spy.calls == []
