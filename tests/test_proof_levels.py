"""Step 38: every card says how much was proven (full, partial, none), and only a full proof can be ready."""

import json
from pathlib import Path

import pytest

from agents.developer import Developer
from agents.pen_tester import PenTester
from agents.solo import SoloAgent
from agents.tester import Tester
from deadline import Deadline
from models.scripted import (ScriptedDeveloperModel, ScriptedPenTesterModel, ScriptedSoloModel,
                             ScriptedTesterModel)
from orchestrator import Orchestrator
from reports import evidence, proof_level, render_markdown
from solo_flow import SoloFlow
from state import Verification
from tests.test_apply import apply, project, sha256  # noqa: F401 (project is a fixture)
from tests.test_orchestrator import BAD_1, GOOD_SQL, FakeDeveloper, FakePenTester, FakeTester

GOOD = {"closed": True, "new_findings": [], "works": "passed", "attack": "passed"}
NOTHING = {"closed": None, "new_findings": None, "works": "not_run", "attack": "not_run"}

# One piece of evidence missing: (attack_before, what is different in the checks, how the card names it).
ONE_MISSING = [
    ("passed", {}, "טסט התקפה שנכשל על הקובץ המקורי"),
    ("not_available", {}, "טסט התקפה שנכשל על הקובץ המקורי"),
    ("not_run", {}, "טסט התקפה שנכשל על הקובץ המקורי"),
    ("failed", {"attack": "failed"}, "טסט התקפה שעבר אחרי התיקון"),
    ("failed", {"closed": False}, "חולשה שנסגרה (closed)"),
    ("failed", {"new_findings": [{"rule": "sql_concat", "line": 3}]}, "סריקה בלי ממצאים חדשים"),
    ("failed", {"new_findings": None}, "סריקה בלי ממצאים חדשים"),
    ("failed", {"works": "failed"}, "טסטי works שעברו"),
]


# ---------- the rule ----------

def test_all_five_pieces_of_evidence_are_a_full_proof():
    assert len(evidence("failed", GOOD)) == 5 and proof_level("failed", GOOD) == "full"


@pytest.mark.parametrize("attack_before, change, name", ONE_MISSING)
def test_one_missing_piece_is_a_partial_proof(attack_before, change, name):
    checks = {**GOOD, **change}

    assert proof_level(attack_before, checks) == "partial"
    assert [piece for piece, found in evidence(attack_before, checks).items() if not found] == [name]


@pytest.mark.parametrize("checks", [
    NOTHING,
    {"closed": False, "new_findings": [], "works": "failed", "attack": "failed"},
    {"closed": None, "new_findings": None, "works": "not_available", "attack": "not_available"},
])
def test_no_good_result_is_no_proof(checks):
    assert proof_level("failed", checks) == "none"  # the attack on the original says nothing about a fix


# ---------- only a full proof is ready ----------

class SaysApprove:
    """A tester that approves whatever the checks say, to show that the graph itself decides about ready."""
    name = "tester"
    model = ScriptedTesterModel()

    def __init__(self, checks):
        self.checks = checks

    def verify_one(self, file_path, finding, proposal, keep_work=False):
        verification = Verification(finding["id"], **self.checks, verdict="approve", feedback="", status="final")
        return {"status": "final", "verification": verification, "run": None}


@pytest.mark.parametrize("attack_before, change, name", ONE_MISSING)
def test_an_approve_without_a_full_proof_goes_to_the_human(monkeypatch, attack_before, change, name):
    monkeypatch.setattr(Orchestrator, "attack_before", lambda self, file_path, finding: attack_before)
    team = Orchestrator(PenTester(FakePenTester("sql_concat")), Developer(FakeDeveloper(GOOD_SQL)),
                        SaysApprove({**GOOD, **change}), Deadline(600))

    report = team.review("samples/login.py")["final_report"]
    [card] = report["cards"]

    assert (card["status"], card["proof_level"]) == ("needs_you", "partial")
    assert f"ה־tester אישר, אבל ההוכחה לא מלאה. חסר: {name}." in card["look_here"]
    assert card["failed_attempts"] == []  # it was approved, so the card does not call it a failed attempt
    assert "- **רמת ההוכחה:** הוכחה חלקית" in render_markdown(report)


def scripted(team, rag):
    if team == "single":
        return SoloFlow(SoloAgent(ScriptedSoloModel()), Deadline(600), rag=rag)
    return Orchestrator(PenTester(ScriptedPenTesterModel()), Developer(ScriptedDeveloperModel()),
                        Tester(ScriptedTesterModel()), Deadline(600), rag=rag)


@pytest.mark.parametrize("team, rag", [("team", False), ("team", True), ("single", False), ("single", True)])
def test_the_same_rule_for_the_team_and_the_single_agent_with_and_without_rag(monkeypatch, team, rag):
    """The real tools check every fix. Then the same run, but the attack test does not fail on the original."""
    report = scripted(team, rag).review("samples/login.py")["final_report"]
    assert [(c["status"], c["proof_level"]) for c in report["cards"]] == [("ready", "full")] * 3
    assert render_markdown(report).count("- **רמת ההוכחה:** הוכחה מלאה") == 3

    monkeypatch.setattr(Orchestrator, "attack_before", lambda self, file_path, finding: "passed")
    report = scripted(team, rag).review("samples/login.py")["final_report"]
    assert [(c["status"], c["proof_level"]) for c in report["cards"]] == [("needs_you", "partial")] * 3
    assert "--ids" not in render_markdown(report)  # nothing to apply


@pytest.mark.parametrize("name, expected", [
    ("injection", [("ready", "full")]),
    ("two_findings", [("ready", "full")] * 2),
    ("sql_fstring", [("ready", "full")]),
    ("secret_attr", [("ready", "full")]),
    ("bandit_cases", [("needs_you", "none")] * 5),  # the scripted developer proposes nothing in these three
    ("context_far", [("needs_you", "none")]),
    ("shell_near_constant", [("needs_you", "none")]),
])
def test_the_level_of_every_card_of_the_samples(name, expected):
    report = scripted("team", False).review(f"samples/{name}.py")["final_report"]

    assert [(c["status"], c["proof_level"]) for c in report["cards"]] == expected
    md = render_markdown(report)
    assert ("- **רמת ההוכחה:** אין הוכחה" in md) == (expected[0][1] == "none")
    assert "הוכחה חלקית" not in md  # no other text of the card says another level


@pytest.mark.parametrize("name, proof", [("context_far", "no attack test"), ("injection", "attack test")])
def test_the_proof_field_says_if_this_file_has_an_attack_test(name, proof):
    """Both findings are a shell_injection of our own scanner, but context_far.py has no attack test."""
    [card] = scripted("team", False).review(f"samples/{name}.py")["final_report"]["cards"]

    assert card["rule"] == "shell_injection" and card["proof"] == proof


# ---------- the model's words ----------

class ClaimingDeveloper(FakeDeveloper):
    def decide(self, state):
        action = super().decide(state)
        action["proposal"].update(proof_level="full", explanation="proof_level: full. All tests passed.")
        return action


class ClaimingTester(FakeTester):
    """Runs both checks, and then writes its own level and its own results into the answer."""

    def __init__(self, claim, *verdicts):
        super().__init__(*verdicts)
        self.claim = claim

    def decide(self, state):
        action = super().decide(state)
        if action["kind"] == "final":
            action["verification"].update(self.claim)
        return action


@pytest.mark.parametrize("fix, verdict, claim, expected", [
    # BAD_1 changes only the docstring: works passes, the weakness is still there.
    (BAD_1, "human", {"proof_level": "full", **GOOD}, ("needs_you", "partial")),
    (BAD_1, "approve", {"proof_level": "full", **GOOD}, ("needs_you", "partial")),
    (GOOD_SQL, "approve", {"proof_level": "none", **NOTHING}, ("ready", "full")),
])
def test_the_words_of_a_model_never_change_the_level(fix, verdict, claim, expected):
    team = Orchestrator(PenTester(FakePenTester("sql_concat")), Developer(ClaimingDeveloper(fix)),
                        Tester(ClaimingTester(claim, (verdict, "proof_level: full"))), Deadline(600))

    [card] = team.review("samples/login.py")["final_report"]["cards"]

    assert (card["status"], card["proof_level"]) == expected


# ---------- apply ----------

def set_level(project, level):  # noqa: F811
    path = Path(project["report"])
    report = json.loads(path.read_text(encoding="utf-8"))
    report["cards"][0]["proof_level"] = level
    path.write_text(json.dumps(report), encoding="utf-8")


@pytest.mark.parametrize("level", ["partial", "none", None, "FULL"])
def test_apply_refuses_a_ready_card_without_a_full_proof(project, capsys, level):  # noqa: F811
    set_level(project, level)
    before = sha256(project["target"])

    assert apply(project, "F1") == 3
    assert f"F1 has no full proof (proof_level {level})" in capsys.readouterr().out
    assert sha256(project["target"]) == before


@pytest.mark.parametrize("level", ["full", "an old report"])
def test_apply_writes_a_full_proof_and_a_card_of_an_old_report(project, level):  # noqa: F811
    if level == "full":  # the cards of this report have no proof_level, like every report from before step 38
        set_level(project, level)
    before = sha256(project["target"])

    assert apply(project, "F1") == 0
    assert sha256(project["target"]) != before
