"""Decision cards for main.py review: one card per real finding, for a human.

The report is written three times: reports/<file>-<timestamp>-<run_id>.json (read by
apply), .md (read by a person) and .sarif (a standard format, for other tools). It is
the only thing kept after a run, and no model ever reads it back. Cards that need a human come first, then the
ready ones. The report keeps the sha256 of the original file, so apply can
refuse if the file changed since the review.

The report also lists every finding with the pen_tester's verdict and reason. A
false_positive gets no card, so this list is where the human sees what the model dismissed.
"""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import config
from tools.findings import only_bandit

# One plain line per rule, for the person who reads the card.
PROBLEMS = {
    "hardcoded_secret": "סיסמה או מפתח כתובים בתוך הקוד, וכל מי שרואה את הקוד רואה אותם.",
    "sql_concat": "קלט של משתמש מודבק לתוך שאילתת SQL, ולכן קלט מתוחכם יכול לשנות את השאילתה.",
    "shell_injection": "קלט של משתמש מגיע לפקודת shell, ולכן קלט מתוחכם יכול להריץ פקודות אחרות.",
}
STATUS_ORDER = {"needs_you": 0, "ready": 1}
# What the report keeps of each finding (state.Finding).
FINDING_FIELDS = ("id", "line", "cwe", "rule", "verdict", "reason", "sources")
SARIF_SCHEMA = "https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json"
FULL_PROOF = "attack test"
PARTIAL_PROOF = "partial proof: no attack test"
PARTIAL_NOTE = ("הוכחה חלקית: רק Bandit מצא את הממצא הזה, ואין לו טסט התקפה. הבדיקות מראות רק ש־Bandit"
                " כבר לא מדווח עליו ושהקוד עדיין עובד, לא שההתקפה נחסמה. לכן הכרטיס תמיד צריך אותך.")


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_card(file_path, finding, status, attack_before, attempts, notes=()):
    """Build one card. attempts is the finding's history, oldest first:
    [{"number", "proposal" or None, "verification" or None, "feedback"}]. The last one decides."""
    last = attempts[-1] if attempts else {}
    proposal = last.get("proposal") or {}
    verification = last.get("verification") or {}
    failed = attempts[:-1] if status == "ready" else attempts
    checks = {
        "closed": verification.get("closed"),
        "new_findings": verification.get("new_findings"),
        "works": verification.get("works", "not_run"),
        "attack": verification.get("attack", "not_run"),
    }
    change = None
    if proposal.get("status") == "proposed":
        change = {key: proposal[key] for key in ("start_line", "end_line", "replacement")}
    partial = only_bandit(finding)
    if partial:
        notes = [PARTIAL_NOTE, *notes]
    return {
        "id": finding["id"],
        "status": status,
        "cwe": finding["cwe"],
        "rule": finding["rule"],
        "file": file_path,
        "line": finding["line"],
        "sources": finding.get("sources", []),
        "proof": PARTIAL_PROOF if partial else FULL_PROOF,
        "problem": PROBLEMS.get(finding["rule"]) or finding.get("message") or "חולשה שהכלי מצא. קרא את הנימוק.",
        "reason": finding.get("reason", ""),
        "attack": {"before": attack_before, "after": checks["attack"]},
        "change": change,
        "diff": proposal.get("diff"),
        "checks": checks,
        "attempts": len(attempts),
        "failed_attempts": [{"number": a["number"], "feedback": a["feedback"]} for a in failed],
        "look_here": _look_here(status, attack_before, checks, verification, notes, partial),
    }


def _look_here(status, attack_before, checks, verification, notes, partial=False):
    """What a human should check: the tester's note, and what the application could not verify."""
    items = list(notes)
    if verification.get("verdict") == "human" and verification.get("feedback"):
        items.append(f"הערת ה־tester לאדם: {verification['feedback']}")
    if attack_before != "failed" and not partial:  # partial: the note above already says there is no attack test
        items.append(f"טסט ההתקפה לא נכשל על הקובץ המקורי ({attack_before}), ולכן הוא לא מוכיח שהחולשה קיימת.")
    if status == "needs_you":
        for kind in ("works",) if partial else ("works", "attack"):
            if checks[kind] not in ("passed", "not_run"):  # not_run: no proposal reached the tests
                items.append(f"טסטי {kind}: {checks[kind]}.")
    return items


def build_report(file_path, sha256, findings, cards, not_done, stop_reason, status, model_requests, run_id=None):
    ordered = sorted(cards, key=lambda card: (STATUS_ORDER[card["status"]], card["id"]))
    return {
        "run_id": run_id,
        "file": file_path,
        "sha256": sha256,
        "created": datetime.now().isoformat(timespec="seconds"),
        "status": status,
        "findings": [{key: finding.get(key) for key in FINDING_FIELDS} for finding in findings],
        "cards": ordered,
        "not_done": list(not_done),
        "stop_reason": stop_reason,
        "model_requests": model_requests,
    }


def write_report(report):
    """Write the .json, .md and .sarif files. Returns their paths relative to the project."""
    folder = Path(config.REPORTS_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    # The file may be missing, or a human's answer that was not usable: keep only safe characters.
    stem = re.sub(r"[^\w.-]", "_", Path(report["file"]).stem) if report.get("file") else ""
    base = f"{stem or 'no-file'}-{datetime.now():%Y%m%d-%H%M%S}"
    if report.get("run_id"):
        base += f"-{report['run_id']}"  # each run's files carry its run id
    stem, number = base, 1
    while (folder / f"{stem}.json").exists():  # two reviews in the same second
        number += 1
        stem = f"{base}_{number}"
    json_path, md_path = folder / f"{stem}.json", folder / f"{stem}.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(render_markdown(report, _relative(json_path)), encoding="utf-8")
    sarif_path = folder / f"{stem}.sarif"
    sarif_path.write_text(json.dumps(build_sarif(report), indent=2, ensure_ascii=False), encoding="utf-8")
    return {"json": _relative(json_path), "md": _relative(md_path), "sarif": _relative(sarif_path)}


def _relative(path):
    try:
        return path.resolve().relative_to(Path(config.PROJECT_ROOT).resolve()).as_posix()
    except ValueError:
        return str(path)


# ---------- SARIF: the same report in a standard format, for other tools ----------

def _sarif_text(text):
    """A SARIF message. The standard gives { } and [text](link) a meaning, and the reason is the model's text."""
    return {"text": str(text).replace("{", "{{").replace("}", "}}").replace("](", "] (")}


def _sarif_uri(file_path):
    """The file as a URI relative to the project, with / also on Windows."""
    return quote(_relative(Path(config.PROJECT_ROOT) / file_path))


def _sarif_rule(finding):
    problem = PROBLEMS.get(finding["rule"], f"{finding['rule']} ({finding['cwe']})")
    rule = {"id": _rule_id(finding), "name": finding["rule"],
            "shortDescription": _sarif_text(problem), "fullDescription": _sarif_text(problem),
            "help": _sarif_text(problem)}
    number = finding["cwe"].removeprefix("CWE-")
    if number.isdigit():  # Bandit may give no CWE: "CWE-unknown"
        rule["helpUri"] = f"https://cwe.mitre.org/data/definitions/{number}.html"
    return rule


def _rule_id(finding):
    return f"{finding['cwe']}/{finding['rule']}"


def _sarif_result(finding, uri, card_status):
    # The standard wants suppressions in every result or in none. An empty list means: not suppressed.
    suppressions = []
    if finding["verdict"] == "false_positive":
        # No status: "accepted" would say that a human agreed, and nobody did.
        suppressions = [{"kind": "external", "justification": f"pen_tester (AI model): {finding['reason']}"}]
    return {
        "ruleId": _rule_id(finding),
        "level": "warning",  # one level for all: the team does not rate severity
        "message": _sarif_text(finding["reason"] or finding["rule"]),
        "locations": [{"physicalLocation": {"artifactLocation": {"uri": uri},
                                            "region": {"startLine": finding["line"]}}}],
        "suppressions": suppressions,
        "properties": {"id": finding["id"], "verdict": finding["verdict"], "card_status": card_status,
                       "sources": finding["sources"]},
    }


def build_sarif(report):
    """The finished report as SARIF 2.1.0. It only copies: no decision is made here."""
    findings = report["findings"]
    card_status = {card["id"]: card["status"] for card in report["cards"]}
    uri = _sarif_uri(report["file"]) if findings else None
    invocation = {"executionSuccessful": report["status"] not in ("error", "partial")}
    if not invocation["executionSuccessful"]:
        # Without this, a run that failed looks like a file with no problems.
        text = f"The review ended as {report['status']}: {report['stop_reason'] or 'not everything was checked'}."
        if report["not_done"]:
            text += f" Not done: {', '.join(report['not_done'])}."
        invocation["toolExecutionNotifications"] = [{"level": "error", "message": _sarif_text(text)}]
    return {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "DevSecOps Agent Team",
                                "rules": list({_rule_id(f): _sarif_rule(f) for f in findings}.values())}},
            "invocations": [invocation],
            "results": [_sarif_result(f, uri, card_status.get(f["id"])) for f in findings],
            "properties": {"run_id": report["run_id"], "status": report["status"], "sha256": report["sha256"]},
        }],
    }


RESULT_TEXT = {"failed": "נכשל", "passed": "עבר", "not_run": "לא רץ", "not_available": "אין טסט"}


def render_markdown(report, json_path="<report .json>"):
    lines = [
        f"# דוח בדיקה: `{report['file']}`",
        "",
        f"- נוצר: {report['created']}",
        f"- מזהה ריצה (run_id): `{report.get('run_id')}`",
        f"- sha256 של הקובץ המקורי: `{report['sha256']}`",
        f"- מצב: {report['status']}",
    ]
    if report["stop_reason"]:
        lines.append(f"- הריצה נעצרה: {report['stop_reason']}")
    if report["findings"]:
        lines += [""] + _render_findings(report["findings"])
    for status, title in (("needs_you", "צריך אותך"), ("ready", "מוכן להחלה")):
        cards = [c for c in report["cards"] if c["status"] == status]
        lines += ["", f"## {title} ({len(cards)})"]
        for card in cards:
            lines += [""] + _render_card(card)
    if report["not_done"]:
        lines += ["", "## לא נעשה", ""] + [f"- {item}" for item in report["not_done"]]
    ready = [c["id"] for c in report["cards"] if c["status"] == "ready"]
    if ready:
        lines += ["", "## להחלה", "", "רק אחרי שקראת את הכרטיסים:", "",
                  "```", f"main.py apply {json_path} --ids {','.join(ready)}", "```"]
    return "\n".join(lines) + "\n"


def _render_findings(findings):
    """A table of every finding, so a false_positive (which has no card) is not hidden from the human."""
    lines = [f"## כל הממצאים ({len(findings)})", "",
             "ממצא שסומן false_positive לא מקבל כרטיס. כדאי לקרוא את הנימוק שלו.", "",
             "| מזהה | שורה | CWE | חוק | verdict | נימוק ה־pen_tester |", "|---|---|---|---|---|---|"]
    for f in findings:
        cells = (f["id"], f["line"], f["cwe"], f["rule"], f["verdict"], f["reason"])
        lines.append("| " + " | ".join(_cell(value) for value in cells) + " |")
    return lines


def _cell(value):
    """One table cell. The reason is the model's text: a new line or a | must not break the table."""
    return " ".join(str(value).split()).replace("|", "&#124;")


def _render_card(card):
    checks = card["checks"]
    new = checks["new_findings"]
    lines = [
        f"### {card['id']} · {card['cwe']} · {card['rule']}",
        "",
        f"- **מיקום:** `{card['file']}`, שורה {card['line']}",
        "- **נמצא על ידי:** " + (", ".join(f"{s['tool']} ({s['rule']})" for s in card["sources"]) or "-"),
        f"- **הוכחה:** {card['proof']}",
        f"- **הבעיה:** {card['problem']}",
        f"- **נימוק ה־pen_tester:** {card['reason']}",
        f"- **טסט ההתקפה** (נכשל = ההתקפה הצליחה, עבר = ההתקפה נחסמה): "
        f"לפני – {RESULT_TEXT.get(card['attack']['before'], card['attack']['before'])}"
        f" · אחרי – {RESULT_TEXT.get(card['attack']['after'], card['attack']['after'])}",
        f"- **בדיקות:** closed: {checks['closed']} · ממצאים חדשים: {len(new) if new is not None else 'לא נבדק'}"
        f" · works: {checks['works']} · attack: {checks['attack']}",
        f"- **ניסיונות:** {card['attempts']}",
    ]
    for attempt in card["failed_attempts"]:
        lines.append(f"  - ניסיון {attempt['number']} נכשל: {attempt['feedback']}")
    if card["look_here"]:
        lines.append("- **שים לב:**")
        lines += [f"  - {item}" for item in card["look_here"]]
    if card["diff"]:
        lines += ["", "```diff", card["diff"].rstrip("\n"), "```"]
    return lines
