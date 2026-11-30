"""read_snippet through the registry: valid, invalid, temporary and permanent failures, permission."""

import pytest

from tools.contracts import CONTRACTS
from tools.errors import failure
from tools.mocks import MOCK_failing, MOCK_spy, MOCK_transient
from tools.patch_tools import read_snippet
from tests.tools.helpers import LOGIN, exhausted, invalid_cases, outcomes, outsider

NAME = "read_snippet"
GOOD = {"file_path": LOGIN, "start_line": 9, "end_line": 10}


def test_valid_input(run_tool):
    result, attempts = run_tool(NAME, GOOD)

    CONTRACTS[NAME].check_output(result)
    assert (result["start_line"], result["end_line"]) == (9, 10)
    assert "conn.execute" in result["snippet"]
    assert outcomes(attempts) == ["ok"]


@pytest.mark.parametrize("args", invalid_cases(GOOD, "start_line", "9", 0))
def test_invalid_input(run_tool, args):
    spy = MOCK_spy(read_snippet)

    result, attempts = run_tool(NAME, args, mock=spy)

    assert result == failure("invalid_arguments", 0)
    assert spy.calls == [] and attempts == []


def test_transient_error_is_retried_then_succeeds(run_tool, waits):
    # A file that cannot be opened for a moment: the registry turns the OSError into temporarily_unavailable.
    tool = MOCK_transient(read_snippet, failures=1, code="temporarily_unavailable")

    result, attempts = run_tool(NAME, GOOD, mock=tool)

    CONTRACTS[NAME].check_output(result)
    assert result["ok"] is True
    assert len(attempts) == 2 and outcomes(attempts) == ["temporarily_unavailable", "ok"]
    assert waits == [0.5]


def test_transient_error_exhausts_attempts(run_tool, waits):
    tool = MOCK_failing("temporarily_unavailable")

    result, attempts = run_tool(NAME, GOOD, mock=tool)

    assert result == exhausted("temporarily_unavailable")
    assert result["retryable"] is True and len(tool.calls) == 3


def test_permanent_error_fails_without_retry(run_tool, waits):
    spy = MOCK_spy(read_snippet)  # the real tool, on a file that does not exist

    result, attempts = run_tool(NAME, {**GOOD, "file_path": "samples/no_such_file.py"}, mock=spy)

    assert result == failure("file_not_found", 1)
    assert len(spy.calls) == 1 and waits == []


def test_permission(run_tool):
    spy = MOCK_spy(read_snippet)

    result, attempts = run_tool(NAME, GOOD, mock=spy, agent=outsider(NAME))

    assert result == failure("tool_not_allowed", 0)
    assert spy.calls == []


def test_a_range_past_the_end_of_the_file_is_refused_before_the_tool_runs(run_tool):
    spy = MOCK_spy(read_snippet)

    result, attempts = run_tool(NAME, {**GOOD, "start_line": 500, "end_line": 501}, mock=spy)

    assert result == failure("invalid_range", 0)
    assert spy.calls == []
