"""The tool contracts (tools/contracts.py) and the order of checks in the registry."""

import hashlib
import json

import pytest

import config
from main import main
from scripts.make_tools_doc import DOC, render
from tools import registry
from tools.errors import failure
from tools.apply_fixes import apply_report
from tools.contracts import CONTRACTS, KINDS, validate_input
from tools.registry import execute
from tools.workspace import create_copy

ROOT = config.PROJECT_ROOT
LOGIN = ROOT / "samples" / "login.py"
APPROVED = {"analyze_code", "run_bandit", "read_snippet", "make_diff", "rescan", "run_behavior_tests", "apply"}
SECRET = {"rule": "hardcoded_secret", "line": 5}
SECRET_FIX = {"start_line": 5, "end_line": 5, "replacement": 'import os\nDB_PASSWORD = os.environ.get("DB_PASSWORD", "")'}
SQL = {"rule": "sql_concat", "line": 10}
SQL_FIX = {"start_line": 9, "end_line": 10,
           "replacement": '    query = "SELECT * FROM users WHERE name = ?"\n'
                          "    return conn.execute(query, (username,)).fetchone()"}


def tool(name, args):
    return {"kind": "tool", "name": name, "args": args}


def agent_of(name):
    return CONTRACTS[name].allowed_agents[0]


# ---------- the contracts ----------

def test_every_approved_tool_has_a_full_contract():
    assert set(CONTRACTS) == APPROVED
    for name, contract in CONTRACTS.items():
        assert contract.name == name
        assert len(contract.description) > 40 and "never" in contract.description
        assert contract.kind in KINDS
        assert contract.max_attempts >= 1
        assert contract.timeout_s is None or contract.timeout_s > 0
        assert contract.input_schema["type"] == "object"
        assert contract.input_schema["additionalProperties"] is False
        assert "anyOf" in contract.output_schema  # success or error
        json.dumps(contract.input_schema)
        json.dumps(contract.output_schema)


def test_the_kinds_and_agents_match_the_approved_table():
    table = {
        "analyze_code": ("read", ("pen_tester", "solo")),
        "run_bandit": ("read", ("pen_tester", "solo")),
        "read_snippet": ("read", ("developer", "solo")),
        "make_diff": ("compute", ("developer", "solo")),
        "rescan": ("compute", ("tester", "solo")),
        "run_behavior_tests": ("runs_code", ("tester", "solo")),
        "apply": ("write", ()),
    }
    assert {name: (c.kind, c.allowed_agents) for name, c in CONTRACTS.items()} == table


def test_the_subprocess_tools_state_their_time_limit():
    assert CONTRACTS["run_bandit"].timeout_s == config.BANDIT_TIMEOUT
    assert CONTRACTS["rescan"].timeout_s == config.BANDIT_TIMEOUT
    assert CONTRACTS["run_behavior_tests"].timeout_s == config.BEHAVIOR_TIMEOUT


def test_the_allowlist_comes_from_the_contracts_and_has_no_apply():
    assert registry.ALLOWLIST == {
        "pen_tester": {"analyze_code", "run_bandit"},
        "developer": {"read_snippet", "make_diff"},
        "tester": {"rescan", "run_behavior_tests"},
        # The single agent (agents/solo.py) does the work of all three, so it has their six tools.
        "solo": {"analyze_code", "run_bandit", "read_snippet", "make_diff", "rescan", "run_behavior_tests"},
    }
    assert "apply" not in registry.FUNCTIONS


@pytest.mark.parametrize("agent", ["pen_tester", "developer", "tester", "solo"])
def test_no_agent_may_call_apply(agent):
    args = {"report_path": "reports/x.json", "ids": ["F1"]}

    assert execute(agent, tool("apply", args), ROOT) == failure("tool_not_allowed", 0)


def test_tools_md_is_generated_from_the_contracts():
    assert DOC.read_text(encoding="utf-8") == render(), "run scripts/make_tools_doc.py"


# ---------- the order of checks: known -> allowed -> input valid -> run ----------

@pytest.fixture
def spies(monkeypatch):
    """Replace every tool function with a spy, to prove a refused call never runs."""
    calls = []
    for name in registry.FUNCTIONS:
        monkeypatch.setitem(registry.FUNCTIONS, name, lambda name=name, **args: calls.append(name) or {"ok": True})
    return calls


@pytest.mark.parametrize("name", [None, 7, ["analyze_code"], "delete_file"])
def test_an_unknown_tool_is_refused_first(spies, name):
    assert execute("pen_tester", tool(name, "not even a dict"), ROOT) == failure("unknown_tool", 0)
    assert spies == []


def test_permission_is_checked_before_the_input(spies):
    # The input is wrong too, but the first failed check is the permission.
    assert execute("developer", tool("analyze_code", {"x": 1}), ROOT) == failure("tool_not_allowed", 0)
    assert spies == []


BAD_INPUT = [
    # wrong type, missing field, extra field, not an object
    ("analyze_code", {"file_path": 42}, "invalid_arguments"),
    ("analyze_code", {}, "invalid_arguments"),
    ("analyze_code", {"file_path": "samples/login.py", "mode": "write"}, "invalid_arguments"),
    ("analyze_code", None, "invalid_arguments"),
    ("analyze_code", {"file_path": ""}, "invalid_arguments"),
    # values: the path
    ("analyze_code", {"file_path": "../outside.py"}, "path_outside_project"),
    ("run_bandit", {"file_path": str(ROOT.parent / "outside.py")}, "path_outside_project"),
    ("run_bandit", {"file_path": "samples/notes.txt"}, "unsupported_language"),
    # values: the lines
    ("read_snippet", {"file_path": "samples/login.py", "start_line": 0, "end_line": 3}, "invalid_arguments"),
    ("read_snippet", {"file_path": "samples/login.py", "start_line": 5.0, "end_line": 6}, "invalid_arguments"),
    ("read_snippet", {"file_path": "samples/login.py", "start_line": 6, "end_line": 5}, "invalid_range"),
    ("read_snippet", {"file_path": "samples/login.py", "start_line": 19, "end_line": 20}, "invalid_range"),
    ("make_diff", {"file_path": "samples/login.py", "start_line": 5, "end_line": 19, "replacement": "x = 1"},
     "invalid_range"),
    ("make_diff", {"file_path": "samples/login.py", "start_line": 1, "end_line": 16, "replacement": "x = 1"},
     "change_too_large"),
    ("make_diff", {"file_path": "samples/login.py", "start_line": 5, "end_line": 5, "replacement": "x = 1\n" * 31},
     "change_too_large"),
    ("make_diff", {"file_path": "samples/login.py", "start_line": 5, "end_line": 5, "replacement": "x" * 4001},
     "invalid_arguments"),
    ("make_diff", {"file_path": "samples/login.py", "start_line": 5, "end_line": 5}, "invalid_arguments"),
    # values: the copy id
    ("rescan", {"copy_id": "../samples"}, "invalid_arguments"),
    ("rescan", {"copy_id": "run-1234"}, "invalid_arguments"),
    ("run_behavior_tests", {"copy_id": "run-00000000"}, "unknown_copy"),
    ("run_behavior_tests", {"copy_id": "run-00000000", "keep": True}, "invalid_arguments"),
]


@pytest.mark.parametrize("name, args, error", BAD_INPUT)
def test_bad_input_is_refused_and_the_tool_never_runs(spies, name, args, error):
    assert execute(agent_of(name), tool(name, args), ROOT) == failure(error, 0)
    assert spies == []


def test_valid_input_runs_the_tool_with_the_resolved_path(spies, monkeypatch):
    seen = {}
    monkeypatch.setitem(registry.FUNCTIONS, "read_snippet", lambda **args: seen.update(args) or {"ok": True})

    execute("developer", tool("read_snippet", {"file_path": "samples/login.py", "start_line": 1, "end_line": 99}), ROOT)

    # end_line past the file is allowed: read_snippet stops at the last line.
    assert seen == {"file_path": str(LOGIN), "start_line": 1, "end_line": 99}


def test_a_failed_check_names_the_field():
    result = validate_input("make_diff", {"file_path": "samples/login.py", "start_line": "1", "end_line": 1,
                                          "replacement": ""}, ROOT)

    assert result == {"ok": False, "error": "invalid_arguments", "field": "start_line"}


@pytest.mark.parametrize("args, field", [
    ({"report_path": "reports/r.json", "ids": []}, "ids"),
    ({"report_path": "reports/r.json", "ids": ["F1", "F1"]}, "ids"),
    ({"report_path": "reports/r.json", "ids": ["F1; rm -rf /"]}, "ids.0"),
    ({"report_path": "reports/r.txt", "ids": ["F1"]}, "report_path"),
    ({"report_path": "reports/r.json", "ids": "F1"}, "ids"),
])
def test_the_apply_contract(args, field):
    assert validate_input("apply", args, ROOT) == {"ok": False, "error": "invalid_arguments", "field": field}


@pytest.mark.parametrize("report, ids", [
    ("missing.json", "F1,F1"),
    ("missing.json", "1"),
    ("missing.txt", "F1"),
])
def test_main_apply_checks_the_contract_before_reading_the_report(tmp_path, capsys, report, ids):
    before = hashlib.sha256(LOGIN.read_bytes()).hexdigest()

    assert main(["apply", str(tmp_path / report), "--ids", ids]) == 3

    out = capsys.readouterr().out
    assert out.startswith("refused: invalid_arguments in ")
    assert "cannot read the report" not in out  # the report was never opened
    assert hashlib.sha256(LOGIN.read_bytes()).hexdigest() == before


# ---------- every result is JSON and matches the output schema ----------

def results_of_every_tool():
    copy_id = create_copy("samples/login.py", SQL, SQL_FIX)["copy_id"]
    calls = [
        ("analyze_code", {"file_path": "samples/login.py"}),
        ("analyze_code", {"file_path": "samples/missing.py"}),
        ("analyze_code", {"file_path": "samples/notes.txt"}),
        ("run_bandit", {"file_path": "samples/login.py"}),
        ("run_bandit", {"file_path": "../outside.py"}),
        ("read_snippet", {"file_path": "samples/login.py", "start_line": 1, "end_line": 99}),
        ("read_snippet", {"file_path": "samples/login.py", "start_line": 99, "end_line": 99}),
        ("make_diff", {"file_path": "samples/login.py", **SQL_FIX}),
        ("make_diff", {"file_path": "samples/login.py", "start_line": 10, "end_line": 10, "replacement": "  ("}),
        ("rescan", {"copy_id": copy_id}),
        ("rescan", {"copy_id": "run-00000000"}),
        ("run_behavior_tests", {"copy_id": copy_id}),
        ("run_behavior_tests", {"copy_id": 7}),
    ]
    return [(name, execute(agent_of(name), tool(name, args), ROOT)) for name, args in calls]


def test_every_result_is_json_and_matches_its_output_schema():
    results = results_of_every_tool()

    for name, result in results:
        assert json.loads(json.dumps(result)) == result
        CONTRACTS[name].check_output(result)
    # Each tool gave at least one success and one error.
    for name in APPROVED - {"apply"}:
        assert {result["ok"] for tool_name, result in results if tool_name == name} == {True, False}, name


def test_the_snippet_has_at_most_60_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    (tmp_path / "long.py").write_text("x = 1\n" * 100, encoding="utf-8")

    result = execute("developer", tool("read_snippet", {"file_path": "long.py", "start_line": 1, "end_line": 100}),
                     tmp_path)

    assert len(result["snippet"].splitlines()) == 60


def test_apply_results_are_json_and_match_the_apply_schema(tmp_path, monkeypatch):
    root = tmp_path / "project"
    target = root / ".work" / "target" / "login.py"
    target.parent.mkdir(parents=True)
    target.write_bytes(LOGIN.read_bytes())
    monkeypatch.setattr(config, "PROJECT_ROOT", root)
    monkeypatch.setattr(config, "WORK_DIR", root / ".work")
    report = {"file": ".work/target/login.py", "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
              "cards": [{"id": "F1", "status": "ready", "rule": SECRET["rule"], "line": 5, "change": SECRET_FIX}]}
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report), encoding="utf-8")

    for result in (apply_report(str(path), ["F9"]), apply_report(str(path), ["F1"])):
        assert json.loads(json.dumps(result)) == result
        CONTRACTS["apply"].check_output(result)
    assert "hunter2" not in target.read_text(encoding="utf-8")  # the second call applied F1
