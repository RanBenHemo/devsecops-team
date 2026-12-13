"""M2-3: the four paths of milestone 2, checkpointer isolation, and the saved path traces.

Scripted models only: no API key and no network.
"""

import json
import sys

import config
from agents.developer import Developer
from agents.pen_tester import PenTester
from agents.tester import Tester
from deadline import Deadline
from models.scripted import ScriptedDeveloperModel, ScriptedPenTesterModel, ScriptedTesterModel
from orchestrator import Orchestrator, question_of, run_config
from tools import registry
from tools.mocks import MOCK_transient

sys.path.insert(0, str(config.PROJECT_ROOT / "scripts"))
import make_path_traces  # noqa: E402

TRACES = config.PROJECT_ROOT / "docs" / "traces"
LOGIN = "samples/login.py"
INJECTION = "samples/injection.py"

SUCCESS_NODES = [
    "scan",
    "next_finding", "develop", "verify",
    "next_finding", "develop",
    "next_finding", "develop",
    "next_finding",
    "report",
]


def team(pen_tester_max_steps=config.MAX_STEPS, seconds=config.REVIEW_DEADLINE_SECONDS):
    return Orchestrator(
        PenTester(ScriptedPenTesterModel(), max_steps=pen_tester_max_steps),
        Developer(ScriptedDeveloperModel()),
        Tester(ScriptedTesterModel()),
        Deadline(seconds),
    )


def nodes(state):
    return [entry["node"] for entry in state["node_log"]]


def card_statuses(report):
    return {card["id"]: card["status"] for card in report["cards"]}


# ---------- 1. success ----------

def test_success():
    state = team().review(LOGIN, "aaaa1111")
    report = state["final_report"]

    assert nodes(state) == SUCCESS_NODES
    assert state["stop_reason"] is None
    assert state["not_done"] == []
    assert report["status"] == "complete"
    assert report["file"] == LOGIN
    assert card_statuses(report) == {"F1": "ready", "F2": "needs_you", "F3": "needs_you"}


# ---------- 2. missing information ----------

def test_missing_info():
    run_id = "bbbb2222"
    orchestrator = team()

    paused = orchestrator.review(None, run_id)

    assert "__interrupt__" in paused
    assert question_of(paused) == "No file was given. Which .py file inside the project should I review?"
    snapshot = orchestrator.graph.get_state(run_config(run_id))
    assert snapshot.next == ("ask_user",)
    assert snapshot.values["runs"] == {"pen_tester": None, "developer": [], "tester": []}
    assert snapshot.values["node_log"] == []
    assert "final_report" not in paused

    final = orchestrator.resume(run_id, LOGIN)
    report = final["final_report"]

    assert question_of(final) is None
    assert nodes(final) == ["ask_user"] + SUCCESS_NODES
    assert final["stop_reason"] is None
    assert report["status"] == "complete"
    assert report["run_id"] == run_id
    assert report["file"] == LOGIN
    assert card_statuses(report) == {"F1": "ready", "F2": "needs_you", "F3": "needs_you"}


# ---------- 3. transient failure ----------

def test_transient(monkeypatch):
    real_bandit = registry.FUNCTIONS["run_bandit"]
    monkeypatch.setitem(registry.FUNCTIONS, "run_bandit", MOCK_transient(real_bandit, failures=1))

    state = team().review(LOGIN, "cccc3333")
    report = state["final_report"]
    bandit_step = next(step for step in state["runs"]["pen_tester"] if step["action"].get("name") == "run_bandit")

    assert [a.get("error", "ok") for a in bandit_step["attempts"]] == ["timeout", "ok"]
    assert nodes(state) == SUCCESS_NODES
    assert state["stop_reason"] is None
    assert report["status"] == "complete"
    assert card_statuses(report) == {"F1": "ready", "F2": "needs_you", "F3": "needs_you"}


def test_transient_all_attempts_fail(monkeypatch):
    real_bandit = registry.FUNCTIONS["run_bandit"]
    monkeypatch.setitem(registry.FUNCTIONS, "run_bandit", MOCK_transient(real_bandit, failures=config.MAX_ATTEMPTS))

    state = team().review(LOGIN, "dddd4444")
    report = state["final_report"]
    bandit_step = next(step for step in state["runs"]["pen_tester"] if step["action"].get("name") == "run_bandit")

    assert [a.get("error", "ok") for a in bandit_step["attempts"]] == ["timeout"] * config.MAX_ATTEMPTS
    assert nodes(state) == ["scan", "report"]
    assert nodes(state)[-1] == "report"
    assert state["stop_reason"] and "timeout" in state["stop_reason"]
    assert report["status"] == "error"
    assert report["stop_reason"] == state["stop_reason"]
    assert report["not_done"] == ["all findings"]
    assert report["cards"] == []


# ---------- 4. budget exhaustion ----------

def test_budget():
    ended = []
    orchestrator = team(pen_tester_max_steps=1)
    orchestrator.pen_tester.on_end = lambda *args: ended.append(args)

    state = orchestrator.review(LOGIN, "eeee5555")
    report = state["final_report"]

    assert ended == [("pen_tester", None, "budget_exhausted")]
    assert nodes(state) == ["scan", "report"]
    assert state["stop_reason"] and "budget_exhausted" in state["stop_reason"]
    assert report["status"] == "error"
    assert report["stop_reason"] == state["stop_reason"]
    assert report["not_done"] == ["all findings"]
    assert report["cards"] == []


# ---------- 5. stop and resume, and two conversations ----------

def test_stop_resume_and_two_conversations():
    run_a, run_b, unused = "a1a10001", "b2b20002", "c3c30003"
    orchestrator = team()

    paused_a = orchestrator.review(None, run_a)
    assert question_of(paused_a) is not None
    assert orchestrator.graph.get_state(run_config(run_a)).next == ("ask_user",)

    state_b = orchestrator.review(INJECTION, run_b)
    assert state_b["final_report"]["status"] == "complete"
    assert nodes(state_b)[0] == "scan" and nodes(state_b)[-1] == "report"
    assert orchestrator.graph.get_state(run_config(run_a)).next == ("ask_user",)

    state_a = orchestrator.resume(run_a, LOGIN)
    assert state_a["final_report"]["status"] == "complete"
    assert nodes(state_a) == ["ask_user"] + SUCCESS_NODES

    saved_a = orchestrator.graph.get_state(run_config(run_a)).values
    saved_b = orchestrator.graph.get_state(run_config(run_b)).values
    text_a = json.dumps(saved_a, default=str)
    text_b = json.dumps(saved_b, default=str)

    assert INJECTION not in text_a and "injection.py" not in text_a and run_b not in text_a
    assert LOGIN not in text_b and "login.py" not in text_b and run_a not in text_b
    assert orchestrator.graph.get_state(run_config(unused)).values == {}


# ---------- 6. saved traces match a fresh run ----------

def test_saved_traces_match_fresh_run():
    fresh = make_path_traces.build_all_traces()

    for _, filename in make_path_traces.TRACE_FILES:
        saved_path = TRACES / filename
        assert saved_path.is_file(), f"missing trace file: {filename}"
        saved = json.loads(saved_path.read_text(encoding="utf-8"))
        assert saved == fresh[filename]
        assert saved["label"] == make_path_traces.LABEL
        text = json.dumps(saved)
        assert "latency_ms" not in text and "created" not in text

    missing = json.loads((TRACES / "path_missing_info.json").read_text(encoding="utf-8"))
    assert missing["steps"][0]["node"] == "__interrupt__"
    assert "question" in missing["steps"][0]["changed"]
    assert missing["steps"][1]["node"] == "ask_user"
