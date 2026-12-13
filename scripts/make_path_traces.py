"""Build the four milestone 2 path traces from graph.stream(..., stream_mode="updates").

Writes four JSON files under docs/traces/:
  - path_success.json
  - path_missing_info.json
  - path_transient.json
  - path_budget.json

Scripted models only: no API key and no network. Every random id, hash and time
field is replaced with a fixed placeholder so the files are the same on every run.

Run from the project root:
    .venv\\Scripts\\python.exe scripts/make_path_traces.py      (Windows)
    python scripts/make_path_traces.py                          (macOS / Linux / Colab)
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # so project imports work when the script is run directly
    sys.path.insert(0, str(ROOT))

from langgraph.types import Command  # noqa: E402

import config  # noqa: E402
from agents.developer import Developer  # noqa: E402
from agents.pen_tester import PenTester  # noqa: E402
from agents.tester import Tester  # noqa: E402
from deadline import Deadline  # noqa: E402
from models.scripted import ScriptedDeveloperModel, ScriptedPenTesterModel, ScriptedTesterModel  # noqa: E402
from orchestrator import Orchestrator, run_config  # noqa: E402
from tools import registry  # noqa: E402
from tools.mocks import MOCK_transient  # noqa: E402
from tools.workspace import end_run, start_run  # noqa: E402

LABEL = "SCRIPTED: no model was asked"
TARGET = "samples/login.py"
TRACES_DIR = ROOT / "docs" / "traces"

# Fixed hex run ids used only to stream the four deterministic traces.
TRACE_RUN_IDS = {
    "success": "00000001",
    "missing_info": "00000002",
    "transient": "00000003",
    "budget": "00000004",
}

TRACE_FILES = (
    ("success", "path_success.json"),
    ("missing_info", "path_missing_info.json"),
    ("transient", "path_transient.json"),
    ("budget", "path_budget.json"),
)


def scripted_team(pen_tester_max_steps=config.MAX_STEPS):
    """Build the scripted team with an optional step limit on the pen_tester."""
    return Orchestrator(
        PenTester(ScriptedPenTesterModel(), max_steps=pen_tester_max_steps),
        Developer(ScriptedDeveloperModel()),
        Tester(ScriptedTesterModel()),
        Deadline(config.REVIEW_DEADLINE_SECONDS),
    )


def start_state(file_path, run_id):
    """The initial ReviewState for one streamed run, matching Orchestrator.review()."""
    return {
        "run_id": run_id,
        "file_path": file_path,
        "questions": 0,
        "queue": [],
        "finding": None,
        "attempts": [],
        "proposal": None,
        "cards": [],
        "not_done": [],
        "node_log": [],
        "stop_reason": None,
        "findings_report": None,
        "runs": {"pen_tester": None, "developer": [], "tester": []},
    }


def _summarize_step(entry):
    action = entry.get("action")
    if not isinstance(action, dict):
        return {"step": entry["step"], "action": None, "error": entry.get("error")}
    if action.get("kind") == "tool":
        return {
            "step": entry["step"],
            "tool": action.get("name"),
            "attempts": [a.get("error", "ok") for a in entry.get("attempts", [])],
            "decision": entry.get("decision"),
        }
    return {"step": entry["step"], "action": action.get("kind")}


def _summarize_agent_run(run):
    summary = {
        "finding_id": run["finding_id"],
        "attempt": run["attempt"],
        "status": run["status"],
        "steps": len(run["trace"]),
    }
    if "copy_id" in run:
        summary["copy_id"] = "<copy_id>"
    return summary


def _summarize_runs(runs):
    pen_tester = [_summarize_step(s) for s in runs["pen_tester"]] if runs.get("pen_tester") is not None else None
    return {
        "pen_tester": pen_tester,
        "developer": [_summarize_agent_run(r) for r in runs.get("developer", [])],
        "tester": [_summarize_agent_run(r) for r in runs.get("tester", [])],
    }


def _summarize_report(report):
    return {
        "run_id": "<run_id>",
        "file": report["file"],
        "status": report["status"],
        "cards": [{"id": c["id"], "status": c["status"]} for c in report["cards"]],
        "not_done": list(report["not_done"]),
        "stop_reason": report["stop_reason"],
    }


def summarize_update(update):
    """Turn one node's state update into short, deterministic values (no long code, times or random ids)."""
    changed = {}
    for key, value in update.items():
        if key == "sha256":
            changed[key] = "<sha256>" if value else None
        elif key == "queue":
            changed[key] = [f["id"] for f in value]
        elif key == "finding":
            changed[key] = {"id": value["id"], "rule": value["rule"], "line": value["line"]} if value else None
        elif key == "findings_report":
            changed[key] = (
                {"status": value["status"], "findings": len(value["findings"]), "error": value["error"]}
                if value else None
            )
        elif key == "proposal":
            changed[key] = {"finding_id": value["finding_id"], "status": value["status"]} if value else None
        elif key == "attempts":
            changed[key] = [
                {
                    "number": a["number"],
                    "proposal": (a["proposal"] or {}).get("status"),
                    "verdict": (a["verification"] or {}).get("verdict"),
                }
                for a in value
            ]
        elif key == "cards":
            changed[key] = [{"id": c["id"], "status": c["status"], "rule": c["rule"]} for c in value]
        elif key == "runs":
            changed[key] = _summarize_runs(value)
        elif key == "final_report":
            changed[key] = _summarize_report(value)
        elif key in ("node_log", "not_done"):
            changed[key] = list(value)
        else:
            changed[key] = value
    return changed


def _collect_updates(stream):
    """Consume graph.stream(..., stream_mode='updates') into compact step dicts."""
    steps = []
    for chunk in stream:
        for node, value in chunk.items():
            if node == "__interrupt__":
                payload = value[0].value if value else {}
                steps.append({
                    "node": "__interrupt__",
                    "changed": {
                        "question": payload.get("question"),
                        "run_id": "<run_id>",
                    },
                })
            else:
                steps.append({"node": node, "changed": summarize_update(value)})
    return steps


def _stream_run(orchestrator, file_path, run_id, resume_answer=None):
    """Stream one graph run (and an optional resume after __interrupt__), cleaning up its work folder."""
    for agent in (orchestrator.pen_tester, orchestrator.developer, orchestrator.tester):
        agent.model.start_run()
    cfg = run_config(run_id)
    start_run(run_id)
    try:
        steps = _collect_updates(orchestrator.graph.stream(start_state(file_path, run_id), cfg, stream_mode="updates"))
        if resume_answer is not None:
            if orchestrator.deadline is not None:
                orchestrator.deadline.restart()
            steps.extend(
                _collect_updates(orchestrator.graph.stream(Command(resume=resume_answer), cfg, stream_mode="updates"))
            )
        return steps
    finally:
        end_run(False)


def trace_success():
    steps = _stream_run(scripted_team(), TARGET, TRACE_RUN_IDS["success"])
    return {"label": LABEL, "path": "success", "steps": steps}


def trace_missing_info():
    steps = _stream_run(scripted_team(), None, TRACE_RUN_IDS["missing_info"], resume_answer=TARGET)
    return {"label": LABEL, "path": "missing_info", "resume_answer": TARGET, "steps": steps}


def trace_transient():
    real_bandit = registry.FUNCTIONS["run_bandit"]
    registry.FUNCTIONS["run_bandit"] = MOCK_transient(real_bandit, failures=1)
    try:
        steps = _stream_run(scripted_team(), TARGET, TRACE_RUN_IDS["transient"])
    finally:
        registry.FUNCTIONS["run_bandit"] = real_bandit
    return {"label": LABEL, "path": "transient", "steps": steps}


def trace_budget():
    steps = _stream_run(scripted_team(pen_tester_max_steps=1), TARGET, TRACE_RUN_IDS["budget"])
    return {"label": LABEL, "path": "budget", "steps": steps}


BUILDERS = {
    "success": trace_success,
    "missing_info": trace_missing_info,
    "transient": trace_transient,
    "budget": trace_budget,
}


def build_all_traces():
    """Return {filename: trace_dict} for all four milestone 2 paths."""
    return {filename: BUILDERS[name]() for name, filename in TRACE_FILES}


def write_traces(folder=TRACES_DIR):
    """Build and write all four path trace JSON files into folder. Returns the written Paths."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for filename, trace in build_all_traces().items():
        path = folder / filename
        path.write_text(json.dumps(trace, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        written.append(path)
    return written


def main():
    for path in write_traces():
        print(f"Saved {path.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
