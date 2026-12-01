"""Small helpers shared by the per-tool tests in tests/tools/ (M3)."""

import pytest

import config
from tools.contracts import CONTRACTS
from tools.errors import failure
from tools.workspace import create_copy

LOGIN = "samples/login.py"
SQL = {"rule": "sql_concat", "line": 10}
GOOD_SQL_FIX = {"start_line": 9, "end_line": 10,
                "replacement": '    query = "SELECT * FROM users WHERE name = ?"\n'
                               "    return conn.execute(query, (username,)).fetchone()"}

# An agent that may NOT call the tools of each agent (for the permission tests).
OUTSIDER = {"pen_tester": "developer", "developer": "tester", "tester": "pen_tester"}


def invalid_cases(good, field, wrong_type, bad_value):
    """The four kinds of invalid input: a wrong type, a missing field, an extra field, a bad value."""
    missing = {key: value for key, value in good.items() if key != field}
    return [
        pytest.param({**good, field: wrong_type}, id="wrong_type"),
        pytest.param(missing, id="missing_field"),
        pytest.param({**good, "shell": True}, id="extra_field"),
        pytest.param({**good, field: bad_value}, id="bad_value"),
    ]


def outcomes(attempts):
    """The attempts as a short list, like ["timeout", "ok"]."""
    return [attempt.get("error", "ok") for attempt in attempts]


def outsider(name):
    """An agent the contract of the tool does not allow."""
    return OUTSIDER[CONTRACTS[name].allowed_agents[0]]


def exhausted(code):
    """The result after every attempt failed with a temporary error."""
    return failure(code, config.MAX_ATTEMPTS)


def fixed_login_copy():
    """A patched copy of login.py in WORK_DIR (a temporary folder in tests), for rescan and the tests."""
    return create_copy(LOGIN, SQL, GOOD_SQL_FIX)["copy_id"]
