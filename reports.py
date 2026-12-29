"""Decision cards for main.py review: one card per real finding, for a human.

The report is written twice: reports/<file>-<timestamp>-<run_id>.json (read by
apply) and .md (read by a person). It is the only thing kept after a run, and
no model ever reads it back. Cards that need a human come first, then the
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
FULL_PROOF = "attack test"
PARTIAL_PROOF = "no attack test"
PARTIAL_NOTE = ("רק Bandit מצא את הממצא הזה, ואין לו טסט התקפה. גם אם כל הבדיקות עוברות, הן מראות רק ש־Bandit"
                " כבר לא מדווח עליו ושהקוד עדיין עובד, לא שההתקפה נחסמה. לכן הכרטיס תמיד צריך אותך.")

LEVEL_TEXT = {"full": "הוכחה מלאה", "partial": "הוכחה חלקית", "none": "אין הוכחה"}

NO_NOTE = "אין מקור במאגר לחוק הזה"
CITATION_NOTE = "ציטוט מראה באיזה פתק ה־developer השתמש, לא שהתיקון נכון."


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def evidence(attack_before, checks):
    """The five pieces of evidence for a fix, each True or False. They come from the tool results only."""
    return {
        "טסט התקפה שנכשל על הקובץ המקורי": attack_before == "failed",
        "טסט התקפה שעבר אחרי התיקון": checks["attack"] == "passed",
        "חולשה שנסגרה (closed)": checks["closed"] is True,
        "סריקה בלי ממצאים חדשים": checks["new_findings"] == [],
        "טסטי works שעברו": checks["works"] == "passed",
    }


def proof_level(attack_before, checks):
    """How much was really proven: "full", "partial" or "none". The application decides, never a model.

    full: all five pieces of evidence. Only a full proof can be ready.
    none: no check of the fix gave a good result, for example because no fix was proposed.
    An empty new_findings alone is not a good result: a change that fixes nothing has it too."""
    if all(evidence(attack_before, checks).values()):
        return "full"
    if checks["closed"] is not True and checks["works"] != "passed" and checks["attack"] != "passed":
        return "none"
    return "partial"


def make_card(file_path, finding, status, attack_before, attempts, notes=(), given_notes=None):
    """Build one card. attempts is the finding's history, oldest first:
    [{"number", "proposal" or None, "verification" or None, "feedback"}]. The last one decides.

    notes are lines for the human. given_notes are the chunks of knowledge/ the developer got
    (review --rag); None means a run without --rag, and then the card has no "notes"."""
    last = attempts[-1] if attempts else {}
    proposal = last.get("proposal") or {}
    verification = last.get("verification") or {}
    # An approved attempt did not fail, also when its proof is not full and the card needs a human.
    approved = status == "ready" or verification.get("verdict") == "approve"
    failed = attempts[:-1] if approved else attempts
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
    if proposal.get("unknown_notes"):
        notes = [*notes, f"ה־developer ציטט פתק שלא קיבל, והציטוט הוסר: {', '.join(proposal['unknown_notes'])}"]
    card = {
        "id": finding["id"],
        "status": status,
        "cwe": finding["cwe"],
        "rule": finding["rule"],
        "file": file_path,
        "line": finding["line"],
        "sources": finding.get("sources", []),
        "proof": PARTIAL_PROOF if attack_before == "not_available" else FULL_PROOF,
        "proof_level": proof_level(attack_before, checks),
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
    if given_notes is not None:
        card["notes"] = {"given": [{"id": note["id"], "source": note["source"]} for note in given_notes],
                         "cited": proposal.get("cited_notes", [])}
    return card


def _look_here(status, attack_before, checks, verification, notes, partial=False):
    """What a human should check: the tester's note, and what the application could not verify."""
    items = list(notes)
    if status == "needs_you" and verification.get("verdict") == "approve":
        missing = [name for name, found in evidence(attack_before, checks).items() if not found]
        items.append(f"ה־tester אישר, אבל ההוכחה לא מלאה. חסר: {', '.join(missing)}.")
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
    """Write the .json and .md files. Returns their paths relative to the project."""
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
    return {"json": _relative(json_path), "md": _relative(md_path)}


def _relative(path):
    try:
        return path.resolve().relative_to(Path(config.PROJECT_ROOT).resolve()).as_posix()
    except ValueError:
        return str(path)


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
    with_notes = "notes" in findings[0]  # only with --rag
    if with_notes:
        lines[-2:] = [lines[-2] + " פתקים שה־pen_tester קיבל |", lines[-1] + "---|"]
    for f in findings:
        cells = [f["id"], f["line"], f["cwe"], f["rule"], f["verdict"], f["reason"]]
        if with_notes:
            cells.append(", ".join(f["notes"]) or NO_NOTE)
        lines.append("| " + " | ".join(_cell(value) for value in cells) + " |")
    return lines


def _cell(value):
    """One table cell. The reason is the model's text: a new line or a | must not break the table."""
    return " ".join(str(value).split()).replace("|", "&#124;")


def _render_notes(notes):
    if not notes["given"]:
        return [f"- **פתקים:** {NO_NOTE}."]
    given = ", ".join(f"{note['id']} ({note['source']})" for note in notes["given"])
    return [f"- **פתקים שה־developer קיבל:** {given}",
            "- **פתקים שהוא ציטט:** " + (f"{', '.join(notes['cited'])}. {CITATION_NOTE}" if notes["cited"] else "אף אחד.")]


def _render_card(card):
    checks = card["checks"]
    new = checks["new_findings"]
    lines = [
        f"### {card['id']} · {card['cwe']} · {card['rule']}",
        "",
        f"- **מיקום:** `{card['file']}`, שורה {card['line']}",
        "- **נמצא על ידי:** " + (", ".join(f"{s['tool']} ({s['rule']})" for s in card["sources"]) or "-"),
        f"- **רמת ההוכחה:** {LEVEL_TEXT[card['proof_level']]}",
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
    if "notes" in card:  # only with --rag
        lines += _render_notes(card["notes"])
    if card["look_here"]:
        lines.append("- **שים לב:**")
        lines += [f"  - {item}" for item in card["look_here"]]
    if card["diff"]:
        lines += ["", "```diff", card["diff"].rstrip("\n"), "```"]
    return lines
