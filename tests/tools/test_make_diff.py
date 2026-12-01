"""make_diff through the registry: valid, invalid, temporary and permanent failures, permission."""

import hashlib

import pytest

import config
from tools.contracts import CONTRACTS
from tools.errors import failure
from tools.mocks import MOCK_failing, MOCK_spy, MOCK_transient
from tools.patch_tools import make_diff
from tests.tools.helpers import GOOD_SQL_FIX, LOGIN, exhausted, invalid_cases, outcomes, outsider

NAME = "make_diff"
GOOD = {"file_path": LOGIN, **GOOD_SQL_FIX}


def login_hash():
    return hashlib.sha256((config.PROJECT_ROOT / LOGIN).read_bytes()).hexdigest()


def test_valid_input(run_tool):
    before = login_hash()

    result, attempts = run_tool(NAME, GOOD)

    CONTRACTS[NAME].check_output(result)
    assert "+    return conn.execute(query, (username,)).fetchone()" in result["diff"]
    assert login_hash() == before  # make_diff never writes the file
    assert outcomes(attempts) == ["ok"]


@pytest.mark.parametrize("args", invalid_cases(GOOD, "replacement", ["a list"], "x" * 5000))
def test_invalid_input(run_tool, args):
    spy = MOCK_spy(make_diff)

    result, attempts = run_tool(NAME, args, mock=spy)

    assert result == failure("invalid_arguments", 0)
    assert spy.calls == [] and attempts == []


def test_transient_error_is_retried_then_succeeds(run_tool, waits):
    tool = MOCK_transient(make_diff, failures=1, code="temporarily_unavailable")

    result, attempts = run_tool(NAME, GOOD, mock=tool)

    CONTRACTS[NAME].check_output(result)
    assert result["ok"] is True
    assert len(attempts) == 2 and outcomes(attempts) == ["temporarily_unavailable", "ok"]


def test_transient_error_exhausts_attempts(run_tool, waits):
    tool = MOCK_failing("timeout")

    result, attempts = run_tool(NAME, GOOD, mock=tool)

    assert result == exhausted("timeout")
    assert result["retryable"] is True and len(tool.calls) == 3


def test_permanent_error_fails_without_retry(run_tool, waits):
    spy = MOCK_spy(make_diff)  # the real tool, with a change that does not parse

    result, attempts = run_tool(NAME, {**GOOD, "start_line": 9, "end_line": 9, "replacement": "    query = ("},
                                mock=spy)

    assert result == failure("syntax_error", 1)
    assert len(spy.calls) == 1 and waits == []


def test_permission(run_tool):
    spy = MOCK_spy(make_diff)

    result, attempts = run_tool(NAME, GOOD, mock=spy, agent=outsider(NAME))

    assert result == failure("tool_not_allowed", 0)
    assert spy.calls == []


def test_a_change_that_is_too_large_is_refused_before_the_tool_runs(run_tool):
    spy = MOCK_spy(make_diff)

    result, attempts = run_tool(NAME, {**GOOD, "replacement": "x = 1\n" * 100}, mock=spy)

    assert result == failure("change_too_large", 0)
    assert spy.calls == []
