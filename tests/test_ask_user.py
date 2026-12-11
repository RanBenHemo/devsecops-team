"""M2-2: reducers in ReviewState, node_log, and missing information with interrupt (ask_user).

Scripted models, no key and no network.
"""

import io
import json
import sys

import pytest

import config
import deadline as deadline_module
from agents.developer import Developer
from agents.pen_tester import PenTester
from agents.tester import Tester
from deadline import Deadline
from main import main
from models.scripted import ScriptedDeveloperModel, ScriptedPenTesterModel, ScriptedTesterModel
from orchestrator import Orchestrator, draw_mermaid, file_problem, question_of, run_config
from state import ADDED_FIELDS, apply_update

ROOT = config.PROJECT_ROOT
RUN = "a5a5a5a5"


def team(seconds=config.REVIEW_DEADLINE_SECONDS, events=None):
    on_event = events.append if events is not None else None
    return Orchestrator(PenTester(ScriptedPenTesterModel()), Developer(ScriptedDeveloperModel()),
                        Tester(ScriptedTesterModel()), Deadline(seconds), on_event=on_event)


def nodes(state):
    return [entry["node"] for entry in state["node_log"]]


# ---------- reducers ----------

def test_the_lists_that_grow_have_a_reducer():
    assert set(ADDED_FIELDS) == {"cards", "not_done", "node_log"}


def test_apply_update_adds_to_the_reduced_fields_and_replaces_the_rest():
    state = {"cards": [{"id": "F1"}], "not_done": [], "node_log": [], "finding": {"id": "F1"}}
    merged = apply_update(state, {"cards": [{"id": "F2"}], "finding": None})

    assert merged["cards"] == [{"id": "F1"}, {"id": "F2"}]
    assert merged["finding"] is None
    assert state["cards"] == [{"id": "F1"}]  # the old state is not changed


def test_every_node_returns_only_its_new_items_and_node_log_has_one_entry_per_node_run():
    orchestrator = team()
    start = {"run_id": RUN, "file_path": "samples/login.py", "questions": 0, "queue": [], "finding": None,
             "attempts": [], "proposal": None, "cards": [], "not_done": [], "node_log": [], "stop_reason": None,
             "findings_report": None, "runs": {"pen_tester": None, "developer": [], "tester": []}}
    updates = list(orchestrator.graph.stream(start, run_config(RUN), stream_mode="updates"))

    ran = [name for update in updates for name in update]
    for update in updates:
        for name, changed in update.items():
            assert len(changed["node_log"]) == 1 and changed["node_log"][0]["node"] == name
            assert len(changed.get("cards", [])) <= 1  # at most one new card, never the whole list
    final = orchestrator.graph.get_state(run_config(RUN)).values
    assert nodes(final) == ran
    assert ran[0] == "scan" and ran[-1] == "report"
    assert sorted(card["id"] for card in final["cards"]) == ["F1", "F2", "F3"]  # no card twice
    assert final["final_report"]["status"] == "complete" and final["not_done"] == []


def test_node_log_is_readable():
    state = team().review("samples/login.py")

    assert state["node_log"][0] == {"node": "scan", "finding_id": None, "summary": "3 real finding(s)"}
    assert {"node": "next_finding", "finding_id": "F1", "summary": "next: F1"} in state["node_log"]
    assert state["node_log"][-1] == {"node": "report", "finding_id": None, "summary": "report: complete"}


def test_a_report_that_stops_early_does_not_repeat_not_done():
    # The agents here have no deadline, so scan runs; next_finding then stops on the passed deadline.
    state = team(seconds=0).review("samples/login.py")

    assert state["stop_reason"] == "run deadline passed"
    assert state["not_done"] == ["F1", "F2", "F3"]  # report added them once, through the reducer
    assert state["final_report"]["not_done"] == ["F1", "F2", "F3"]


# ---------- the file checks: the command line path and every answer ----------

@pytest.mark.parametrize("file_path, problem", [
    (None, "no file was given"),
    ("", "no file was given"),
    ("   ", "no file was given"),
    ("samples/notes.txt", "is not a .py file"),
    ("samples/missing.py", "was not found in the project"),
    ("../../etc/passwd", "is outside the project"),
    ("samples/../../outside.py", "is outside the project"),
    ("samples/login.py", None),
    (str(ROOT / "samples" / "login.py"), None),  # an absolute path inside the project, as on the command line
])
def test_file_problem(file_path, problem):
    assert file_problem(file_path) == problem


def test_an_absolute_path_outside_the_project_is_refused_even_if_it_exists(tmp_path):
    outside = tmp_path / "evil.py"
    outside.write_text("print('hi')\n")
    assert file_problem(str(outside)) == "is outside the project"


def test_a_nul_character_is_refused():
    assert file_problem("samples/lo\x00gin.py") is not None


# ---------- missing information: interrupt, then resume ----------

def test_no_file_stops_in_ask_user_before_any_tool_runs():
    events = []
    orchestrator = team(events=events)
    state = orchestrator.review(None, RUN)

    assert question_of(state) == "No file was given. Which .py file inside the project should I review?"
    assert state["__interrupt__"][0].value["run_id"] == RUN
    snapshot = orchestrator.graph.get_state(run_config(RUN))
    assert snapshot.next == ("ask_user",)
    assert snapshot.values["runs"]["pen_tester"] is None  # pen_tester never ran, so no tool ran
    assert snapshot.values["node_log"] == []
    assert "final_report" not in state
    assert events == []  # nothing before interrupt(): not even the --trace line


def test_resume_on_the_same_thread_finishes_the_run():
    events = []
    orchestrator = team(events=events)
    orchestrator.review(None, RUN)

    state = orchestrator.resume(RUN, "samples/login.py\n")

    assert question_of(state) is None
    assert state["final_report"]["status"] == "complete"
    assert state["final_report"]["run_id"] == RUN
    assert state["file_path"] == "samples/login.py"
    assert nodes(state)[:2] == ["ask_user", "scan"]
    assert state["node_log"][0] == {"node": "ask_user", "finding_id": None, "summary": "answer 1: samples/login.py"}
    assert [e["graph"] for e in events].count("ask_user") == 1  # the node ran twice, the side effect once


def test_a_bad_command_line_path_is_asked_about_like_a_missing_one():
    orchestrator = team()
    state = orchestrator.review("samples/notes.txt", RUN)

    assert question_of(state) == "'samples/notes.txt' is not a .py file. Which .py file inside the project should I review?"


@pytest.mark.parametrize("answer", ["../../etc/passwd", "OUTSIDE"])
def test_an_answer_outside_the_project_is_refused_and_asked_again(tmp_path, answer):
    if answer == "OUTSIDE":
        outside = tmp_path / "evil.py"
        outside.write_text("print('hi')\n")
        answer = str(outside)
    orchestrator = team()
    orchestrator.review(None, RUN)

    state = orchestrator.resume(RUN, answer)

    assert question_of(state).startswith(repr(answer[:100]) + " is outside the project.")
    snapshot = orchestrator.graph.get_state(run_config(RUN))
    assert snapshot.next == ("ask_user",)
    assert snapshot.values["runs"]["pen_tester"] is None  # the answer never reached a tool
    state = orchestrator.resume(RUN, "samples/login.py")
    assert state["final_report"]["status"] == "complete"


def test_an_empty_answer_ends_the_run_in_a_controlled_way():
    orchestrator = team()
    orchestrator.review(None, RUN)

    state = orchestrator.resume(RUN, "  \n")

    assert state["stop_reason"] == "no file was given"
    assert state["not_done"] == ["all findings"]
    assert state["final_report"]["status"] == "error"
    assert nodes(state) == ["ask_user", "report"]


def test_at_most_max_questions_then_a_controlled_end():
    orchestrator = team()
    state = orchestrator.review(None, RUN)
    asked = 0
    while question_of(state) is not None:
        asked += 1
        state = orchestrator.resume(RUN, f"samples/missing{asked}.py")

    assert asked == config.MAX_QUESTIONS == 3
    assert state["stop_reason"] == "no usable file after 3 answers"
    assert state["not_done"] == ["all findings"]
    assert state["final_report"]["status"] == "error"
    assert state["runs"]["pen_tester"] is None
    assert nodes(state) == ["ask_user", "ask_user", "ask_user", "report"]


def test_the_time_spent_waiting_for_the_human_does_not_count(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(deadline_module, "now", lambda: clock[0])
    orchestrator = team(seconds=60)
    orchestrator.review(None, RUN)

    clock[0] += 3600  # the human answers an hour later: far past the 60 seconds
    assert orchestrator.deadline.passed()
    state = orchestrator.resume(RUN, "samples/login.py")

    assert state["final_report"]["status"] == "complete"
    assert state["stop_reason"] is None
    assert not orchestrator.deadline.hit
    assert orchestrator.deadline.end == clock[0] + 60  # a fresh deadline, started at the resume


def test_two_runs_wait_and_finish_apart():
    orchestrator = team()
    other = "b6b6b6b6"
    orchestrator.review(None, RUN)
    finished = orchestrator.review("samples/injection.py", other)

    state = orchestrator.resume(RUN, "samples/login.py")

    assert finished["final_report"]["file"] == "samples/injection.py"
    assert state["final_report"]["file"] == "samples/login.py"
    assert {c["file"] for c in state["cards"]} == {"samples/login.py"}
    assert orchestrator.graph.get_state(run_config(other)).values["node_log"][0]["node"] == "scan"


# ---------- main.py review with no file ----------

class Terminal(io.StringIO):
    """stdin of a person at a terminal, who types the given lines."""

    def isatty(self):
        return True


def test_review_with_no_file_and_no_terminal_exits_with_4(capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))

    code = main(["review"])
    output = json.loads(capsys.readouterr().out)

    assert code == 4
    assert output["status"] == "needs_input"
    assert output["question"].startswith("No file was given.")
    assert output["message"] == "Run again with a file: main.py review <file.py>"
    assert "resume" not in json.dumps(output).lower()  # the run cannot be resumed after the process exits
    assert not config.REPORTS_DIR.exists()  # nothing was written


def test_review_in_a_terminal_asks_and_goes_on(capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", Terminal("../../etc/passwd\nsamples/login.py\n"))

    code = main(["review", "samples/notes.txt"])
    captured = capsys.readouterr()
    report = json.loads(captured.out)

    assert code == 1  # real findings
    assert report["file"] == "samples/login.py" and report["status"] == "complete"
    assert "'samples/notes.txt' is not a .py file." in captured.err
    assert "'../../etc/passwd' is outside the project." in captured.err


def test_review_in_a_terminal_with_an_empty_answer_writes_an_error_report(capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", Terminal("\n"))

    code = main(["review"])
    report = json.loads(capsys.readouterr().out)

    assert code == 2
    assert report["status"] == "error"
    assert report["stop_reason"] == "no file was given"
    assert "no-file-" in report["report_files"]["json"]  # no file name, so a safe one


# ---------- the drawing in the docs ----------

def test_the_docs_have_the_mermaid_of_the_team_graph():
    mermaid = draw_mermaid(team())
    docs = (ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8").replace("\r\n", "\n")

    assert "ask_user(ask_user)" in mermaid
    assert mermaid.strip() in docs
