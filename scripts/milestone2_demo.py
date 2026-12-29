"""The demos of the notebook (colab/devsecops_final.ipynb).

The scripted models only: no key, no network to a model, no cost. The notebook only
calls these functions, so all the code stays in .py files.

    review_demo()             one review run, with its node_log (the readable trace of the graph)
    rag_demo()                the same review with notes (--rag): the proof level and the cited note of each card
    ask_user_demo()           no file -> interrupt -> resume on the same thread_id -> complete
    two_conversations_demo()  two thread_ids: one waits for an answer while the other ends
    paths_demo()              the four paths from the saved traces in docs/traces/path_*.json
    evaluation_demo()         the saved real-model evaluation runs in eval/results-llm-*.json

Run from the project root:
    .venv\\Scripts\\python.exe scripts/milestone2_demo.py      (Windows)
    python scripts/milestone2_demo.py                          (macOS / Linux / Colab)
"""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # so "import orchestrator" works when the script is run directly
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from agents.developer import Developer  # noqa: E402
from agents.pen_tester import PenTester  # noqa: E402
from agents.tester import Tester  # noqa: E402
from deadline import Deadline  # noqa: E402
from models.scripted import ScriptedDeveloperModel, ScriptedPenTesterModel, ScriptedTesterModel  # noqa: E402
from orchestrator import Orchestrator, question_of, run_config  # noqa: E402
from state import new_run_id  # noqa: E402

ANSWER = "samples/login.py"
PATHS = ("success", "missing_info", "transient", "budget")  # the files docs/traces/path_<name>.json

# "The fix" is the rule of step 32: a question for a missing tool result is refused once.
# The second fix is the rule of step 35: an early or mislabelled answer is refused once too.
# The label is written by hand: run 4 was made after the fix was committed, but on older code.
BEFORE, AFTER, AFTER_BOTH = "before the fix", "after the fix", "after both fixes"
FIX_LABELS = {
    "results-llm-team-20261222-172553.json": BEFORE,
    "results-llm-team-20261224-212209.json": BEFORE,
    "results-llm-team-20261225-001814.json": BEFORE,
    "results-llm-team-20261225-232921.json": BEFORE,
    "results-llm-team-20261227-123050.json": AFTER,
    "results-llm-team-20261228-214702.json": AFTER_BOTH,
    "results-llm-single-20261222-230531.json": BEFORE,
    "results-llm-single-20261227-135118.json": AFTER,
}
EVALUATION_NOTE = ("The target is 12 of 13 in every real run. Team runs 4 (before the fix), 5 (after the fix) and 6 "
                   "(after both fixes) all reached 13 of 13, so the table does not prove that the fixes helped.")


def scripted_team(rag=False):
    """The three agents with the scripted models, in one compiled graph (one checkpointer)."""
    return Orchestrator(PenTester(ScriptedPenTesterModel()), Developer(ScriptedDeveloperModel()),
                        Tester(ScriptedTesterModel()), Deadline(config.REVIEW_DEADLINE_SECONDS), rag=rag)


def print_node_log(state):
    print(f"  {'#':>2}  {'node':13} {'finding':8} summary")
    for number, entry in enumerate(state["node_log"], start=1):
        print(f"  {number:>2}  {entry['node']:13} {entry['finding_id'] or '-':8} {entry['summary']}")


def print_result(state):
    report = state["final_report"]
    cards = ", ".join(f"{card['id']} {card['status']}" for card in report["cards"]) or "none"
    print(f"  report: {report['status']} | file: {report['file']} | cards: {cards}")
    if report["stop_reason"]:
        print(f"  stop_reason: {report['stop_reason']}")


def print_seconds(started):
    print(f"  time: {time.perf_counter() - started:.1f} seconds")


def review_demo(file_path=ANSWER):
    """One review run. Returns its final state."""
    started = time.perf_counter()
    team = scripted_team()
    state = team.review(file_path)
    print(f"review {file_path} | run_id {state['run_id']} | {len(state['node_log'])} node runs")
    print_node_log(state)
    print_result(state)
    print_seconds(started)
    return state


def rag_demo(file_path=ANSWER):
    """The same scripted team, with notes about the weakness (--rag). One row per card. Returns the final state."""
    started = time.perf_counter()
    state = scripted_team(rag=True).review(file_path)
    print(f"review {file_path} with notes (--rag) | card, status, proof level, cited note")
    for card in state["final_report"]["cards"]:
        print(f"  {card['id']} {card['status']} {card['proof_level']} {', '.join(card['notes']['cited']) or '-'}")
    print_seconds(started)
    return state


def ask_user_demo(answer=ANSWER):
    """Missing information: the graph stops in ask_user, then goes on with the answer.
    Returns (the state at the interrupt, the final state)."""
    started = time.perf_counter()
    team = scripted_team()
    run_id = new_run_id()
    thread = run_config(run_id)

    print(f"1. review with no file (thread_id = run_id = {run_id})")
    paused = team.review(None, run_id)
    print(f"  __interrupt__: {paused['__interrupt__'][0].value}")
    snapshot = team.graph.get_state(thread)
    print(f"  the graph waits before: {snapshot.next}")
    print(f"  tools run so far: {'none' if snapshot.values['runs']['pen_tester'] is None else 'some'}")

    print(f'2. Command(resume="{answer}") on the same thread_id')
    # resume() is graph.invoke(Command(resume=answer), run_config(run_id)), with a fresh run deadline.
    final = team.resume(run_id, answer)
    print(f"  waiting for an answer: {question_of(final) is not None}")
    print_node_log(final)
    print_result(final)
    print_seconds(started)
    return paused, final


def two_conversations_demo():
    """Two runs in one graph, each with its own thread_id. Run A waits for an answer while
    run B ends; then A goes on. Returns the two final states, A and B."""
    team = scripted_team()
    run_a, run_b = new_run_id(), new_run_id()

    print(f"A ({run_a}): review with no file")
    team.review(None, run_a)
    print(f"  A waits before: {team.graph.get_state(run_config(run_a)).next}")

    print(f"B ({run_b}): review samples/injection.py")
    state_b = team.review("samples/injection.py", run_b)
    print_result(state_b)
    print(f"  A still waits before: {team.graph.get_state(run_config(run_a)).next}")

    print(f"A ({run_a}): the answer {ANSWER}")
    state_a = team.resume(run_a, ANSWER)
    print_result(state_a)

    print("Each thread has only its own state:")
    for name, run_id in (("A", run_a), ("B", run_b)):
        values = team.graph.get_state(run_config(run_id)).values
        files = sorted({card["file"] for card in values["cards"]})
        print(f"  {name} ({run_id}): file {values['file_path']}, cards from {files}, "
              f"{len(values['node_log'])} node runs, first node {values['node_log'][0]['node']}")
    return state_a, state_b


def paths_demo(folder=ROOT / "docs" / "traces"):
    """The four paths, read from the saved traces (written by scripts/make_path_traces.py from
    graph.stream). For each path: the node sequence, the attempts of run_bandit (a retry happens
    inside the scan node, so the nodes alone do not show it) and how the run ended.
    Returns {path: (nodes, final_report)}."""
    results = {}
    for path in PATHS:
        trace = json.loads((Path(folder) / f"path_{path}.json").read_text(encoding="utf-8"))
        nodes = [step["node"] for step in trace["steps"]]
        report = trace["steps"][-1]["changed"]["final_report"]
        cards = ", ".join(f"{card['id']} {card['status']}" for card in report["cards"]) or "none"
        print(f"{path}: {' -> '.join(nodes)}")
        print(f"  run_bandit attempts: {bandit_attempts(trace)}")
        print(f"  end: report {report['status']} | cards: {cards} | stop_reason: {report['stop_reason'] or '-'}")
        results[path] = (nodes, report)
    return results


def bandit_attempts(trace):
    """The attempts of run_bandit in the scan, for example "1: timeout, 2: ok"."""
    scan = next(step for step in trace["steps"] if step["node"] == "scan")
    for entry in scan["changed"]["runs"]["pen_tester"]:
        if entry.get("tool") == "run_bandit":
            return ", ".join(f"{number}: {result}" for number, result in enumerate(entry["attempts"], start=1))
    return "it did not run"


def evaluation_demo(folder=ROOT / "eval"):
    """One row for each finished real-model run. Reads the saved result files only: no request is sent.
    Returns the rows."""
    rows, unfinished = [], []
    for team in ("team", "single"):
        number = 0
        for path in sorted(Path(folder).glob(f"results-llm-{team}-*.json")):  # the name has the date and time
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved["state"] != "COMPLETE":
                unfinished.append(path.name)
                continue
            # The file of team run 1 is older and has no "days", so its commit is not known.
            commits = [day["commit"] for day in saved.get("days") or []]
            for run in saved["runs"]:
                number += 1
                rows.append({"run": f"{team} {number}", "started": saved["started"][:16].replace("T", " "),
                             "fix": FIX_LABELS.get(path.name, "not labelled"),
                             "commit": ", ".join(commits) or "-", "totals": run["totals"]})

    print("Real-model runs, from the saved files (no request is sent now)")
    print(f"{'run':9} {'started':17} {'fix':16} {'cases':>6} {'target':8} {'TP':>3} {'FN':>3} {'TN':>3} {'FP':>3} "
          f"{'requests':>9} {'seconds':>8}  commit")
    for row in rows:
        t = row["totals"]
        print(f"{row['run']:9} {row['started']:17} {row['fix']:16} {t['cases_matched']:>3}/{t['cases_total']} "
              f"{'met' if t['target_met'] else 'NOT met':8} {t['TP']:>3} {t['FN']:>3} {t['TN']:>3} {t['FP']:>3} "
              f"{sum(t['requests'].values()):>9} {t['seconds']:>8.0f}  {row['commit']}")
    for name in unfinished:
        print(f"not in the table, the run is not finished: {name}")
    print(EVALUATION_NOTE)
    return rows


def main():
    for title, demo in (("review with node_log", review_demo), ("notes and proof levels", rag_demo),
                        ("ask_user: interrupt and resume", ask_user_demo),
                        ("two conversations", two_conversations_demo), ("the four paths", paths_demo),
                        ("the evaluation runs", evaluation_demo)):
        print(f"=== {title} ===")
        demo()
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
