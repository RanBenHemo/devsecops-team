"""M2-1: the agent loop as a LangGraph subgraph (agents/agent_graph.py).

Three kinds of checks:
- equivalence: the subgraph gives the same runs as the lesson 4 while loop
  (lesson4_loop/base_agent_loop.py): the same status, result and trace, the same
  dict for the model at every decision, and on_step / on_end at the same moments;
- every status is reached through its own end node;
- the budget: a failed attempt costs a step, and the budget always ends the run
  before LangGraph's recursion_limit does.
"""

import copy
import re
import uuid

import pytest

import config
from agents.agent_graph import (AFTER_DECIDE, AFTER_EXECUTE, DEADLINE_RESULT, END_NODES,
                                recursion_limit, start_state)
from agents.base_agent import BaseAgent
from agents.developer import Developer
from agents.pen_tester import PenTester
from agents.tester import Tester
from deadline import Deadline
from lesson4_loop.base_agent_loop import BaseAgent as Lesson4Agent
from models.base import DecisionModel
from models.llm_adapter import LLMError
from models.scripted import ScriptedDeveloperModel, ScriptedPenTesterModel, ScriptedTesterModel
from orchestrator import Orchestrator
from tools import registry, workspace
from tools.errors import ToolError

ROOT = config.PROJECT_ROOT
FIVE_FILES = ["samples/login.py", "samples/injection.py", "samples/context_far.py",
              "samples/clean.py", "samples/bandit_cases.py"]


def analyze(file_path="samples/login.py"):
    return {"kind": "tool", "name": "analyze_code", "args": {"file_path": file_path}}


class PlanModel(DecisionModel):
    """Plays a fixed list of actions; an exception in the list is raised instead."""

    def __init__(self, *actions):
        self.actions = list(actions)

    def decide(self, state):
        action = self.actions.pop(0)
        if isinstance(action, Exception):
            raise action
        return action


class Recorder:
    """Records, in order, every model decision (the dict the model got), every on_step and every on_end."""

    def __init__(self):
        self.events = []

    def watch(self, agent):
        recorder, inner = self, agent.model.decide

        def decide(state):
            recorder.events.append(("decide", agent.name, list(state), copy.deepcopy(state)))
            return inner(state)

        agent.model.decide = decide
        agent.on_step = lambda name, finding_id, entry: self.events.append(("step", name, finding_id, copy.deepcopy(entry)))
        agent.on_end = lambda name, finding_id, status: self.events.append(("end", name, finding_id, status))
        return agent


def without_timing(value):
    """The same data without timing, the only thing that changes from run to run: the
    latency_ms fields, and pytest's "5 passed in 0.04s" in the behavior tests' output."""
    if isinstance(value, dict):
        return {key: without_timing(item) for key, item in value.items() if key != "latency_ms"}
    if isinstance(value, (list, tuple)):
        return type(value)(without_timing(item) for item in value)
    if isinstance(value, str):
        return re.sub(r" in \d+\.\d+s\b", " in <time>s", value)
    return value


def use_lesson4_loop(patch):
    """Until the patch is undone, every agent runs the old while loop instead of the subgraph."""
    patch.setattr(BaseAgent, "run", Lesson4Agent.run)
    patch.setattr(BaseAgent, "_loop", Lesson4Agent._loop, raising=False)
    patch.setattr(BaseAgent, "_end", Lesson4Agent._end, raising=False)


def record_run(make_agent, state):
    recorder = Recorder()
    run = recorder.watch(make_agent()).run(copy.deepcopy(state))
    return without_timing(run), without_timing(recorder.events)


def both_loops(make_agent, state):
    """Run a fresh agent with the subgraph, then a fresh one with the old loop.
    Checks the runs and the recorded events are the same, and returns the subgraph's run."""
    new_run, new_events = record_run(make_agent, state)
    with pytest.MonkeyPatch.context() as patch:  # its own patch: the tests' other patches stay
        use_lesson4_loop(patch)
        old_run, old_events = record_run(make_agent, state)
    assert new_run == old_run
    assert new_events == old_events
    return new_run


def nodes_of(agent, state):
    """The names of the subgraph nodes that ran, in order (LangGraph's stream, mode "updates")."""
    graph = agent.graph.graph
    config_ = {"recursion_limit": recursion_limit(agent.max_steps)}
    return [name for chunk in graph.stream(start_state(state, agent.max_steps), config_, stream_mode="updates")
            for name in chunk]


# ---------- equivalence with the lesson 4 loop ----------

class CountingUuid:
    """Stands in for the uuid module of tools/workspace.py: copy ids 00000001, 00000002 ...
    instead of random ones, so two runs can be compared."""

    def __init__(self):
        self.count = 0

    def uuid4(self):
        self.count += 1
        return uuid.UUID(int=self.count << 96)  # the first 8 hex digits are the count


def team_events(sample, monkeypatch):
    """One scripted team run on a sample: every agent's decisions, steps and ends, in order."""
    monkeypatch.setattr(workspace, "uuid", CountingUuid())
    recorder = Recorder()
    team = [recorder.watch(PenTester(ScriptedPenTesterModel())),
            recorder.watch(Developer(ScriptedDeveloperModel())),
            recorder.watch(Tester(ScriptedTesterModel()))]
    final = Orchestrator(*team, Deadline(600)).review(sample, run_id="e0e0e0e0")
    return without_timing({"events": recorder.events, "runs": final["runs"], "cards": final["cards"],
                           "not_done": final["not_done"], "stop_reason": final["stop_reason"]})


@pytest.mark.parametrize("sample", ["samples/login.py", "samples/injection.py", "samples/context_far.py"])
def test_the_subgraph_gives_the_same_team_run_as_the_lesson4_loop(monkeypatch, sample):
    new = team_events(sample, monkeypatch)
    use_lesson4_loop(monkeypatch)
    old = team_events(sample, monkeypatch)

    assert any(event[0] == "decide" for event in new["events"])  # the models really ran
    # The same dicts for the models (keys in the same order), the same trace entries, statuses
    # and results, and on_step / on_end at the same moments: all in one ordered list.
    for number, (new_event, old_event) in enumerate(zip(new["events"], old["events"])):
        assert new_event == old_event, f"event {number} differs"
    assert len(new["events"]) == len(old["events"])
    assert new == old


def test_an_agent_run_inside_the_team_graph_leaves_no_checkpoint_in_it():
    team = (PenTester(ScriptedPenTesterModel()), Developer(ScriptedDeveloperModel()), Tester(ScriptedTesterModel()))
    orchestrator = Orchestrator(*team, Deadline(600))
    orchestrator.review("samples/login.py", run_id="abcdef01")

    checkpoints = list(orchestrator.graph.checkpointer.list(None))
    assert checkpoints  # the team graph saved its own steps
    # A subgraph's checkpoints would have a namespace; the agents' subgraphs have no checkpointer.
    assert all(c.config["configurable"].get("checkpoint_ns", "") == "" for c in checkpoints)


def test_the_model_gets_the_input_keys_in_their_order_with_the_lists_so_far(monkeypatch):
    seen = []

    class Watching(DecisionModel):
        def decide(self, state):
            seen.append((list(state), copy.deepcopy(state)))
            return analyze() if not state["observations"] else {"kind": "final", "text": "done"}

    state = {"file_path": "samples/login.py", "actions": [], "observations": [], "finding": {"id": "F1"}}
    both_loops(lambda: BaseAgent("pen_tester", Watching()), state)

    keys, first = seen[0]
    assert keys == ["file_path", "actions", "observations", "finding"]
    assert first == state
    assert seen[1][1]["actions"] == [analyze()] and seen[1][1]["observations"][0]["ok"]


def test_a_run_does_not_change_the_callers_dict():
    state = {"file_path": "samples/login.py", "actions": [], "observations": []}
    PenTester(ScriptedPenTesterModel()).run(state)
    assert state == {"file_path": "samples/login.py", "actions": [], "observations": []}


# ---------- every status through its own end node ----------

def test_final_goes_through_finish(monkeypatch):
    state = {"file_path": "samples/login.py", "actions": [], "observations": []}
    run = both_loops(lambda: PenTester(ScriptedPenTesterModel()), state)

    assert run["status"] == "final"
    assert nodes_of(PenTester(ScriptedPenTesterModel()), state) == [
        "decide", "execute", "decide", "execute", "decide", "finish"]


def test_clarify_goes_through_ask_human(monkeypatch):
    run = both_loops(lambda: PenTester(ScriptedPenTesterModel()), {"observations": []})

    assert run["status"] == "clarify"
    assert run["result"] == "Which Python file should I check?"
    assert nodes_of(PenTester(ScriptedPenTesterModel()), {"observations": []}) == ["decide", "ask_human"]


@pytest.mark.parametrize("action, reason", [
    ({"kind": "dance"}, "unknown action kind: 'dance'"),
    ("not a dict", "unknown action kind: None"),
])
def test_an_unknown_action_goes_through_invalid(monkeypatch, action, reason):
    run = both_loops(lambda: BaseAgent("pen_tester", PlanModel(action)), {})

    assert (run["status"], run["result"]) == ("invalid_action", reason)
    assert nodes_of(BaseAgent("pen_tester", PlanModel(action)), {}) == ["decide", "invalid"]


def test_a_final_that_breaks_a_rule_goes_through_invalid(monkeypatch):
    state = {"file_path": "samples/login.py", "observations": []}
    # After both tools, so the final is not refused as too early: it breaks another rule.
    actions = (analyze(), bandit("samples/login.py"), {"kind": "final", "report": {"findings": []}})
    run = both_loops(lambda: PenTester(PlanModel(*actions)), state)

    assert run["status"] == "invalid_action"
    assert run["result"].startswith("final drops findings")
    assert nodes_of(PenTester(PlanModel(*actions)), state) == ["decide", "execute", "decide", "execute", "decide", "invalid"]


def test_the_same_successful_call_goes_through_stop_loop(monkeypatch):
    run = both_loops(lambda: BaseAgent("pen_tester", PlanModel(analyze(), analyze())), {})

    assert (run["status"], run["result"]) == ("loop_detected", "the same call again: analyze_code")
    assert run["trace"][-1]["decision"] == "rejected: loop_detected"
    assert nodes_of(BaseAgent("pen_tester", PlanModel(analyze(), analyze())), {}) == [
        "decide", "execute", "decide", "execute", "stop_loop"]


def test_no_steps_left_goes_through_stop_budget(monkeypatch):
    make = lambda: BaseAgent("pen_tester", PlanModel(analyze()), max_steps=1)  # noqa: E731
    run = both_loops(make, {})

    assert (run["status"], run["result"]) == ("budget_exhausted", None)
    assert nodes_of(make(), {}) == ["decide", "execute", "decide", "stop_budget"]


def test_a_model_error_goes_through_finish_with_the_error(monkeypatch):
    make = lambda: BaseAgent("pen_tester", PlanModel(LLMError("timeout")))  # noqa: E731
    run = both_loops(make, {})

    assert (run["status"], run["result"]) == ("final", "timeout")
    assert run["trace"] == [{"step": 1, "action": None, "error": "timeout"}]
    assert nodes_of(make(), {}) == ["decide", "finish"]


def test_a_tool_that_fails_every_attempt_goes_through_finish(monkeypatch):
    monkeypatch.setitem(registry.FUNCTIONS, "analyze_code", lambda **args: (_ for _ in ()).throw(ToolError("timeout")))
    make = lambda: BaseAgent("pen_tester", PlanModel(analyze()), max_steps=4)  # noqa: E731
    run = both_loops(make, {})

    assert (run["status"], run["result"]) == ("final", "analyze_code: timeout after 3 attempts")
    monkeypatch.setitem(registry.FUNCTIONS, "analyze_code", lambda **args: (_ for _ in ()).throw(ToolError("timeout")))
    assert nodes_of(make(), {}) == ["decide", "execute", "finish"]


class PassedDeadline:
    """A Deadline whose passed() answers come from a list (no real clock)."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.hit = False

    def passed(self):
        return self.answers.pop(0)


def with_deadline(agent, *answers):
    agent.deadline = PassedDeadline(*answers)
    return agent


def test_a_passed_deadline_goes_through_stop_budget(monkeypatch):
    make = lambda: with_deadline(BaseAgent("pen_tester", PlanModel(analyze())), True)  # noqa: E731
    run = both_loops(make, {})

    assert (run["status"], run["result"]) == ("budget_exhausted", DEADLINE_RESULT)
    assert run["trace"] == [{"step": 1, "action": None, "error": "run_deadline"}]
    assert nodes_of(make(), {}) == ["decide", "stop_budget"]


def test_a_model_error_after_the_deadline_goes_through_stop_budget(monkeypatch):
    # The deadline has not passed before the model call, and has passed when the call fails.
    make = lambda: with_deadline(BaseAgent("pen_tester", PlanModel(LLMError("run_deadline"))), False, True)  # noqa: E731
    run = both_loops(make, {})

    assert (run["status"], run["result"]) == ("budget_exhausted", DEADLINE_RESULT)
    assert run["trace"] == [{"step": 1, "action": None, "error": "run_deadline"}]
    agent = make()
    assert nodes_of(agent, {}) == ["decide", "stop_budget"]
    assert agent.deadline.hit


def test_the_route_maps_lead_to_every_end_node_and_the_drawing_shows_the_labels():
    targets = set(AFTER_DECIDE.values()) | set(AFTER_EXECUTE.values())
    assert set(END_NODES) <= targets

    mermaid = BaseAgent("pen_tester", ScriptedPenTesterModel()).graph.graph.get_graph().draw_mermaid()
    for label in list(AFTER_DECIDE) + list(AFTER_EXECUTE):
        assert label in mermaid


def test_the_docs_have_the_mermaid_of_the_subgraph():
    mermaid = BaseAgent("pen_tester", ScriptedPenTesterModel()).graph.graph.get_graph().draw_mermaid()
    docs = (ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert mermaid.strip() in docs


# ---------- a question the application does not pass on (step 32) ----------

CLEAN = "samples/clean.py"
CLEAN_FINAL = {"kind": "final", "text": "done", "report": {"findings": []}}  # the tools find nothing in it


def question(text="Please provide the Bandit scan results.", **more):
    return {"kind": "clarify", "text": text, **more}


def bandit(file_path=CLEAN):
    return {"kind": "tool", "name": "run_bandit", "args": {"file_path": file_path}}


def scan(*actions, file_path=CLEAN):
    return PenTester(PlanModel(*actions)).review(file_path)


@pytest.mark.parametrize("actions, missing, call, nodes", [
    ((question(), analyze(CLEAN), bandit(), CLEAN_FINAL), "analyze_code and run_bandit", "analyze_code",
     ["decide", "decide", "execute", "decide", "execute", "decide", "finish"]),
    ((analyze(CLEAN), question(), bandit(), CLEAN_FINAL), "run_bandit", "run_bandit",
     ["decide", "execute", "decide", "decide", "execute", "decide", "finish"]),
], ids=["before any tool", "after one tool"])
def test_a_question_asked_while_a_tool_is_missing_is_refused_and_the_run_goes_on(actions, missing, call, nodes):
    run = scan(*actions)

    assert (run["status"], run["result"]["status"]) == ("final", "no_findings")
    # The refused question costs its step: with both tools and the final it is the whole budget.
    assert [entry["step"] for entry in run["trace"]] == [1, 2, 3, 4] and config.MAX_STEPS == 4
    [refused] = [entry for entry in run["trace"] if entry["action"]["kind"] == "clarify"]
    assert refused["decision"] == "rejected: question_refused"
    assert refused["observation"] == {"ok": False, "error": "question_refused", "message": (
        f"This question was not sent to the human. {missing} did not run on {CLEAN} yet, "
        f"and only the application can run a tool. Call {call} on {CLEAN} now.")}
    state = {"file_path": CLEAN, "actions": [], "observations": []}
    assert nodes_of(PenTester(PlanModel(*actions)), state) == nodes


def test_the_model_sees_the_refusal_and_on_step_reports_it_once():
    recorder = Recorder()
    recorder.watch(PenTester(PlanModel(question(), analyze(CLEAN), bandit(), CLEAN_FINAL))).review(CLEAN)

    second_view = [event for event in recorder.events if event[0] == "decide"][1][3]
    assert second_view["actions"] == [question()]
    assert second_view["observations"][0]["error"] == "question_refused"
    steps = [event[3] for event in recorder.events if event[0] == "step"]
    assert [entry["step"] for entry in steps] == [1, 2, 3, 4]


def test_a_second_question_ends_the_run_as_clarify():
    run = scan(question("first"), question("second"))

    assert (run["status"], run["result"]) == ("clarify", "second")
    assert [entry.get("decision") for entry in run["trace"]] == ["rejected: question_refused", None]


def test_a_question_after_both_tools_goes_to_the_human():
    run = scan(analyze(CLEAN), bandit(), question("Is this file used?"))

    assert (run["status"], run["result"]) == ("clarify", "Is this file used?")
    assert "decision" not in run["trace"][-1]


def test_a_tool_that_ran_on_another_file_is_still_missing():
    run = scan(analyze(CLEAN), bandit("samples/login.py"), question(), bandit())

    assert run["trace"][2]["decision"] == "rejected: question_refused"
    assert "run_bandit did not run on samples/clean.py yet" in run["trace"][2]["observation"]["message"]


def test_a_question_that_carries_a_tool_call_does_not_count_as_a_tool_that_ran():
    # Without the check of the kind, this refusal would look like the result of run_bandit.
    hidden_call = question(name="run_bandit", args={"file_path": CLEAN})

    run = scan(analyze(CLEAN), hidden_call, CLEAN_FINAL)
    assert run["status"] == "invalid_action"
    assert run["result"] == "final before running both tools on the file (missing: run_bandit)"

    run = scan(analyze(CLEAN), hidden_call, bandit(), CLEAN_FINAL)  # the real call still runs
    assert (run["status"], run["result"]["status"]) == ("final", "no_findings")
    assert run["trace"][2]["decision"] == "executed"


def test_a_refused_question_and_a_retry_together_use_up_the_budget(monkeypatch):
    calls = []
    real = registry.FUNCTIONS["analyze_code"]

    def flaky(**args):
        calls.append(1)
        if len(calls) == 1:
            raise ToolError("timeout")
        return real(**args)

    monkeypatch.setitem(registry.FUNCTIONS, "analyze_code", flaky)
    run = scan(question(), analyze(CLEAN), bandit(), CLEAN_FINAL)

    assert run["status"] == "budget_exhausted"  # a known limit: no step is left for the final


@pytest.mark.parametrize("agent", [BaseAgent("pen_tester", PlanModel(question())), Developer(PlanModel(question())),
                                   Tester(PlanModel(question()))], ids=["base", "developer", "tester"])
def test_the_other_agents_questions_still_end_the_run(agent):
    run = agent.run({"file_path": CLEAN, "finding": {"id": "F1"}, "actions": [], "observations": []})

    assert run["status"] == "clarify"


def test_a_team_review_is_not_stopped_by_one_refused_question():
    pen_tester = PenTester(PlanModel(question(), analyze(CLEAN), bandit(), CLEAN_FINAL))
    team = (pen_tester, Developer(ScriptedDeveloperModel()), Tester(ScriptedTesterModel()))
    report = Orchestrator(*team, Deadline(600)).review(CLEAN)["final_report"]

    assert (report["status"], report["stop_reason"]) == ("no_findings", None)


# ---------- the budget ----------

@pytest.mark.parametrize("max_steps", [1, 5])
def test_the_longest_run_ends_with_the_budget_not_the_recursion_limit(monkeypatch, max_steps):
    # Every step is a new successful call, so the run takes the most node runs possible.
    actions = [analyze(path) for path in FIVE_FILES[:max_steps]]
    make = lambda: BaseAgent("pen_tester", PlanModel(*actions), max_steps=max_steps)  # noqa: E731
    run = both_loops(make, {})

    assert run["status"] == "budget_exhausted"
    assert [entry["step"] for entry in run["trace"]] == list(range(1, max_steps + 1))
    nodes = nodes_of(make(), {})
    assert len(nodes) == 2 * max_steps + 2 < recursion_limit(max_steps)
    assert nodes[-2:] == ["decide", "stop_budget"]


@pytest.mark.parametrize("max_steps, attempts, status", [
    (1, 1, "budget_exhausted"),  # allowed = min(3, 1 - 1 + 1) = 1
    (2, 2, "budget_exhausted"),  # allowed = min(3, 2 - 1 + 1) = 2
    (3, 3, "final"),             # allowed = 3: every attempt failed, the run stops with the error
])
def test_a_failed_attempt_costs_a_step(monkeypatch, max_steps, attempts, status):
    monkeypatch.setitem(registry.FUNCTIONS, "analyze_code", lambda **args: (_ for _ in ()).throw(ToolError("timeout")))
    make = lambda: BaseAgent("pen_tester", PlanModel(analyze()), max_steps=max_steps)  # noqa: E731
    run = both_loops(make, {})

    assert run["status"] == status
    assert len(run["trace"]) == 1
    assert len(run["trace"][0]["attempts"]) == attempts == min(config.MAX_ATTEMPTS, max_steps)


def test_a_retry_that_succeeds_uses_the_steps_of_its_attempts(monkeypatch):
    calls = []
    real = registry.FUNCTIONS["analyze_code"]

    def flaky(**args):
        calls.append(1)
        if len(calls) == 1:
            raise ToolError("timeout")
        return real(**args)

    monkeypatch.setitem(registry.FUNCTIONS, "analyze_code", flaky)
    agent = BaseAgent("pen_tester", PlanModel(analyze(), analyze("samples/clean.py")), max_steps=3)
    run = agent.run({})

    # Step 1 took two attempts (steps 1 and 2), so step 3 is the only one left.
    assert [entry["step"] for entry in run["trace"]] == [1, 3]
    assert run["status"] == "budget_exhausted"


@pytest.mark.parametrize("max_steps", [0, -1, 1.5, True])
def test_a_bad_max_steps_is_refused(max_steps):
    with pytest.raises(ValueError):
        BaseAgent("pen_tester", PlanModel(), max_steps=max_steps).run({})
