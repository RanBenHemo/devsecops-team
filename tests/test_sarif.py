"""The .sarif file of main.py review (reports.build_sarif): the same report in the SARIF 2.1.0 format."""

import copy
import json

import pytest

import config
import reports
from main import main

LEVELS = {"none", "note", "warning", "error"}  # the values the standard allows


def finding(finding_id="F1", line=10, cwe="CWE-89", rule="sql_concat", verdict="real", reason="user input in SQL"):
    return {"id": finding_id, "line": line, "cwe": cwe, "rule": rule, "verdict": verdict, "reason": reason,
            "sources": [{"tool": "analyze_code", "rule": rule}]}


def report(findings=(), cards=(), status="complete", stop_reason=None, not_done=(), file="samples/login.py"):
    return {"run_id": "abcd1234", "file": file, "sha256": "0" * 64, "created": "2026-12-22T23:00:00",
            "status": status, "findings": list(findings), "cards": list(cards), "not_done": list(not_done),
            "stop_reason": stop_reason, "model_requests": {}}


def run_of(sarif):
    [run] = sarif["runs"]
    return run


def check_required_keys(sarif):
    """What the standard requires, and what GitHub code scanning needs to show a result."""
    assert sarif["version"] == "2.1.0" and sarif["$schema"].endswith("sarif-schema-2.1.0.json")
    run = run_of(sarif)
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


# ---------- a real review ----------

def test_a_review_also_writes_a_valid_sarif_file(capsys):
    code = main(["review", "samples/login.py"])
    output = json.loads(capsys.readouterr().out)
    [path] = config.REPORTS_DIR.glob("*.sarif")
    sarif = json.loads(path.read_text(encoding="utf-8"))

    assert code == 1  # the same exit code as before: the file is output only
    assert output["report_files"]["sarif"].endswith(path.name)
    assert path.stem == next(config.REPORTS_DIR.glob("*.json")).stem
    check_required_keys(sarif)
    run = run_of(sarif)
    assert run["invocations"] == [{"executionSuccessful": True}]
    assert run["properties"] == {"run_id": output["run_id"], "status": output["status"], "sha256": output["sha256"]}
    status = {card["id"]: card["status"] for card in output["cards"]}
    assert output["findings"]
    assert [(r["properties"]["id"], r["ruleId"], r["locations"][0]["physicalLocation"]["region"]["startLine"],
             r["properties"]["card_status"]) for r in run["results"]] == [
        (f["id"], f"{f['cwe']}/{f['rule']}", f["line"], status[f["id"]]) for f in output["findings"]]
    assert {r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] for r in run["results"]} == {
        "samples/login.py"}


def test_a_clean_file_has_no_results_and_a_successful_run(capsys):
    assert main(["review", "samples/clean.py"]) == 0
    [path] = config.REPORTS_DIR.glob("*.sarif")
    sarif = json.loads(path.read_text(encoding="utf-8"))

    check_required_keys(sarif)
    assert run_of(sarif)["results"] == [] and run_of(sarif)["invocations"] == [{"executionSuccessful": True}]


def test_a_file_that_cannot_be_scanned_is_a_failed_run_not_a_clean_one(capsys):
    assert main(["review", "samples/syntax_error.py"]) == 2
    [path] = config.REPORTS_DIR.glob("*.sarif")
    sarif = json.loads(path.read_text(encoding="utf-8"))

    check_required_keys(sarif)
    [invocation] = run_of(sarif)["invocations"]
    assert run_of(sarif)["results"] == [] and invocation["executionSuccessful"] is False
    [note] = invocation["toolExecutionNotifications"]
    assert note["level"] == "error" and "all findings" in note["message"]["text"]


def test_apply_does_not_accept_the_sarif_file(capsys):
    main(["review", "samples/login.py"])
    files = json.loads(capsys.readouterr().out)["report_files"]

    assert main(["apply", files["sarif"], "--ids", "F1"]) == 3
    assert "refused" in capsys.readouterr().out


# ---------- build_sarif ----------

def test_a_false_positive_is_kept_but_suppressed_with_the_reason():
    dismissed = finding("F2", 5, "CWE-798", "hardcoded_secret", "false_positive", "a test value")
    sarif = reports.build_sarif(report([finding(), dismissed], [{"id": "F1", "status": "ready"}]))

    check_required_keys(sarif)
    real, false_positive = run_of(sarif)["results"]
    assert real["suppressions"] == [] and real["properties"]["card_status"] == "ready"
    assert false_positive["properties"]["verdict"] == "false_positive"
    assert false_positive["properties"]["card_status"] is None
    # No "status": a human did not accept it, only the model said so.
    assert false_positive["suppressions"] == [
        {"kind": "external", "justification": "pen_tester (AI model): a test value"}]


def test_a_partial_run_keeps_its_findings_and_says_what_was_not_done():
    sarif = reports.build_sarif(report([finding()], status="partial", stop_reason="developer: timeout", not_done=["F1"]))

    check_required_keys(sarif)
    [invocation] = run_of(sarif)["invocations"]
    assert invocation["executionSuccessful"] is False and len(run_of(sarif)["results"]) == 1
    assert invocation["toolExecutionNotifications"][0]["message"]["text"] == (
        "The review ended as partial: developer: timeout. Not done: F1.")


def test_a_run_without_a_file_is_still_a_valid_file():
    sarif = reports.build_sarif(report(status="error", stop_reason="no file", not_done=["all findings"], file=None))

    check_required_keys(sarif)
    assert run_of(sarif)["results"] == []


def test_the_reason_cannot_add_a_placeholder_or_a_link():
    reason = 'f"SELECT {name}" see [here](http://example.test)'
    [result] = run_of(reports.build_sarif(report([finding(reason=reason)])))["results"]

    assert result["message"]["text"] == 'f"SELECT {{name}}" see [here] (http://example.test)'


@pytest.mark.parametrize("name, uri", [
    ("samples/my file.py", "samples/my%20file.py"),
    ("samples/../samples/login.py", "samples/login.py"),
    ("samples/קובץ.py", "samples/%D7%A7%D7%95%D7%91%D7%A5.py"),
])
def test_the_location_is_a_valid_uri_inside_the_project(name, uri):
    [result] = run_of(reports.build_sarif(report([finding()], file=name)))["results"]
    assert result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == uri


def test_a_rule_appears_once_and_an_unknown_cwe_has_no_link():
    findings = [finding("F1", 3), finding("F2", 9), finding("F3", 12, "CWE-unknown", "B999", reason="")]
    sarif = reports.build_sarif(report(findings))

    check_required_keys(sarif)
    sql, unknown = run_of(sarif)["tool"]["driver"]["rules"]
    assert sql["helpUri"] == "https://cwe.mitre.org/data/definitions/89.html"
    assert unknown["id"] == "CWE-unknown/B999" and "helpUri" not in unknown
    assert run_of(sarif)["results"][2]["message"]["text"] == "B999"  # no reason: the rule name


def test_building_the_file_does_not_change_the_report():
    original = report([finding()], [{"id": "F1", "status": "needs_you"}])
    before = copy.deepcopy(original)

    reports.build_sarif(original)
    assert original == before
