"""Step 35: the application refuses an answer that is too early, or about another finding, once per run.

  pen_tester  a final before both scanners ran on the file
  tester      any verdict before rescan and run_behavior_tests ran on this copy
  developer   a proposal whose finding_id is not the id of this finding
  solo        the rule of its phase

At most one refusal per run, a question (step 32) or an answer. The second time, everything
is as before the rule. The models here are fakes; the tools are the real ones.
"""

import json

import pytest

import config
from agents.developer import Developer
from agents.pen_tester import PenTester
from agents.solo import SoloAgent
from agents.tester import Tester
from deadline import Deadline
from main import main
from models.base import DecisionModel
from models.scripted import (ScriptedDeveloperModel, ScriptedPenTesterModel, ScriptedSoloModel,
                             ScriptedTesterModel)
from orchestrator import Orchestrator
from solo_flow import SoloFlow
from state import phase
from tools.verify_tools import collect_checks

FILE = "samples/injection.py"
FINDING = {"id": "F1", "cwe": "CWE-78", "rule": "shell_injection", "line": 9, "evidence": "x",
           "verdict": "real", "reason": "x", "sources": [], "message": ""}
FIX = {"finding_id": "F1", "status": "proposed", "start_line": 3, "end_line": 9, "explanation": "no shell",
       "replacement": 'import subprocess\n\n\ndef ping(host):\n    subprocess.run(["ping", "-c", "1", host])'}
REFUSED = "rejected: answer_refused"


@pytest.fixture(autouse=True)
def folders(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "WORK_DIR", tmp_path / ".work")
    monkeypatch.setattr(config, "REPORTS_DIR", tmp_path / "reports")


class PlanModel(DecisionModel):
    """Plays a fixed list of actions. "{copy}" in args becomes the run's copy_id, also in a final."""

    def __init__(self, *actions):
        self.actions = list(actions)

    def decide(self, state):
        action = self.actions.pop(0)
        if "args" not in action:
            return action
        return {**action, "args": {k: state["copy_id"] if v == "{copy}" else v for k, v in action["args"].items()}}


class SlipsOnce(DecisionModel):
    """A scripted model whose first answer in every run is wrong: bad_answer(state). After the
    refusal it does its usual work (the scripted models count only the results of tools)."""

    def __init__(self, inner, bad_answer):
        self.inner, self.bad_answer = inner, bad_answer

    def decide(self, state):
        if not state["observations"]:
            return self.bad_answer(state)
        steps = [(a, o) for a, o in zip(state["actions"], state["observations"]) if o.get("error") != "answer_refused"]
        return self.inner.decide({**state, "actions": [a for a, _ in steps], "observations": [o for _, o in steps]})


def call(name, **args):
    return {"kind": "tool", "name": name, "args": args}


ANALYZE, BANDIT = call("analyze_code", file_path=FILE), call("run_bandit", file_path=FILE)
RESCAN, TESTS = call("rescan", copy_id="{copy}"), call("run_behavior_tests", copy_id="{copy}")


def findings(*verdicts, **more):
    return {"kind": "final", "text": "done", "report": {"findings": list(verdicts)}, **more}


def verdict(word, feedback="", **more):
    return {"kind": "final", "text": "done",
            "verification": {"finding_id": "F1", "verdict": word, "feedback": feedback}, **more}


def proposal(**changes):
    return {"kind": "final", "text": "done", "proposal": {**FIX, **changes}}


GOOD_FINDINGS = findings({"rule": "shell_injection", "line": 9, "verdict": "real", "reason": "host goes into a shell"})
QUESTION = {"kind": "clarify", "text": "Please provide the scan results."}


def early_or_mislabelled(state):
    """The wrong first answer of each role, as real models gave it in the evaluation runs."""
    role = phase(state)
    if role == "scan":
        return findings()
    if role == "fix":
        return proposal(finding_id="B605")
    return verdict("human", "waiting for the checks")


def scan(*actions, agent=PenTester):
    return agent(PlanModel(*actions)).review(FILE)


def check(*actions, agent=Tester):
    return agent(PlanModel(*actions)).verify_one(FILE, FINDING, FIX)


def fix(*actions, agent=Developer):
    return agent(PlanModel(*actions)).fix_one(FILE, FINDING)


def decisions(trace):
    return [entry.get("decision") for entry in trace]


# ---------- refused once, and then the run ends well ----------

@pytest.mark.parametrize("agent", [PenTester, SoloAgent])
@pytest.mark.parametrize("actions, missing, now", [
    ((findings(), ANALYZE, BANDIT, GOOD_FINDINGS), "analyze_code and run_bandit", "analyze_code"),
    ((ANALYZE, findings(), BANDIT, GOOD_FINDINGS), "run_bandit", "run_bandit"),
], ids=["before any tool", "after one tool"])
def test_a_final_before_both_scanners_is_refused_and_the_findings_come(agent, actions, missing, now):
    run = scan(*actions, agent=agent)

    assert run["status"] == "final"
    assert [(f["id"], f["line"], f["verdict"]) for f in run["result"]["findings"]] == [("F1", 9, "real")]
    # The refusal costs its step: with both tools and the final it is the pen_tester's whole budget.
    assert [entry["step"] for entry in run["trace"]] == [1, 2, 3, 4] and config.MAX_STEPS == 4
    [refused] = [entry for entry in run["trace"] if entry.get("decision") == REFUSED]
    assert refused["observation"] == {"ok": False, "error": "answer_refused", "message": (
        f"This answer was not accepted. {missing} did not run on {FILE} yet. "
        f"Call {now} on {FILE} now, and answer final only after both tools ran.")}


@pytest.mark.parametrize("agent", [Tester, SoloAgent])
@pytest.mark.parametrize("word", ["approve", "retry", "human"])
def test_a_verdict_before_the_checks_is_refused_and_the_fix_is_approved(agent, word):
    checked = check(verdict(word, "not checked yet"), RESCAN, TESTS, verdict("approve"), agent=agent)

    result = checked["verification"]
    assert (result.verdict, result.closed, result.works, result.attack) == ("approve", True, "passed", "passed")
    trace = checked["run"]["trace"]
    assert decisions(trace) == [REFUSED, "executed", "executed", None]
    copy_id = checked["run"]["copy_id"]
    assert trace[0]["observation"]["message"] == (
        f"This answer was not accepted. rescan and run_behavior_tests did not run on copy_id {copy_id} yet. "
        f"Call rescan with copy_id {copy_id} now, and give a verdict only after both checks ran.")


def test_a_verdict_after_only_one_check_names_the_other_one():
    checked = check(RESCAN, verdict("approve"), TESTS, verdict("approve"))

    assert checked["verification"].verdict == "approve"
    assert "accepted. run_behavior_tests did not run" in checked["run"]["trace"][1]["observation"]["message"]


@pytest.mark.parametrize("agent", [Developer, SoloAgent])
@pytest.mark.parametrize("wrong_id", ["B605", "F2", None])
def test_a_proposal_with_another_finding_id_is_refused_and_then_accepted(agent, wrong_id):
    run = fix(proposal(finding_id=wrong_id), proposal(), agent=agent)

    assert run["status"] == "final"
    assert (run["result"]["finding_id"], run["result"]["status"]) == ("F1", "proposed")
    assert "subprocess.run" in run["result"]["diff"]
    assert decisions(run["trace"]) == [REFUSED, None]
    assert run["trace"][0]["observation"]["message"] == (
        f"This answer was not accepted. Its finding_id is {wrong_id!r}, but the id of this finding is 'F1'. "
        "Send your proposal for this finding now, with finding_id 'F1'.")


def test_a_review_where_every_agent_slips_once_ends_with_a_ready_card():
    team = (PenTester(SlipsOnce(ScriptedPenTesterModel(), early_or_mislabelled)),
            Developer(SlipsOnce(ScriptedDeveloperModel(), early_or_mislabelled)),
            Tester(SlipsOnce(ScriptedTesterModel(), early_or_mislabelled)))
    report = Orchestrator(*team, Deadline(600)).review(FILE)["final_report"]

    assert report["status"] == "complete"
    assert [(card["line"], card["status"], card["attempts"]) for card in report["cards"]] == [(9, "ready", 1)]


def test_a_single_agent_that_slips_once_in_every_phase_ends_with_a_ready_card():
    agent = SoloAgent(SlipsOnce(ScriptedSoloModel(), early_or_mislabelled))
    report = SoloFlow(agent, Deadline(600)).review(FILE)["final_report"]

    assert report["status"] == "complete"
    assert [(card["line"], card["status"], card["attempts"]) for card in report["cards"]] == [(9, "ready", 1)]


# ---------- at most one refusal in a run, a question or an answer ----------

@pytest.mark.parametrize("agent", [PenTester, SoloAgent])
def test_a_refused_question_and_then_an_early_answer_ends_as_before(agent):
    run = scan(QUESTION, findings(), agent=agent)

    assert decisions(run["trace"]) == ["rejected: question_refused", None]
    assert run["status"] == "invalid_action"
    assert run["result"].startswith("final before running both tools on the file")


def test_a_refused_answer_and_then_a_question_goes_to_the_human():
    run = scan(findings(), QUESTION)

    assert decisions(run["trace"]) == [REFUSED, None]
    assert (run["status"], run["result"]) == ("clarify", QUESTION["text"])


def test_the_second_early_verdict_is_treated_as_before():
    approve = check(verdict("approve"), verdict("approve"))
    human = check(verdict("human", "first"), verdict("human", "second"))

    assert approve["status"] == "invalid_action"  # still blocked: no check ran
    assert (approve["verification"].verdict, approve["verification"].works) == ("human", "not_run")
    assert human["status"] == "final"  # still accepted
    assert (human["verification"].verdict, human["verification"].feedback) == ("human", "second")


def test_the_second_mislabelled_proposal_is_invalid_as_before():
    run = fix(proposal(finding_id="B605"), proposal(finding_id="B605"))

    assert (run["status"], run["result"]) == ("invalid_action", "proposal is for 'B605', expected 'F1'")


# ---------- every other problem still ends the run at once ----------

@pytest.mark.parametrize("run", [
    lambda: scan(ANALYZE, BANDIT, findings()),                  # drops the finding
    lambda: check(verdict("perfect"))["run"],                   # not a verdict
    lambda: check(RESCAN, TESTS, verdict("retry"))["run"],      # a retry without feedback
    lambda: fix({"kind": "final", "text": "done"}),             # no proposal
    lambda: fix(proposal(start_line="3")),                      # a line that is not a number
], ids=["dropped finding", "bad verdict", "empty retry", "no proposal", "bad line"])
def test_other_broken_rules_are_not_refused(run):
    done = run()

    assert done["status"] == "invalid_action"
    assert REFUSED not in decisions(done["trace"])


def test_a_final_without_a_file_is_not_refused():
    run = PenTester(PlanModel(findings())).run({"file_path": None, "actions": [], "observations": []})

    assert run["status"] == "invalid_action" and len(run["trace"]) == 1


# ---------- a refused answer is never a tool that ran, or a check ----------

def test_a_refused_final_that_carries_a_scanner_call_is_no_scan():
    hidden = findings(name="run_bandit", args={"file_path": FILE})

    run = scan(ANALYZE, hidden, GOOD_FINDINGS)
    assert run["result"] == "final before running both tools on the file (missing: run_bandit)"

    run = scan(ANALYZE, hidden, BANDIT, GOOD_FINDINGS)  # the real call still runs
    assert run["status"] == "final" and run["trace"][2]["decision"] == "executed"


def test_a_refused_verdict_that_carries_a_check_call_is_no_check():
    hidden = verdict("approve", name="rescan", args={"copy_id": "{copy}"})

    blocked = check(hidden, TESTS, verdict("approve"))
    assert blocked["status"] == "invalid_action"
    assert "rescan did not run" in blocked["verification"].feedback

    # And it is no failed check either: after the real checks the approve is allowed.
    approved = check(hidden, RESCAN, TESTS, verdict("approve"))
    assert approved["verification"].verdict == "approve"


def test_collect_checks_counts_only_tool_calls():
    refused = {"ok": False, "error": "answer_refused", "message": "..."}
    hidden = verdict("approve", name="rescan", args={"copy_id": "run-00000000"})

    checks = collect_checks([hidden], [refused], "run-00000000")

    assert (checks["closed"], checks["errors"]) == (None, [])


# ---------- --trace-out ----------

def test_trace_out_shows_the_refused_answer_with_its_decision(tmp_path, monkeypatch, capsys):
    real = ScriptedTesterModel.decide
    monkeypatch.setattr(ScriptedTesterModel, "decide", lambda self, state: SlipsOnce(
        type("Inner", (), {"decide": lambda _, s: real(self, s)})(), early_or_mislabelled).decide(state))
    path = tmp_path / "trace.json"

    main(["review", FILE, "--model", "scripted", "--trace-out", str(path)])
    steps = [line for line in json.loads(path.read_text(encoding="utf-8"))["lines"]
             if line["kind"] == "step" and line["agent"] == "tester"]

    assert [(line["step"], line["action"], line.get("decision")) for line in steps] == [
        (1, "final", REFUSED), (2, "tool", "executed"), (3, "tool", "executed"), (4, "final", None)]
    assert steps[0]["result"] == "done"
