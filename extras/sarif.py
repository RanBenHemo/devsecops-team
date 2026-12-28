"""An extension, not part of the core: a finished review report in the SARIF 2.1.0 format.

SARIF is a standard format for the findings of security tools, so other tools can read them.
This command reads a report that main.py review already wrote, and writes a .sarif file with
the same name next to it. It only copies: it makes no decision, calls no model and does not
change the report. No core file imports it.

Run from the project root:
    .venv\\Scripts\\python.exe extras/sarif.py reports/<name>.json      (Windows)
    python extras/sarif.py reports/<name>.json                          (macOS / Linux / Colab)

Exit codes: 0 the file was written, 2 the report cannot be used (nothing is written).
"""

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # so "import reports" works when the script is run directly
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from reports import FINDING_FIELDS, PROBLEMS  # noqa: E402

SCHEMA = "https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json"
FINISHED = ("complete", "no_findings")  # the report statuses of a review that checked everything


# ---------- reading the report ----------

def read_report(path):
    """The report as a dict. Raises ValueError, with the reason, if it is not a usable review report."""
    path = Path(path)
    if path.suffix != ".json":
        raise ValueError("expected the .json file of a review report")
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("the file is missing or is not valid JSON") from None
    problem = report_problem(report)
    if problem:
        raise ValueError(problem)
    return report


def report_problem(report):
    """What is wrong with the report, or None."""
    if not isinstance(report, dict) or not isinstance(report.get("cards"), list) or "status" not in report:
        return "this is not a review report"
    if "findings" not in report:
        # Without this check, an old report would look like a file with no problems.
        return "this report is from an older version and has no list of findings: run the review again"
    for field in ("run_id", "file", "sha256", "stop_reason", "not_done"):
        if field not in report:
            return f"the report has no {field}"
    if not isinstance(report["findings"], list) or not isinstance(report["not_done"], list):
        return "findings and not_done must be lists"
    for finding in report["findings"]:
        if not isinstance(finding, dict) or any(field not in finding for field in FINDING_FIELDS):
            return "a finding has a missing field"
        if type(finding["line"]) is not int or finding["line"] < 1:
            return "the line of a finding must be a number from 1"
        if not isinstance(finding["cwe"], str) or not isinstance(finding["rule"], str):
            return "the cwe and the rule of a finding must be text"
    if report["findings"] and not isinstance(report["file"], str):
        return "the report has findings but no file"
    if any(not isinstance(card, dict) or "id" not in card or "status" not in card for card in report["cards"]):
        return "a card has no id or status"
    return None


# ---------- building the SARIF ----------

def text(value):
    """A SARIF message. The standard gives { } and [text](link) a meaning, and the reason is the model's text."""
    return {"text": str(value).replace("{", "{{").replace("}", "}}").replace("](", "] (")}


def file_uri(file_path):
    """The file as a URI relative to the project, with / also on Windows."""
    path = (Path(config.PROJECT_ROOT) / file_path).resolve()
    try:
        return quote(path.relative_to(Path(config.PROJECT_ROOT).resolve()).as_posix())
    except ValueError:
        return path.as_uri()


def rule_id(finding):
    return f"{finding['cwe']}/{finding['rule']}"


def sarif_rule(finding):
    problem = PROBLEMS.get(finding["rule"], f"{finding['rule']} ({finding['cwe']})")
    rule = {"id": rule_id(finding), "name": finding["rule"],
            "shortDescription": text(problem), "fullDescription": text(problem), "help": text(problem)}
    number = finding["cwe"].removeprefix("CWE-")
    if number.isdigit():  # Bandit may give no CWE: "CWE-unknown"
        rule["helpUri"] = f"https://cwe.mitre.org/data/definitions/{number}.html"
    return rule


def sarif_result(finding, uri, card_status):
    # The standard wants suppressions in every result or in none. An empty list means: not suppressed.
    suppressions = []
    if finding["verdict"] == "false_positive":
        # No status: "accepted" would say that a human agreed, and nobody did.
        suppressions = [{"kind": "external", "justification": f"pen_tester (AI model): {finding['reason']}"}]
    return {
        "ruleId": rule_id(finding),
        "level": "warning",  # one level for all: the team does not rate severity
        "message": text(finding["reason"] or finding["rule"]),
        "locations": [{"physicalLocation": {"artifactLocation": {"uri": uri},
                                            "region": {"startLine": finding["line"]}}}],
        "suppressions": suppressions,
        "properties": {"id": finding["id"], "verdict": finding["verdict"], "card_status": card_status,
                       "sources": finding["sources"]},
    }


def build_sarif(report):
    """The finished report as SARIF 2.1.0: one result for each finding."""
    findings = report["findings"]
    card_status = {card["id"]: card["status"] for card in report["cards"]}
    uri = file_uri(report["file"]) if findings else None
    invocation = {"executionSuccessful": report["status"] in FINISHED}
    if not invocation["executionSuccessful"]:
        # Without this, a review that failed looks like a file with no problems.
        message = f"The review ended as {report['status']}: {report['stop_reason'] or 'not everything was checked'}."
        if report["not_done"]:
            message += f" Not done: {', '.join(map(str, report['not_done']))}."
        invocation["toolExecutionNotifications"] = [{"level": "error", "message": text(message)}]
    return {
        "$schema": SCHEMA,
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "DevSecOps Agent Team",
                                "rules": list({rule_id(f): sarif_rule(f) for f in findings}.values())}},
            "invocations": [invocation],
            "results": [sarif_result(f, uri, card_status.get(f["id"])) for f in findings],
            "properties": {"run_id": report["run_id"], "status": report["status"], "sha256": report["sha256"]},
        }],
    }


# ---------- the command ----------

def main(argv=None):
    parser = argparse.ArgumentParser(description="Write a finished review report as a SARIF 2.1.0 file, next to it.")
    parser.add_argument("report", help="a .json report of main.py review, for example reports/<name>.json")
    path = Path(parser.parse_args(argv).report)
    try:
        report = read_report(path)
    except ValueError as error:
        print(f"refused: {path.as_posix()}: {error}")
        return 2
    sarif_path = path.with_suffix(".sarif")
    sarif = build_sarif(report)
    sarif_path.write_text(json.dumps(sarif, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"written: {sarif_path.as_posix()} ({len(sarif['runs'][0]['results'])} findings, "
          f"review status: {report['status']})")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
