"""extras/sarif.py, an extension: a finished review report in the SARIF 2.1.0 format.

These tests check the required keys, not the official schema.
The output was checked against the official schema by hand on 28.12.2026.
"""

import copy
import json
import subprocess
import sys

import pytest

import config
from extras import sarif
from main import main

LEVELS = {"none", "note", "warning", "error"}  # the values the standard allows


def finding(finding_id="F1", line=10, cwe="CWE-89", rule="sql_concat", verdict="real", reason="user input in SQL"):
    return {"id": finding_id, "line": line, "cwe": cwe, "rule": rule, "verdict": verdict, "reason": reason,
            "sources": [{"tool": "analyze_code", "rule": rule}]}


def report(findings=(), cards=(), status="complete", stop_reason=None, not_done=(), file="samples/login.py"):
    return {"run_id": "abcd1234", "file": file, "sha256": "0" * 64, "created": "2026-12-22T23:00:00",
            "status": status, "findings": list(findings), "cards": list(cards), "not_done": list(not_done),
            "stop_reason": stop_reason, "model_requests": {}}


def run_of(output):
    [run] = output["runs"]
    return run


def check_required_keys(output):
    """What the standard requires, and what GitHub code scanning needs to show a result."""
    assert output["version"] == "2.1.0" and output["$schema"].endswith("sarif-schema-2.1.0.json")
    run = run_of(output)
    assert run["tool"]["driver"]["name"]
    assert isinstance(run["results"], list)  # null would mean that the analysis never started
    assert all(isinstance(i["executionSuccessful"], bool) for i in run["invocations"])
    rule_ids = [rule["id"] for rule in run["tool"]["driver"]["rules"]]
    assert len(rule_ids) == len(set(rule_ids))
    for rule in run["tool"]["driver"]["rules"]:
        assert rule["shortDescription"]["text"] and rule["fullDescription"]["text"] and rule["help"]["text"]
    for result in run["results"]:
        assert result["message"]["text"] and result["level"] in LEVELS and result["ruleId"] in rule_ids
        [location] = result["locations"]
        assert location["physicalLocation"]["artifactLocation"]["uri"]
        assert location["physicalLocation"]["region"]["startLine"] >= 1
        assert isinstance(result["suppressions"], list)  # in every result or in none


# ---------- a real review, and then the command ----------

def review_then_sarif(file, exit_code):
    """Run main.py review, then the command on its report. Returns (the report, the SARIF)."""
    assert main(["review", file]) == exit_code
    [json_path] = config.REPORTS_DIR.glob("*.json")
    before = json_path.read_bytes()
    assert list(config.REPORTS_DIR.glob("*.sarif")) == []  # the review itself writes no SARIF

    assert sarif.main([str(json_path)]) == 0
    assert json_path.read_bytes() == before  # the report is only read
    return json.loads(before), json.loads(json_path.with_suffix(".sarif").read_text(encoding="utf-8"))


def test_the_command_writes_the_findings_of_a_real_review(capsys):
    report, output = review_then_sarif("samples/login.py", exit_code=1)

    check_required_keys(output)
    run = run_of(output)
    assert run["invocations"] == [{"executionSuccessful": True}]
    assert run["properties"] == {"run_id": report["run_id"], "status": report["status"], "sha256": report["sha256"]}
    status = {card["id"]: card["status"] for card in report["cards"]}
    assert len(report["findings"]) == 3
    assert [(r["properties"]["id"], r["ruleId"], r["locations"][0]["physicalLocation"]["region"]["startLine"],
             r["properties"]["card_status"]) for r in run["results"]] == [
        (f["id"], f"{f['cwe']}/{f['rule']}", f["line"], status[f["id"]]) for f in report["findings"]]
    assert {r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] for r in run["results"]} == {
        "samples/login.py"}
    assert "(3 findings, review status: complete)" in capsys.readouterr().out


def test_a_clean_file_has_no_results_and_a_successful_run():
    _, output = review_then_sarif("samples/clean.py", exit_code=0)

    check_required_keys(output)
    assert run_of(output)["results"] == [] and run_of(output)["invocations"] == [{"executionSuccessful": True}]


def test_a_file_that_cannot_be_scanned_is_a_failed_run_not_a_clean_one():
    _, output = review_then_sarif("samples/syntax_error.py", exit_code=2)

    check_required_keys(output)
    [invocation] = run_of(output)["invocations"]
    assert run_of(output)["results"] == [] and invocation["executionSuccessful"] is False
    [note] = invocation["toolExecutionNotifications"]
    assert note["level"] == "error" and "all findings" in note["message"]["text"]


def test_the_command_runs_as_a_script(tmp_path):
    path = saved(tmp_path, report([finding()]))
    done = subprocess.run([sys.executable, "extras/sarif.py", str(path)], cwd=config.PROJECT_ROOT,
                          capture_output=True, text=True, encoding="utf-8", timeout=60)

    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("written: ") and path.with_suffix(".sarif").is_file()


# ---------- a report the command cannot use ----------

def saved(folder, data, name="report.json"):
    path = folder / name
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def without(data, field):
    return {key: value for key, value in data.items() if key != field}


@pytest.mark.parametrize("data, reason", [
    ("{not json", "not valid JSON"),
    ([], "not a review report"),
    ({"version": "2.1.0", "runs": []}, "not a review report"),
    (without(report(), "findings"), "older version"),
    (without(report(), "sha256"), "has no sha256"),
    (report([without(finding(), "verdict")]), "a finding has a missing field"),
    (report([finding(line="10")]), "must be a number"),
    (report([finding(line=0)]), "must be a number"),
    (report([finding(cwe=None)]), "must be text"),
    (report([finding()], file=None), "no file"),
    (report(cards=[{"id": "F1"}]), "a card has no id or status"),
], ids=["bad json", "a list", "another json", "old report", "no sha256", "no verdict", "text line", "line 0",
        "no cwe", "no file", "bad card"])
def test_a_report_that_cannot_be_used_is_refused_and_nothing_is_written(tmp_path, capsys, data, reason):
    path = saved(tmp_path, data)

    assert sarif.main([str(path)]) == 2
    out = capsys.readouterr().out
    assert out.startswith("refused: ") and reason in out
    assert not path.with_suffix(".sarif").exists()


def test_a_missing_file_and_another_file_type_are_refused(tmp_path, capsys):
    other = saved(tmp_path, report(), name="report.sarif")
    before = other.read_bytes()

    assert sarif.main([str(tmp_path / "missing.json")]) == 2
    assert sarif.main([str(other)]) == 2
    assert other.read_bytes() == before and "expected the .json file" in capsys.readouterr().out


def test_an_unknown_status_is_not_a_successful_run():
    [invocation] = run_of(sarif.build_sarif(report(status="something new")))["invocations"]
    assert invocation["executionSuccessful"] is False


def test_apply_does_not_accept_the_sarif_file(tmp_path, capsys):
    path = saved(tmp_path, report([finding()]))
    assert sarif.main([str(path)]) == 0

    assert main(["apply", str(path.with_suffix(".sarif")), "--ids", "F1"]) == 3
    assert "refused" in capsys.readouterr().out


# ---------- build_sarif ----------

def test_a_false_positive_is_kept_but_suppressed_with_the_reason():
    dismissed = finding("F2", 5, "CWE-798", "hardcoded_secret", "false_positive", "a test value")
    output = sarif.build_sarif(report([finding(), dismissed], [{"id": "F1", "status": "ready"}]))

    check_required_keys(output)
    real, false_positive = run_of(output)["results"]
    assert real["suppressions"] == [] and real["properties"]["card_status"] == "ready"
    assert false_positive["properties"]["verdict"] == "false_positive"
    assert false_positive["properties"]["card_status"] is None
    # No "status": a human did not accept it, only the model said so.
    assert false_positive["suppressions"] == [
        {"kind": "external", "justification": "pen_tester (AI model): a test value"}]


def test_a_partial_run_keeps_its_findings_and_says_what_was_not_done():
    output = sarif.build_sarif(report([finding()], status="partial", stop_reason="developer: timeout", not_done=["F1"]))

    check_required_keys(output)
    [invocation] = run_of(output)["invocations"]
    assert invocation["executionSuccessful"] is False and len(run_of(output)["results"]) == 1
    assert invocation["toolExecutionNotifications"][0]["message"]["text"] == (
        "The review ended as partial: developer: timeout. Not done: F1.")


def test_a_run_without_a_file_is_still_a_valid_file():
    output = sarif.build_sarif(report(status="error", stop_reason="no file", not_done=["all findings"], file=None))

    check_required_keys(output)
    assert run_of(output)["results"] == []


def test_the_reason_cannot_add_a_placeholder_or_a_link():
    reason = 'f"SELECT {name}" see [here](http://example.test)'
    [result] = run_of(sarif.build_sarif(report([finding(reason=reason)])))["results"]

    assert result["message"]["text"] == 'f"SELECT {{name}}" see [here] (http://example.test)'


@pytest.mark.parametrize("name, uri", [
    ("samples/my file.py", "samples/my%20file.py"),
    ("samples/../samples/login.py", "samples/login.py"),
    ("samples/קובץ.py", "samples/%D7%A7%D7%95%D7%91%D7%A5.py"),
])
def test_the_location_is_a_valid_uri_inside_the_project(name, uri):
    [result] = run_of(sarif.build_sarif(report([finding()], file=name)))["results"]
    assert result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == uri


def test_a_rule_appears_once_and_an_unknown_cwe_has_no_link():
    findings = [finding("F1", 3), finding("F2", 9), finding("F3", 12, "CWE-unknown", "B999", reason="")]
    output = sarif.build_sarif(report(findings))

    check_required_keys(output)
    sql, unknown = run_of(output)["tool"]["driver"]["rules"]
    assert sql["helpUri"] == "https://cwe.mitre.org/data/definitions/89.html"
    assert unknown["id"] == "CWE-unknown/B999" and "helpUri" not in unknown
    assert run_of(output)["results"][2]["message"]["text"] == "B999"  # no reason: the rule name


def test_building_the_file_does_not_change_the_report():
    original = report([finding()], [{"id": "F1", "status": "needs_you"}])
    before = copy.deepcopy(original)

    sarif.build_sarif(original)
    assert original == before
