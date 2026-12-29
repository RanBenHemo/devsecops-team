"""Run the agents on one file.

Usage:
    main.py review [<file>] [--model scripted|llm] [--team team|single] [--keep-work] [--trace]
                   [--context full|reduced] [--trace-out <path>] [--simulate-transient <tool>:<n>]
        The team run (orchestrator.py): pen_tester -> developer -> tester, with up
        to 3 attempts per finding. Writes decision cards to reports/.
        With no usable file, the graph asks for one (interrupt): in a terminal the
        answer is read from stdin (at most config.MAX_QUESTIONS questions); otherwise
        the question is printed and the exit code is 4.
        --team single runs the same steps with ONE agent (agents/solo.py, solo_flow.py),
        the baseline for the comparison. With --model llm its one model and one prompt
        are models/llm_solo.py (SOLO_PROVIDER and SOLO_MODEL in .env, default Groq).
        --trace-out writes the run's trace as JSON (trace_file.py).
        --simulate-transient is a MOCK for the demo: the tool fails with a
        temporary error on its first n attempts (tools/mocks.py).
        --context sets what the pen_tester's LLM sees (config.CONTEXT_MODE, step M5).
    main.py apply <report.json> --ids F1,F2
        Run only by a human: writes the chosen ready fixes into the file, after
        checking them together on a copy. Never commits.
    main.py <file> [--model scripted|llm] [--fix] [--verify] [--keep-work] [--trace] [--context full|reduced]
        The older single pass: pen_tester, with --fix also developer, with --verify also tester.

Exit code: 0 = no real findings (apply: applied), 1 = at least one real finding,
           2 = error, a run that did not end in final, a failed developer or tester run,
               the run deadline passed before the work was done, or an unexpected crash,
           3 = apply refused (the reason is printed),
           4 = review has no usable file and stdin is not a terminal: the question is printed,
               nothing was scanned or written. Run again with a file.
"""

import argparse
import json
import sys
from contextlib import contextmanager

import config
from agents.developer import Developer
from agents.pen_tester import PenTester
from agents.solo import SoloAgent
from agents.tester import Tester
from deadline import Deadline
from orchestrator import Orchestrator, question_of
from models.llm_developer import LLMDeveloperModel
from models.llm_pen_tester import LLMPenTesterModel
from models.llm_solo import LLMSoloModel
from models.llm_tester import LLMTesterModel
from models.scripted import ScriptedDeveloperModel, ScriptedPenTesterModel, ScriptedSoloModel, ScriptedTesterModel
from reports import write_report
from solo_flow import SoloFlow
from state import new_run_id
from tools import registry
from tools.apply_fixes import apply_report
from tools.contracts import validate_input
from tools.mocks import MOCK_transient
from tools.workspace import remove_stale_copies
from trace_file import TraceRecorder

# Live trace lines start with this, so the full trace at the end is easy to find.
TRACE_PREFIX = "[trace] "

# Each agent gets its own model class; each LLM model uses its own provider.
MODELS = {
    "scripted": {"pen_tester": ScriptedPenTesterModel, "developer": ScriptedDeveloperModel,
                 "tester": ScriptedTesterModel},
    "llm": {"pen_tester": LLMPenTesterModel, "developer": LLMDeveloperModel, "tester": LLMTesterModel},
}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        return run_command(argv)
    except Exception as error:
        # Python exits with 1 after a crash, and 1 means "real findings" to a script. Make it 2.
        print(f"error: unexpected {type(error).__name__}: {error}", file=sys.stderr)
        return 2


def run_command(argv):
    if argv and argv[0] == "review":
        return review_command(argv[1:])
    if argv and argv[0] == "apply":
        return apply_command(argv[1:])
    return single_pass(argv)


def review_command(argv):
    parser = argparse.ArgumentParser(prog="main.py review", description="Run the whole team on one file.")
    parser.add_argument("file_path", nargs="?", default=None,
                        help="path to a .py file inside the project (if missing or not usable, the team asks for one)")
    parser.add_argument("--model", choices=MODELS, default="scripted", help="decision component (default: scripted)")
    parser.add_argument("--team", choices=("team", "single"), default="team",
                        help="team = three agents (default); single = one agent and one model do all the work")
    parser.add_argument("--rag", action="store_true",
                        help="give the pen_tester and the developer our notes about the weakness (knowledge/)")
    parser.add_argument("--keep-work", action="store_true", help="keep the run folders in .work/")
    parser.add_argument("--trace", action="store_true", help="also print the agent trace")
    add_context_flag(parser)
    parser.add_argument("--trace-out", metavar="PATH", help="also write the run's trace to this JSON file")
    parser.add_argument("--simulate-transient", metavar="TOOL:N", type=transient_spec,
                        help="MOCK, for the demo only: TOOL fails with a temporary error (timeout) "
                             "on its first N attempts, then the real tool runs")
    args = parser.parse_args(argv)
    solo_model = None
    if args.team == "single":
        try:
            solo_model = LLMSoloModel(context_mode=args.context) if args.model == "llm" else ScriptedSoloModel()
        except ValueError as error:  # an unknown SOLO_PROVIDER, before any request
            print(f"error: {error}", file=sys.stderr)
            return 2
    models = MODELS[args.model]
    deadline = Deadline(config.SOLO_REVIEW_DEADLINE_SECONDS if args.team == "single"
                        else config.REVIEW_DEADLINE_SECONDS)
    remove_stale_copies()
    run_id = new_run_id()  # made by the application; every trace line, copy folder and report file carries it
    recorder = None
    if args.trace_out:
        spec = args.simulate_transient and f"{args.simulate_transient[0]}:{args.simulate_transient[1]}"
        recorder = TraceRecorder(run_id, args.model, spec, args.context, args.team)

    def on_step(name, finding_id, entry):
        if args.trace:
            print_step(name, finding_id, entry, run_id)
        if recorder:
            recorder.step(name, finding_id, entry)

    def on_event(event):
        if args.trace:
            print_event(event, run_id)
        if recorder:
            recorder.graph(event)

    def prepare(agent):
        agent.deadline = deadline
        agent.on_step = on_step
        agent.on_end = recorder.end if recorder else None
        return agent

    if args.team == "single":
        orchestrator = SoloFlow(prepare(SoloAgent(solo_model)), deadline, args.keep_work, on_event=on_event,
                                rag=args.rag)
    else:
        orchestrator = Orchestrator(prepare(PenTester(pen_tester_model(args))),
                                    prepare(Developer(models["developer"]())),
                                    prepare(Tester(models["tester"]())), deadline, args.keep_work, on_event=on_event,
                                    rag=args.rag)
    with simulated_transient(args.simulate_transient):
        state = orchestrator.review(args.file_path, run_id)
        # No usable file: the graph stopped in ask_user (interrupt) and waits for an answer.
        while (question := question_of(state)) is not None:
            if not sys.stdin.isatty():
                # Nobody can answer, and the run cannot be resumed later: the checkpointer is in memory.
                print(json.dumps({"status": "needs_input", "run_id": run_id, "question": question,
                                  "message": "Run again with a file: main.py review <file.py>"},
                                 indent=2, ensure_ascii=False))
                return 4
            print(question, file=sys.stderr, flush=True)
            state = orchestrator.resume(run_id, sys.stdin.readline())
    report = state["final_report"]
    files = write_report(report)

    print(json.dumps({"report_files": files, **report}, indent=2, ensure_ascii=False))
    if args.trace:
        print(json.dumps({"run_id": run_id, **state["runs"]}, indent=2, ensure_ascii=False), file=sys.stderr)
    if recorder:
        recorder.report(report)
        recorder.write(args.trace_out)
    if report["status"] in ("error", "partial") or deadline.hit:
        return 2
    return 1 if report["cards"] else 0

#apply ready fixes from a review report
def apply_command(argv):
    parser = argparse.ArgumentParser(prog="main.py apply", description="Apply ready fixes from a review report.")
    parser.add_argument("report", help="the .json report written by main.py review")
    parser.add_argument("--ids", required=True, help="comma-separated card ids, for example F1,F2")
    args = parser.parse_args(argv)
    ids = [part.strip() for part in args.ids.split(",") if part.strip()]

    # The apply contract (tools/contracts.py) is checked before anything is read or written.
    checked = validate_input("apply", {"report_path": args.report, "ids": ids}, config.PROJECT_ROOT)
    if not checked["ok"]:
        print(f"refused: {checked['error']} in {checked['field']} "
              f"(a .json report and card ids like F1, each once)")
        return 3
    result = apply_report(args.report, ids)
    if not result["ok"]:
        print(f"refused: {result['reason']}")
        return 3
    print(result["diff"], end="")
    print(f"applied {', '.join(result['ids'])} to {result['file']}. Nothing was committed.")
    return 0


def single_pass(argv):
    parser = argparse.ArgumentParser(description="Find security weaknesses in a Python file.")
    parser.add_argument("file_path", nargs="?", help="path to a .py file inside the project")
    parser.add_argument("--model", choices=MODELS, default="scripted", help="decision component (default: scripted)")
    parser.add_argument("--fix", action="store_true", help="also ask the developer agent for fixes")
    parser.add_argument("--verify", action="store_true", help="also check each fix with the tester agent (implies --fix)")
    parser.add_argument("--keep-work", action="store_true", help="keep the tester's run folders in .work/")
    parser.add_argument("--trace", action="store_true", help="also print the agent trace")
    add_context_flag(parser)
    args = parser.parse_args(argv)
    args.fix = args.fix or args.verify
    models = MODELS[args.model]
    deadline = Deadline(config.RUN_DEADLINE_SECONDS)
    not_done = []
    remove_stale_copies()  # run folders left over from a run that was stopped

    def prepare(agent):
        agent.deadline = deadline
        if args.trace:
            agent.on_step = print_step
        return agent

    run = prepare(PenTester(pen_tester_model(args))).review(args.file_path)
    if run["status"] == "final":
        findings_output = run["result"]
    else:
        findings_output = {"status": run["status"], "message": run["result"]}
    code = exit_code(run)

    if not args.fix:
        output, trace = findings_output, run["trace"]
    else:
        fix_run = None
        if code != 2:  # only fix findings from a pen_tester run that worked
            fix_run = prepare(Developer(models["developer"]())).fix(run["result"])
            if fix_run["status"] != "final" or fix_run["result"]["status"] == "input_error":
                code = 2
            not_done += [f"developer: {finding_id}" for finding_id in fix_run["not_done"]]
        elif deadline.hit:
            not_done.append("developer: all findings")
        output = {"findings_report": findings_output, "fix_report": fix_run and fix_run["result"]}
        trace = {"pen_tester": run["trace"], "developer": fix_run and fix_run["runs"]}

        if args.verify:
            verify_run = None
            if fix_run is not None:  # check whatever proposals the developer made
                verify_run = prepare(Tester(models["tester"]())).verify(run["result"], fix_run["result"], args.keep_work)
                if verify_run["status"] != "final" or verify_run["result"]["status"] == "input_error":
                    code = 2
                not_done += [f"tester: {finding_id}" for finding_id in verify_run["not_done"]]
            elif deadline.hit:
                not_done.append("tester: all proposals")
            output["verification_report"] = verify_run and verify_run["result"]
            trace["tester"] = verify_run and verify_run["runs"]

    if deadline.hit:
        # Something was stopped or skipped because the whole run took too long.
        code = 2
        output = {**output, "run_deadline": {"seconds": deadline.seconds, "not_done": not_done}}

    print(json.dumps(output, indent=2, ensure_ascii=False))
    if args.trace:
        # The trace goes to stderr, so stdout stays clean JSON for scripts.
        print(json.dumps(trace, indent=2, ensure_ascii=False), file=sys.stderr)
    return code


def add_context_flag(parser):
    parser.add_argument("--context", choices=config.CONTEXT_MODES, default=config.CONTEXT_MODE,
                        help="what the pen_tester's LLM sees: full = every step and the whole file, "
                             "reduced = the last step and 5 lines around each finding "
                             f"(default: {config.CONTEXT_MODE}; no effect with --model scripted)")


def pen_tester_model(args):
    """Only the LLM model uses the context mode: it decides what is sent to the model."""
    if args.model == "llm":
        return LLMPenTesterModel(context_mode=args.context)
    return ScriptedPenTesterModel()


def transient_spec(text):
    """--simulate-transient TOOL:N -> (tool, n). The tool must be one an agent can call."""
    tool, _, count = text.partition(":")
    if tool not in registry.FUNCTIONS or not count.isdigit() or not 1 <= int(count) <= 10:
        raise argparse.ArgumentTypeError(
            f"expected TOOL:N with N from 1 to 10, TOOL one of {', '.join(sorted(registry.FUNCTIONS))}")
    return tool, int(count)


@contextmanager
def simulated_transient(spec):
    """MOCK: for this run only, put a failing stand-in (tools/mocks.py) in front of the real tool.

    The agents still ask for the tool by its real name and pass every registry check;
    only the function behind it fails first. The real function is put back afterwards.
    """
    if spec is None:
        yield
        return
    tool, failures = spec
    real = registry.FUNCTIONS[tool]
    print(f"MOCK: {tool} fails with a temporary error (timeout) on its first {failures} attempt(s)",
          file=sys.stderr)
    registry.FUNCTIONS[tool] = MOCK_transient(real, failures)
    try:
        yield
    finally:
        registry.FUNCTIONS[tool] = real


def print_event(event, run_id=None):
    """With --trace, print each graph node as it starts (review only), with the run id."""
    line = {"run_id": run_id, **event}
    print(TRACE_PREFIX + json.dumps(line, ensure_ascii=False), file=sys.stderr, flush=True)


def print_step(agent, finding_id, entry, run_id=None):
    """With --trace, print each step to stderr as soon as it happens, on one line.
    A review line starts with its run id; the older single pass has none."""
    line = {"agent": agent, "finding_id": finding_id, **entry}
    if run_id is not None:
        line = {"run_id": run_id, **line}
    print(TRACE_PREFIX + json.dumps(line, ensure_ascii=False), file=sys.stderr, flush=True)


def exit_code(run):
    if run["status"] != "final" or run["result"]["status"] == "input_error":
        return 2
    if any(f["verdict"] == "real" for f in run["result"]["findings"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
