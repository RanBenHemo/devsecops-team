"""The single agent (main.py review --team single): one agent, one model, the team's steps and rules.

Scripted model (the real model's tests are in tests/test_llm_solo.py). The run only
reads samples/login.py; apply writes only to a copy of it inside a temporary project,
never to samples/.
"""

import hashlib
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
from tools.errors import failure
from tools.registry import execute

ROOT = config.PROJECT_ROOT
LOGIN = ROOT / "samples" / "login.py"
TRACE = ROOT / "docs" / "traces" / "single_agent_run.json"
# The same three findings and card statuses as the team (samples/EXPECTED.md, scripted developer).
EXPECTED_CARDS = [("F1", 5, "CWE-798", "ready"), ("F2", 10, "CWE-89", "ready"),
                  ("F3", 18, "CWE-78", "ready")]
# docs/team_vs_single.json is the milestone 1 record: it was made when the scripted developer
# fixed only hardcoded_secret, and it is kept as it was.
MILESTONE1_CARDS = [("F1", 5, "CWE-798", "ready"), ("F2", 10, "CWE-89", "needs_you"),
                    ("F3", 18, "CWE-78", "needs_you")]
FINDING = {"id": "F1", "cwe": "CWE-798", "rule": "hardcoded_secret", "line": 5, "evidence": "x",
           "verdict": "real", "reason": "rule match", "sources": [], "message": ""}
APPLY = {"kind": "tool", "name": "apply", "args": {"report_path": "reports/x.json", "ids": ["F1"]}}


class FixedModel(DecisionModel):
    """Returns the given actions in order, then the last one again."""

    def __init__(self, *actions):
        self.actions = list(actions)

    def decide(self, state):
        return self.actions.pop(0) if len(self.actions) > 1 else self.actions[0]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def solo_review(file_path="samples/login.py", max_steps=config.SOLO_MAX_STEPS, on_end=None):
    agent = SoloAgent(ScriptedSoloModel(), max_steps)
    agent.on_end = on_end
    return SoloFlow(agent, Deadline(config.REVIEW_DEADLINE_SECONDS)).review(file_path)


def team_review(file_path="samples/login.py"):
    return Orchestrator(PenTester(ScriptedPenTesterModel()), Developer(ScriptedDeveloperModel()),
                        Tester(ScriptedTesterModel()), Deadline(config.REVIEW_DEADLINE_SECONDS)).review(file_path)


def cards(report):
    return sorted((card["id"], card["line"], card["cwe"], card["status"]) for card in report["cards"])


# ---------- the same result as the team on login.py ----------

def test_the_single_agent_gives_the_same_findings_and_cards_as_the_team():
    before = sha256(LOGIN)

    single = solo_review()["final_report"]
    team = team_review()["final_report"]

    assert cards(single) == EXPECTED_CARDS == cards(team)
    assert single["status"] == team["status"] == "complete"
    assert sha256(LOGIN) == before == single["sha256"]  # login.py was never written


def test_the_single_report_has_the_same_format_as_the_team_report():
    single = solo_review()["final_report"]
    team = team_review()["final_report"]

    assert set(single) == set(team)
    for mine, theirs in zip(single["cards"], team["cards"]):
        assert set(mine) == set(theirs)
        assert mine["change"] == theirs["change"]
    assert single["model_requests"] == {"solo": 0}  # one agent, one model


def test_one_agent_does_every_run():
    ends = []

    solo_review(on_end=lambda name, finding_id, status: ends.append((name, finding_id, status)))

    # scan, then fix and check each of F1, F2 and F3.
    assert ends == [("solo", None, "final"), ("solo", "F1", "final"), ("solo", "F1", "final"),
                    ("solo", "F2", "final"), ("solo", "F2", "final"),
                    ("solo", "F3", "final"), ("solo", "F3", "final")]


def test_main_review_team_single(capsys):
    assert main(["review", "samples/login.py", "--team", "single"]) == 1

    report = json.loads(capsys.readouterr().out)
    assert cards(report) == EXPECTED_CARDS and report["model_requests"] == {"solo": 0}


def test_team_single_with_a_real_model_and_no_key_stops_before_any_request(capsys, monkeypatch):
    # Since step 23 the single agent has a real model (models/llm_solo.py); without a key it stops.
    monkeypatch.delenv("SOLO_PROVIDER", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    assert main(["review", "samples/login.py", "--team", "single", "--model", "llm"]) == 2
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "error" and report["cards"] == []
    assert report["model_requests"] == {"solo": 0}
    assert "missing_api_key" in json.dumps(report)


def test_the_saved_single_trace_has_only_the_solo_agent():
    trace = json.loads(TRACE.read_text(encoding="utf-8"))

    assert trace["team"] == "single" and trace["model"] == "scripted"
    assert {line["agent"] for line in trace["lines"] if "agent" in line} == {"solo"}


def test_the_saved_comparison_is_scripted_and_both_setups_agree():
    data = json.loads((ROOT / "docs" / "team_vs_single.json").read_text(encoding="utf-8"))
    team, single = data["results"]["team"], data["results"]["single"]

    assert data["model"] == "scripted" and data["note"].startswith("SCRIPTED")
    assert sorted((c, team["cards"][c]) for c in team["cards"]) == [(c, s) for c, _, _, s in MILESTONE1_CARDS]
    for key in ("findings", "cards", "report_status", "agent_runs", "agent_steps", "tool_calls"):
        assert team[key] == single[key], key
    assert team["agents"] == ["developer", "pen_tester", "tester"] and single["agents"] == ["solo"]


# ---------- the status rules ----------

def test_no_file_path_gives_clarify_with_no_tool_run():
    run = SoloAgent(ScriptedSoloModel()).review(None)

    assert run["status"] == "clarify"
    assert [entry["action"]["kind"] for entry in run["trace"]] == ["clarify"]

    state = solo_review(None)
    assert state["final_report"]["status"] == "error"
    assert state["stop_reason"].startswith("solo: clarify")


def test_a_small_max_steps_gives_budget_exhausted():
    run = SoloAgent(ScriptedSoloModel(), max_steps=1).review("samples/login.py")

    assert run["status"] == "budget_exhausted"
    assert [entry["action"]["name"] for entry in run["trace"]] == ["analyze_code"]

    report = solo_review(max_steps=1)["final_report"]
    assert report["status"] == "error" and "budget_exhausted" in report["stop_reason"]


def test_a_tool_outside_the_allowlist_is_refused():
    assert execute("solo", APPLY, ROOT) == failure("tool_not_allowed", 0)

    run = SoloAgent(FixedModel(APPLY), max_steps=2).review("samples/login.py")

    assert run["trace"][0]["decision"] == "rejected: tool_not_allowed"
    assert run["trace"][0]["attempts"] == []  # it never ran
    assert run["status"] == "budget_exhausted"


# ---------- the team's rules, by phase ----------

@pytest.mark.parametrize("agent_state, expected", [
    ({"file_path": "samples/login.py"}, "scan"),
    ({"file_path": "samples/login.py", "finding": FINDING}, "fix"),
    ({"file_path": "samples/login.py", "finding": FINDING, "copy_id": "run-abcd1234-F1-1"}, "verify"),
])
def test_the_phase_comes_from_the_state(agent_state, expected):
    assert phase(agent_state) == expected


def test_scan_a_final_before_both_scanners_is_invalid():
    final = {"kind": "final", "text": "done", "report": {"findings": []}}

    run = SoloAgent(FixedModel(final)).review("samples/login.py")

    assert run["status"] == "invalid_action"
    assert "before running both tools" in run["result"]


def test_fix_a_change_far_from_the_finding_is_invalid():
    final = {"kind": "final", "text": "fix", "proposal": {
        "finding_id": "F1", "status": "proposed", "start_line": 20, "end_line": 20,
        "replacement": "x = 1", "explanation": "far away"}}

    run = SoloAgent(FixedModel(final)).fix_one("samples/login.py", FINDING)

    assert run["status"] == "invalid_action" and "from the finding" in run["result"]


def test_fix_the_diff_is_made_by_the_application():
    run = SoloAgent(ScriptedSoloModel()).fix_one("samples/login.py", FINDING)

    assert run["status"] == "final"
    made = execute("solo", {"kind": "tool", "name": "make_diff", "args": {
        "file_path": "samples/login.py", "start_line": run["result"]["start_line"],
        "end_line": run["result"]["end_line"], "replacement": run["result"]["replacement"]}}, ROOT)
    assert run["result"]["diff"] == made["diff"]


def test_verify_approve_without_passing_checks_is_invalid():
    final = {"kind": "final", "text": "ok", "verification": {"finding_id": "F1", "verdict": "approve", "feedback": ""}}
    state = {"file_path": "samples/login.py", "finding": FINDING, "copy_id": "run-abcd1234-F1-1",
             "actions": [], "observations": []}

    run = SoloAgent(FixedModel(final)).run(state)

    assert run["status"] == "invalid_action" and run["result"].startswith("approve is not allowed")


# ---------- main.py apply works on a single-agent report ----------

def test_apply_works_on_a_single_agent_report(tmp_path, monkeypatch, capsys):
    report = solo_review()["final_report"]
    # A temporary project whose only Python file is a copy of login.py (the same bytes, so the same sha256).
    target_name = ".work/target/login.py"
    root = tmp_path / "project"
    target = root / target_name
    target.parent.mkdir(parents=True)
    target.write_bytes(LOGIN.read_bytes())
    monkeypatch.setattr(config, "PROJECT_ROOT", root)
    monkeypatch.setattr(config, "WORK_DIR", root / ".work")
    path = tmp_path / "report.json"
    path.write_text(json.dumps({**report, "file": target_name}), encoding="utf-8")

    assert main(["apply", str(path), "--ids", "F1"]) == 0
    assert "hunter2" not in target.read_text(encoding="utf-8")


# ---------- a question the application does not pass on (step 32) ----------

QUESTION = {"kind": "clarify", "text": "Please provide the Bandit scan results."}


def test_the_scan_phase_refuses_a_question_for_a_tool_result_once():
    def call(name):
        return {"kind": "tool", "name": name, "args": {"file_path": "samples/clean.py"}}

    final = {"kind": "final", "text": "done", "report": {"findings": []}}
    model = FixedModel(call("analyze_code"), QUESTION, call("run_bandit"), final)
    run = SoloAgent(model).review("samples/clean.py")
    assert (run["status"], run["result"]["status"]) == ("final", "no_findings")
    assert run["trace"][1]["decision"] == "rejected: question_refused"

    run = SoloAgent(FixedModel(QUESTION)).review("samples/clean.py")  # it asks again
    assert run["status"] == "clarify" and len(run["trace"]) == 2


@pytest.mark.parametrize("more, expected", [({}, "fix"), ({"copy_id": "0123abcd"}, "verify")])
def test_a_question_in_the_fix_and_verify_phases_still_ends_the_run(more, expected):
    state = {"file_path": "samples/login.py", "finding": FINDING, "actions": [], "observations": [], **more}
    assert phase(state) == expected

    run = SoloAgent(FixedModel(QUESTION)).run(state)

    assert run["status"] == "clarify" and len(run["trace"]) == 1
