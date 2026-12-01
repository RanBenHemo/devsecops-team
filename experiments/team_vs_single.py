"""Team vs single agent on samples/login.py (the lecturer's baseline), scripted model only.

It runs the real command twice per round, in turns:
    main.py review samples/login.py --model scripted               (three agents, LangGraph)
    main.py review samples/login.py --model scripted --team single (one agent, a plain loop)
and counts, from each run's report and trace: the findings, the card statuses, the agents,
the agent runs, the agent steps, the tool calls and the time. It writes docs/team_vs_single.json.

The scripted model makes the same decisions in both setups, so this compares the structure
and the cost of the two setups, not the quality of a real model's judgment.

Run from the project root:
    .venv\\Scripts\\python.exe experiments/team_vs_single.py          (Windows)
    python experiments/team_vs_single.py                              (Linux / Colab)
"""

import argparse
import io
import json
import statistics
import sys
import tempfile
import time
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # so "import main" works when the script is run directly
    sys.path.insert(0, str(ROOT))

from main import main  # noqa: E402

TARGET = "samples/login.py"
OUTPUT = ROOT / "docs" / "team_vs_single.json"
SETUPS = {"team": [], "single": ["--team", "single"]}
NOTE = ("SCRIPTED: no model was asked. Both setups make the same fixed decisions, so this compares "
        "the structure and the cost of the two setups, not the judgment of a real model.")


def one_run(flags, folder):
    """Run one review. Returns what it found and what it cost."""
    trace_path = Path(folder) / "trace.json"
    out = io.StringIO()
    start = time.perf_counter()
    with redirect_stdout(out):
        code = main(["review", TARGET, "--model", "scripted", "--trace-out", str(trace_path), *flags])
    seconds = time.perf_counter() - start
    report = json.loads(out.getvalue())
    lines = json.loads(trace_path.read_text(encoding="utf-8"))["lines"]
    steps = [line for line in lines if line["kind"] == "step"]
    return {
        "exit_code": code,
        "report_status": report["status"],
        "findings": [f"{c['id']} line {c['line']} {c['cwe']}" for c in sorted(report["cards"], key=lambda c: c["id"])],
        "cards": {c["id"]: c["status"] for c in sorted(report["cards"], key=lambda c: c["id"])},
        "agents": sorted({line["agent"] for line in steps}),
        "agent_runs": sum(line["kind"] == "end" for line in lines),
        "agent_steps": len(steps),
        "tool_calls": sum(line.get("action") == "tool" for line in steps),
        "model_requests": report["model_requests"],
        "seconds": round(seconds, 2),
    }


def summary(runs):
    """Every count must be the same in every run (fixed decisions); only the time changes."""
    first = {key: value for key, value in runs[0].items() if key != "seconds"}
    for run in runs[1:]:
        if {key: value for key, value in run.items() if key != "seconds"} != first:
            raise SystemExit("two scripted runs of the same setup differ: " + json.dumps(runs))
    times = [run["seconds"] for run in runs]
    return {**first, "seconds_per_run": times, "seconds_median": round(statistics.median(times), 2)}


def run_all(rounds):
    results = {name: [] for name in SETUPS}
    with tempfile.TemporaryDirectory() as folder:
        for _ in range(rounds):
            for name, flags in SETUPS.items():  # in turns, so both setups see the same machine load
                results[name].append(one_run(flags, folder))
    return {name: summary(runs) for name, runs in results.items()}


def main_script(argv=None):
    parser = argparse.ArgumentParser(description="Compare the team and the single agent on login.py.")
    parser.add_argument("--runs", type=int, default=3, help="runs per setup (default: 3)")
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be 1 or more")
    data = {"note": NOTE, "date": date.today().isoformat(), "file": TARGET, "model": "scripted",
            "runs_per_setup": args.runs, "results": run_all(args.runs)}
    OUTPUT.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, result in data["results"].items():
        print(f"{name:7} cards={result['cards']} agent_runs={result['agent_runs']} "
              f"steps={result['agent_steps']} tool_calls={result['tool_calls']} "
              f"median={result['seconds_median']}s")
    print(f"wrote {OUTPUT.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main_script()
