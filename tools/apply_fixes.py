"""main.py apply: write chosen ready fixes from a review report into the file.

Run only by a human; no agent can call it (its contract in tools/contracts.py
allows no agent, and main.py checks that contract before calling). Nothing
is written unless every check passes on a combined copy in WORK_DIR first, and
nothing is ever committed. The write is atomic: a temporary file, then os.replace.
"""

import difflib
import json
import os
from pathlib import Path

import config
import reports
from tools import registry
from tools.patch_tools import apply_changes
from tools.verify_tools import failed_checks
from tools.workspace import create_combined_copy, remove_copy, resolve_in_project


def apply_report(report_path, ids):
    """Returns {"ok": True, "file", "ids", "diff"} or {"ok": False, "reason"}."""
    try:
        report = json.loads(Path(report_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _refuse(f"cannot read the report {report_path}")
    problem = _report_problem(report)
    if problem:
        return _refuse(f"the report is malformed: {problem}")
    cards = {card["id"]: card for card in report["cards"]}
    if not ids:
        return _refuse("no ids were chosen")
    for card_id in ids:
        if card_id not in cards:
            return _refuse(f"{card_id} is not in the report")
        if cards[card_id].get("status") != "ready":
            return _refuse(f"{card_id} is not ready (status {cards[card_id].get('status')})")
        level = cards[card_id].get("proof_level", "full")  # a report from before step 38 has no level
        if level != "full":
            return _refuse(f"{card_id} has no full proof (proof_level {level})")
        problem = _card_problem(cards[card_id])
        if problem:
            return _refuse(f"{card_id} is malformed: {problem}")
    chosen = sorted((cards[card_id] for card_id in ids), key=lambda card: card["change"]["start_line"])

    source = resolve_in_project(report["file"])
    if source is None or not source.is_file():
        return _refuse(f"{report['file']} is not a file inside the project")
    if reports.file_sha256(source) != report["sha256"]:
        return _refuse("the file changed since the review (its sha256 differs from the report)")
    for earlier, later in zip(chosen, chosen[1:]):
        if later["change"]["start_line"] <= earlier["change"]["end_line"]:
            return _refuse(f"{earlier['id']} and {later['id']} change overlapping lines")

    change = apply_changes(source, [(c["change"]["start_line"], c["change"]["end_line"], c["change"]["replacement"])
                                    for c in chosen])
    if not change["ok"]:
        return _refuse(f"the changes cannot be applied together: {change['error']}")

    problems = _check_combined(report["file"], chosen)
    if problems:
        return _refuse("the combined copy failed its checks: " + "; ".join(problems))
    if reports.file_sha256(source) != report["sha256"]:  # changed while the checks ran
        return _refuse("the file changed during the checks")

    if not write_atomically(source, "".join(change["patched"])):
        return _refuse(f"could not write the file after {config.MAX_ATTEMPTS} attempts; it was not changed")
    diff ="".join(difflib.unified_diff(change["lines"], change["patched"],
                                        fromfile=f"a/{report['file']}", tofile=f"b/{report['file']}"))
    return {"ok": True, "file": report["file"], "ids": [c["id"] for c in chosen], "diff": diff}


def write_atomically(path, text):
    """Write a temporary file next to path, then os.replace it over path in one move.

    A failed write never leaves half a file. An OSError is temporary, so it is tried
    again, up to MAX_ATTEMPTS. Returns True when the file was written.
    """
    temp = path.with_name(f".{path.name}.apply-tmp")
    for attempt in range(1, config.MAX_ATTEMPTS + 1):
        try:
            temp.write_text(text, encoding="utf-8", newline="")
            os.replace(temp, path)
            return True
        except OSError:
            if attempt < config.MAX_ATTEMPTS:
                registry.sleep(registry.RETRY_WAITS[attempt - 1])
    try:
        temp.unlink(missing_ok=True)  # our own temporary file, never the target
    except OSError:
        pass
    return False


def _check_combined(file_path, chosen):
    """rescan, ALL works tests and the attack tests of the chosen rules, on one copy with every change."""
    fixes = [({"rule": c["rule"], "line": c["line"], "sources": c.get("sources", [])}, c["change"]) for c in chosen]
    copy = create_combined_copy(file_path, fixes)
    if not copy["ok"]:
        return [f"could not make the combined copy: {copy['error']}"]
    try:
        scan = registry.call_tool("rescan", {"copy_id": copy["copy_id"]})  # with retries
        tests = registry.call_tool("run_behavior_tests", {"copy_id": copy["copy_id"]})
    finally:
        remove_copy(copy["copy_id"])
    checks = {"closed": None, "new_findings": None, "works": "not_run", "attack": "not_run", "errors": []}
    for name, result in (("rescan", scan), ("run_behavior_tests", tests)):
        if not result["ok"]:
            checks["errors"].append(f"{name}: {result['error']}")
    if scan["ok"]:
        checks["closed"], checks["new_findings"] = scan["closed"], scan["new_findings"]
    if tests["ok"]:
        checks["works"], checks["attack"] = tests["works"], tests["attack"]
    return failed_checks(checks)


def _report_problem(report):
    """What is wrong with the report's shape, or None. A hand-edited report is refused, never a crash."""
    if not isinstance(report, dict):
        return "it is not a JSON object"
    if not isinstance(report.get("file"), str) or not isinstance(report.get("sha256"), str):
        return "file and sha256 must be strings"
    cards = report.get("cards")
    if not isinstance(cards, list) or not all(isinstance(c, dict) and isinstance(c.get("id"), str) for c in cards):
        return "cards must be a list of objects with a string id"
    return None


def _card_problem(card):
    """What is wrong with a chosen card's fields, or None."""
    change = card.get("change")
    if not isinstance(change, dict):
        return "it has no change"
    if (type(change.get("start_line")) is not int or type(change.get("end_line")) is not int
            or not isinstance(change.get("replacement"), str)):
        return "change needs int start_line, int end_line and str replacement"
    if not isinstance(card.get("rule"), str) or type(card.get("line")) is not int:
        return "it needs a string rule and an int line"
    sources = card.get("sources", [])
    if not isinstance(sources, list) or not all(isinstance(s, dict) and isinstance(s.get("rule"), str) for s in sources):
        return "sources must be a list of objects with a string rule"
    return None


def _refuse(reason):
    return {"ok": False, "reason": reason}
