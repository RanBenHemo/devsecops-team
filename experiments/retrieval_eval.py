"""How well tools/knowledge.py finds the right note, on every finding in samples/. No model is asked.

Two rows, both from the application's own code:
    score only           the best chunk by BM25, whatever it is about (best_chunks)
    with the rule check  what the agents really get with --rag (find_notes)

One search is one finding for one agent: "judge" for the pen_tester, "fix" for the developer.
    right    the finding has a note, and every section came from that note
    stopped  the finding has no note, and the search gave nothing

This is an easy test: we wrote the notes ourselves, about the weaknesses in these very samples.
It shows what the rule check adds. It does not show that a note helps a model.

Run from the project root:
    .venv\\Scripts\\python.exe experiments/retrieval_eval.py          (Windows)
    python experiments/retrieval_eval.py                              (Linux / Colab)
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # so "import config" works when the script is run directly
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from tools.analyze_code import analyze_code  # noqa: E402
from tools.findings import merge_findings  # noqa: E402
from tools.knowledge import SECTIONS, best_chunks, find_notes  # noqa: E402
from tools.run_bandit import run_bandit  # noqa: E402

# The right note for each finding, by file and line, written by hand. None: we have no note about it.
EXPECTED = {
    ("bandit_cases.py", 14): "cwe-95",   # eval
    ("bandit_cases.py", 22): None,       # pickle
    ("bandit_cases.py", 27): None,       # yaml.load
    ("bandit_cases.py", 31): "cwe-327",  # md5
    ("bandit_cases.py", 36): None,       # verify=False
    ("context_far.py", 24): "cwe-78",
    ("injection.py", 9): "cwe-78",
    ("login.py", 5): "cwe-798",
    ("login.py", 10): "cwe-89",
    ("login.py", 18): "cwe-78",
    ("secret_attr.py", 8): "cwe-798",
    ("shell_near_constant.py", 9): "cwe-78",
    ("sql_fstring.py", 11): "cwe-89",
    ("two_findings.py", 7): "cwe-89",
    ("two_findings.py", 11): "cwe-78",
}
ROWS = {"score only": best_chunks, "with the rule check": find_notes}


def sample_findings():
    """The merged findings of both tools, by (file, line), like the pen_tester sees them."""
    found = {}
    for path in sorted((config.PROJECT_ROOT / "samples").glob("*.py")):
        results = [tool(f"samples/{path.name}") for tool in (analyze_code, run_bandit)]
        if all(result["ok"] for result in results):  # not ok: samples/syntax_error.py
            for finding in merge_findings(*(result["findings"] for result in results)):
                found[path.name, finding["line"]] = finding
    return found


def measure(findings):
    """For each row: how many searches gave the right note, and how many gave nothing when we have no note."""
    counts = {row: {"right": 0, "stopped": 0} for row in ROWS}
    for place, finding in findings.items():
        note = EXPECTED[place]
        for purpose, sections in SECTIONS.items():
            for row, search in ROWS.items():
                ids = [chunk["id"] for chunk in search(finding, purpose)]
                if note:
                    counts[row]["right"] += ids == [f"{note}/{section}" for section in sections]
                else:
                    counts[row]["stopped"] += not ids
    return counts


def main():
    findings = sample_findings()
    if set(findings) != set(EXPECTED):
        print(f"error: the findings and EXPECTED differ: {sorted(set(findings) ^ set(EXPECTED))}", file=sys.stderr)
        return 2
    with_note = sum(note is not None for note in EXPECTED.values()) * len(SECTIONS)
    without = len(EXPECTED) * len(SECTIONS) - with_note
    print(f"{len(EXPECTED)} findings, {len(SECTIONS)} searches each. No model was asked.\n")
    print(f"{'':21}{'right note':>14}{'stopped when we have no note':>32}")
    for row, count in measure(findings).items():
        right, stopped = f"{count['right']} of {with_note}", f"{count['stopped']} of {without}"
        print(f"{row:21}{right:>14}{stopped:>32}")
    print("\nWhat the score alone would give to the findings we have no note about:")
    for (name, line), note in EXPECTED.items():
        if note is None:
            ids = [chunk["id"] for purpose in SECTIONS for chunk in best_chunks(findings[name, line], purpose)]
            print(f"  {name}:{line} {findings[name, line]['cwe']}: {', '.join(ids)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
