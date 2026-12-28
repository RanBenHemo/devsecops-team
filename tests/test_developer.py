import hashlib

import pytest

import config
from agents.developer import Developer
from models.base import DecisionModel
from models.scripted import ScriptedDeveloperModel
from tools.errors import failure

LOGIN = "samples/login.py"


def finding(fid, rule, line, verdict="real"):
    return {"id": fid, "cwe": "CWE-x", "rule": rule, "line": line, "evidence": "...",
            "verdict": verdict, "reason": "test"}


def report(*findings):
    return {"file": LOGIN, "status": "findings", "findings": list(findings), "error": None}


SECRET = finding("F1", "hardcoded_secret", 5)
SQL = finding("F2", "sql_concat", 10)
SHELL = finding("F3", "shell_injection", 18)


class PlanModel(DecisionModel):
    """Plays a fixed list of actions per finding id, and records what it saw."""

    def __init__(self, plans):
        self.plans = plans
        self.seen = []

    def decide(self, state):
        fid = state["finding"]["id"]
        if not state["observations"]:  # first step for this finding
            self.seen.append(fid)
        return self.plans[fid][len(state["observations"])]


def read(start=1, end=10):
    return {"kind": "tool", "name": "read_snippet",
            "args": {"file_path": LOGIN, "start_line": start, "end_line": end}}


def diff(start, end, replacement):
    return {"kind": "tool", "name": "make_diff",
            "args": {"file_path": LOGIN, "start_line": start, "end_line": end, "replacement": replacement}}


def proposed(fid, start, end, replacement, **extra):
    return {"kind": "final", "text": "done", "proposal": {
        "finding_id": fid, "status": "proposed", "start_line": start, "end_line": end,
        "replacement": replacement, "explanation": "use a parameter", **extra}}


def skipped(fid, explanation):
    return {"kind": "final", "text": "done",
            "proposal": {"finding_id": fid, "status": "skipped", "explanation": explanation}}


SQL_FIX = '    return conn.execute("SELECT * FROM users WHERE name = ?", (username,)).fetchone()'


def fix(model, *findings):
    return Developer(model).fix(report(*findings))


# ---------- the scripted developer ----------

def test_scripted_fixes_all_three_rules_of_login():
    run = fix(ScriptedDeveloperModel(), SECRET, SQL, SHELL)
    proposals = run["result"]["proposals"]

    assert run["status"] == "final"
    assert run["result"]["status"] == "fixes"
    assert [(p["finding_id"], p["status"]) for p in proposals] == [
        ("F1", "proposed"), ("F2", "proposed"), ("F3", "proposed")]
    secret, sql, shell = (p["diff"].splitlines() for p in proposals)
    assert "+import os" in secret
    assert '-DB_PASSWORD = "hunter2"' in secret
    assert '+DB_PASSWORD = os.environ.get("DB_PASSWORD", "")' in secret
    # The query line above the execute() call goes away with the ? parameter.
    assert "-    query = \"SELECT * FROM users WHERE name = '\" + username + \"'\"" in sql
    assert "+" + SQL_FIX in sql
    assert '+    subprocess.run(["cp", "users.db", target])' in shell
    assert all(p["explanation"] for p in proposals)


def test_scripted_uses_one_line_when_os_is_already_imported(tmp_path):
    (tmp_path / "app.py").write_text('import os\n\napi_key = "abc"\n')
    developer = Developer(ScriptedDeveloperModel(), project_root=tmp_path)

    result = developer.fix({"file": "app.py", "findings": [finding("F1", "hardcoded_secret", 3)]})["result"]

    assert result["proposals"][0]["start_line"] == 3
    assert result["proposals"][0]["replacement"] == 'api_key = os.environ.get("API_KEY", "")'


def scripted_fix_one(tmp_path, source, rule, line):
    """The scripted developer's proposal for one finding in a file app.py with the given source."""
    (tmp_path / "app.py").write_text(source, encoding="utf-8")
    developer = Developer(ScriptedDeveloperModel(), project_root=tmp_path)
    return developer.fix({"file": "app.py", "findings": [finding("F1", rule, line)]})["result"]["proposals"][0]


def test_scripted_fixes_the_injection_sample_within_the_developer_limits():
    developer = Developer(ScriptedDeveloperModel())
    result = developer.fix({"file": "samples/injection.py", "findings": [finding("F1", "shell_injection", 9)]})
    [proposal] = result["result"]["proposals"]

    assert proposal["status"] == "proposed"
    # One hunk from "import os" (line 3) to the finding (line 9): 7 original lines, 8 new ones.
    assert (proposal["start_line"], proposal["end_line"]) == (3, 9)
    assert proposal["replacement"].splitlines()[:2] == ["import subprocess", "import os"]
    assert proposal["replacement"].splitlines()[-1] == '    subprocess.run(["ping", "-c", "1", host])'


def test_scripted_sql_fix_handles_an_f_string_on_the_execute_line(tmp_path):
    source = "def find(conn, name):\n    return conn.execute(f\"SELECT * FROM t WHERE name = '{name}'\")\n"

    proposal = scripted_fix_one(tmp_path, source, "sql_concat", 2)

    assert proposal["status"] == "proposed"
    assert proposal["replacement"] == '    return conn.execute("SELECT * FROM t WHERE name = ?", (name,))'


@pytest.mark.parametrize("source, rule, line", [
    # context_far.py: the command is a variable, there are no words to split.
    ("import subprocess\n\ndef run(command):\n    subprocess.run(command, shell=True)\n", "shell_injection", 4),
    # The variable is glued to other text, so it is not a word of its own.
    ("import subprocess\n\ndef run(x):\n    subprocess.run('ls --dir=' + x, shell=True)\n", "shell_injection", 4),
    # Shell characters in the literal: splitting on spaces would change the command.
    ("import subprocess\n\ndef run(x):\n    subprocess.run('ls ' + x + ' | wc', shell=True)\n", "shell_injection", 4),
    # The os.system() result is used: subprocess.run() returns something else.
    ("import os\n\ndef run(x):\n    return os.system('ping ' + x)\n", "shell_injection", 4),
    # The query is built far from the execute() call.
    ("def find(conn, x):\n    q = 'SELECT ' + x\n    print(q)\n    return conn.execute(q)\n", "sql_concat", 4),
])
def test_scripted_skips_a_shape_it_cannot_fix_safely_and_says_why(tmp_path, source, rule, line):
    proposal = scripted_fix_one(tmp_path, source, rule, line)

    assert proposal["status"] == "skipped"
    assert proposal["explanation"]


def test_scripted_still_skips_a_bandit_only_rule():
    run = fix(ScriptedDeveloperModel(), finding("F1", "B307", 5))

    [proposal] = run["result"]["proposals"]
    assert proposal["status"] == "skipped"
    assert "not B307" in proposal["explanation"]


# ---------- a valid LLM-style flow ----------

def test_read_then_diff_then_final_proposed():
    model = PlanModel({"F2": [read(8, 10), diff(10, 10, SQL_FIX), proposed("F2", 10, 10, SQL_FIX, diff="evil")]})

    run = fix(model, SQL)
    proposal = run["result"]["proposals"][0]

    assert run["status"] == "final"
    assert proposal["status"] == "proposed"
    assert proposal["diff"] != "evil"  # the app made the diff itself
    assert "+" + SQL_FIX in proposal["diff"].splitlines()


def test_each_proposal_is_a_separate_diff_against_the_original():
    model = PlanModel({
        "F1": [proposed("F1", 5, 5, 'DB_PASSWORD = ""')],
        "F2": [proposed("F2", 10, 10, SQL_FIX)],
    })

    proposals = fix(model, SECRET, SQL)["result"]["proposals"]

    assert 'DB_PASSWORD = ""' not in proposals[1]["diff"]
    assert '-    return conn.execute(query).fetchone()' in proposals[1]["diff"].splitlines()


# ---------- the application rejects bad proposals ----------

@pytest.mark.parametrize("bad_final, problem", [
    (proposed("F2", 22, 22, "x = 1"), "lines from the finding"),
    (proposed("F2", 10, 10, "    return conn.execute(("), "syntax_error"),
    (proposed("F2", 1, 16, "x = 1"), "change_too_large"),
    (proposed("F2", 10, 10, "    return conn.execute(query).fetchone()"), "empty_change"),
    (proposed("F9", 10, 10, SQL_FIX), "expected 'F2'"),
    (proposed("F2", "10", 10, SQL_FIX), "int start_line"),
    (skipped("F2", "   "), "needs an explanation"),
    ({"kind": "final", "text": "done", "proposal": {"finding_id": "F2", "status": "maybe", "explanation": "x"}},
     "bad proposal status"),
    ({"kind": "final", "text": "done"}, "no proposal"),
])
def test_bad_proposal_is_invalid_action(bad_final, problem):
    run = fix(PlanModel({"F2": [bad_final, bad_final]}), SQL)

    assert run["status"] == "invalid_action"
    assert run["runs"][0]["status"] == "invalid_action"
    assert run["result"]["proposals"] == []
    assert problem in run["result"]["error"]


def test_one_bad_finding_does_not_stop_the_others():
    model = PlanModel({"F1": [skipped("F1", "")], "F2": [proposed("F2", 10, 10, SQL_FIX)]})

    run = fix(model, SECRET, SQL)

    assert run["status"] == "invalid_action"
    assert run["result"]["status"] == "fixes"
    assert [p["finding_id"] for p in run["result"]["proposals"]] == ["F2"]
    assert run["result"]["error"].startswith("F1: invalid_action")


def test_developer_cannot_call_analyze_code():
    model = PlanModel({"F2": [{"kind": "tool", "name": "analyze_code", "args": {"file_path": LOGIN}},
                              skipped("F2", "could not analyze")]})

    run = fix(model, SQL)

    assert run["runs"][0]["trace"][0]["observation"] == failure("tool_not_allowed", 0)


def test_budget_is_fresh_for_each_finding():
    reads = [read(1, end) for end in (2, 3, 4, 5)]  # four different reads: the same read again is loop_detected
    model = PlanModel({"F1": reads + [skipped("F1", "done")], "F2": reads + [skipped("F2", "done")]})

    run = fix(model, SECRET, SQL)

    assert run["status"] == "final"
    assert [len(r["trace"]) for r in run["runs"]] == [5, 5]


# ---------- what reaches the developer ----------

def test_false_positive_findings_never_reach_the_developer():
    model = PlanModel({"F2": [skipped("F2", "not now")]})

    fix(model, finding("F1", "hardcoded_secret", 5, verdict="false_positive"), SQL)

    assert model.seen == ["F2"]


def test_no_real_findings_gives_no_fixes():
    run = fix(PlanModel({}), finding("F1", "hardcoded_secret", 5, verdict="false_positive"))

    assert run["result"] == {"file": LOGIN, "status": "no_fixes", "proposals": [], "error": None}


def test_developer_does_not_change_the_file():
    path = config.PROJECT_ROOT / LOGIN
    before = hashlib.sha256(path.read_bytes()).hexdigest()

    fix(ScriptedDeveloperModel(), SECRET, SQL, SHELL)

    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
