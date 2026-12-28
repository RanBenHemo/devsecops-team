"""The agent loop as a LangGraph subgraph: the model chooses, the application enforces.

This is the lesson 4 loop of BaseAgent (kept, as a comparison, in
lesson4_loop/base_agent_loop.py) converted to a graph, as lesson 5 does:

  decide  -> the budget and deadline checks, then the model chooses one action
  execute -> the repeat check, then the registry runs the tool, with its retries
  decide -> execute -> decide ...   the model-tools loop, until an end node
  decide -> decide   a question or an answer the application refused, once per run: the model decides again

Every run ends in one end node, and each end node gives one status:
  finish       final             (also when the model or a tool failed: the agent's error result)
  ask_human    clarify
  invalid      invalid_action
  stop_loop    loop_detected
  stop_budget  budget_exhausted  (no steps left, or the run deadline passed)

A node only sets `outcome`, a short label. The route maps (AFTER_DECIDE, AFTER_EXECUTE)
turn the label into the next node, and the labels are drawn on the arrows of the graph.

Step numbers and the budget are exactly as in the old loop: one step per decision, and
every extra tool attempt costs one more step.
"""

import json
import operator
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

import config
from models.llm_adapter import LLMError

DEADLINE_RESULT = "run deadline passed"

# The labels a node sets in `outcome`. The route maps below turn each one into the next node.
TOOL_CALL = "tool call"
FINAL = "final, or the model failed"
CLARIFY = "clarify"
REFUSED = "question or answer refused"
NOT_VALID = "not a valid action"
NO_STEPS = "no steps left, or deadline"
NEXT_STEP = "next step"
SAME_CALL = "the same call again"
TOOL_FAILED = "the tool failed every attempt"
NO_STEPS_IN_RETRIES = "no steps left in the retries"

# The error codes of the observation the model gets when its question or its answer was refused.
REFUSED_CODES = {"clarify": "question_refused", "final": "answer_refused"}

AFTER_DECIDE = {
    TOOL_CALL: "execute",
    FINAL: "finish",
    CLARIFY: "ask_human",
    REFUSED: "decide",
    NOT_VALID: "invalid",
    NO_STEPS: "stop_budget",
}
AFTER_EXECUTE = {
    NEXT_STEP: "decide",
    SAME_CALL: "stop_loop",
    TOOL_FAILED: "finish",
    NO_STEPS_IN_RETRIES: "stop_budget",
}
END_NODES = ("finish", "ask_human", "invalid", "stop_loop", "stop_budget")


class AgentState(TypedDict):
    # The lists that grow: a node returns only its new items, and the reducer
    # (operator.add) adds them to the end of the list.
    trace: Annotated[list, operator.add]          # one entry per step
    actions: Annotated[list, operator.add]        # the tool actions that ran, and a refused question or answer
    observations: Annotated[list, operator.add]   # their results, in the same order
    done_calls: Annotated[list, operator.add]     # signatures of the calls that succeeded
    # Plain fields: a new value replaces the old one.
    task: dict              # the agent's input dict (file_path, finding, proposal ...); never changes
    max_steps: int
    steps_used: int         # one per decision, plus one per extra tool attempt
    action: Any             # the action the model chose in this step
    entry: Any              # this step's trace entry, until a node adds it to trace
    outcome: str            # the label of the next arrow (see the route maps)
    reason: Any             # the error or the broken rule that ends the run, else None
    status: Any             # set only by an end node
    result: Any             # set only by an end node


def recursion_limit(max_steps):
    """LangGraph stops a graph after this many node runs. A run needs at most two per step
    (decide, execute), then the last decide and the end node: 2 * max_steps + 2. The rest is
    a safety margin, so the agent's own budget always ends the run first."""
    return 2 * max_steps + 6


def start_state(state, max_steps):
    """The first AgentState of a run, from the agent's input dict. task keeps the input as it
    is, in its key order; model_view() puts the current actions and observations into it."""
    return {
        "task": dict(state),
        "actions": list(state.get("actions", [])),
        "observations": list(state.get("observations", [])),
        "trace": [],
        "done_calls": [],
        "max_steps": max_steps,
        "steps_used": 0,
        "action": None,
        "entry": None,
        "outcome": "",
        "reason": None,
        "status": None,
        "result": None,
    }


def call_signature(action):
    """The tool name and arguments as one string; the same call always gives the same string."""
    return json.dumps([action.get("name"), action.get("args")], sort_keys=True, default=str)


class AgentGraph:
    """The nodes of one agent's subgraph. Each node uses the agent's model, rules and callbacks."""

    def __init__(self, agent):
        self.agent = agent
        self.graph = self.build()

    def build(self):
        graph = StateGraph(AgentState)
        graph.add_node("decide", self.decide)
        graph.add_node("execute", self.execute)
        graph.add_node("finish", self.finish)
        graph.add_node("ask_human", self.ask_human)
        graph.add_node("invalid", self.invalid)
        graph.add_node("stop_loop", self.stop_loop)
        graph.add_node("stop_budget", self.stop_budget)

        graph.add_edge(START, "decide")
        graph.add_conditional_edges("decide", route, AFTER_DECIDE)
        graph.add_conditional_edges("execute", route, AFTER_EXECUTE)
        for name in END_NODES:
            graph.add_edge(name, END)
        # No checkpointer: an agent run is short and never pauses. Even inside a node of the
        # team graph it does not take the team's checkpointer (False means "never").
        return graph.compile(checkpointer=False)

    def run(self, state, max_steps):
        """Run the subgraph on the agent's input. Returns the last AgentState."""
        return self.graph.invoke(start_state(state, max_steps), {"recursion_limit": recursion_limit(max_steps)})

    # ---------- the model-tools loop ----------

    def decide(self, s):
        """Budget, then deadline, then the model chooses one action."""
        agent = self.agent
        if s["steps_used"] >= s["max_steps"]:
            return {"outcome": NO_STEPS}
        step = s["steps_used"] + 1
        if agent.out_of_time():
            entry = {"step": step, "action": None, "error": "run_deadline"}
            return {"steps_used": step, "entry": entry, "outcome": NO_STEPS, "reason": DEADLINE_RESULT}

        view = model_view(s)
        try:
            action = agent.model.decide(view)
        except LLMError as e:
            # The model could not be reached. Only the error code (and HTTP status) is kept.
            entry = {"step": step, "action": None, "error": str(e)}
            agent.add_retries(entry)
            if agent.out_of_time():
                return {"steps_used": step, "entry": entry, "outcome": NO_STEPS, "reason": DEADLINE_RESULT}
            return {"steps_used": step, "entry": entry, "outcome": FINAL, "reason": str(e)}

        entry = {"step": step, "action": action}
        agent.add_retries(entry)
        extra = agent.model.last_extra_objects()
        if extra:  # the reply had more JSON objects after this action; none of them runs
            entry["extra_objects_ignored"] = extra
        update = {"steps_used": step, "action": action, "entry": entry}

        kind = action.get("kind") if isinstance(action, dict) else None
        if kind in ("final", "clarify") and not refused_before(view):  # at most one refusal per run
            check = agent.check_answer if kind == "final" else agent.check_clarify
            refusal = check(action, view)
            if refusal:
                # Like a rejected tool call: the model gets an error as an observation, and the step is used.
                observation = {"ok": False, "error": REFUSED_CODES[kind], "message": refusal}
                entry.update(decision=f"rejected: {REFUSED_CODES[kind]}", observation=observation)
                agent.emit(entry, view)
                return {**update, "entry": None, "trace": [entry], "actions": [action],
                        "observations": [observation], "outcome": REFUSED}
        if kind == "final":
            problem = agent.check_final(action, view)  # the application checks the model's final
            if problem:
                return {**update, "outcome": NOT_VALID, "reason": problem}
            # check_final may write what it checked into the dict (the developer writes
            # checked_diff), and finish reads it, as in the old loop: keep that dict for finish.
            return {**update, "task": view, "outcome": FINAL}
        if kind == "clarify":
            return {**update, "outcome": CLARIFY}
        if kind != "tool":
            return {**update, "outcome": NOT_VALID, "reason": f"unknown action kind: {kind!r}"}
        return {**update, "outcome": TOOL_CALL}

    def execute(self, s):
        """The repeat check, then the registry checks and runs the tool, with retries."""
        agent = self.agent
        action = s["action"]
        entry = dict(s["entry"])

        # Repeat check (lesson 4): the same successful call again would only give the same answer.
        signature = call_signature(action)
        if signature in s["done_calls"]:
            entry["attempts"] = []
            entry["decision"] = "rejected: loop_detected"
            return {"entry": entry, "outcome": SAME_CALL, "reason": f"the same call again: {action.get('name')}"}

        # Tools run only through the registry, which checks the allowlist and the input.
        # As in lesson 4, every failed attempt costs one step, so retries stop when the budget does.
        attempts = []
        allowed = min(config.MAX_ATTEMPTS, s["max_steps"] - s["steps_used"] + 1)
        observation = agent.run_tool(action, allowed, attempts)
        entry["attempts"] = attempts
        entry["decision"] = "executed" if attempts else f"rejected: {observation['error']}"
        entry["observation"] = observation
        agent.emit(entry, model_view(s))
        update = {
            "steps_used": s["steps_used"] + max(len(attempts), 1) - 1,  # each retry costs one more step
            "entry": None,  # this step's entry is complete: it goes into trace now
            "trace": [entry],
            "actions": [action],
            "observations": [observation],
            "done_calls": [signature] if observation.get("ok") else [],  # only a success counts as done
        }

        if not observation["ok"] and observation["retryable"]:
            if len(attempts) < config.MAX_ATTEMPTS:
                return {**update, "outcome": NO_STEPS_IN_RETRIES}
            # Every attempt failed (lesson 4: STEP_FAILED). The run stops with the error.
            error = f"{action['name']}: {observation['error']} after {len(attempts)} attempts"
            return {**update, "outcome": TOOL_FAILED, "reason": error}
        return {**update, "outcome": NEXT_STEP}

    # ---------- end nodes: each one sets the status and the result ----------

    def finish(self, s):
        view = model_view(s)
        if s["reason"]:  # the model or a tool failed
            result = self.agent.finish_with_error(s["reason"], view)
        else:
            result = self.agent.finish(s["action"], view)
        return self.end(s, "final", result)

    def ask_human(self, s):
        return self.end(s, "clarify", s["action"].get("text"))

    def invalid(self, s):
        return self.end(s, "invalid_action", s["reason"])

    def stop_loop(self, s):
        return self.end(s, "loop_detected", s["reason"])

    def stop_budget(self, s):
        return self.end(s, "budget_exhausted", s["reason"])  # None, or the deadline text

    def end(self, s, status, result):
        """Add the last step's entry to the trace (if it is not there yet) and report it."""
        update = {"status": status, "result": result}
        if s["entry"] is not None:
            self.agent.emit(s["entry"], model_view(s))
            update.update({"trace": [s["entry"]], "entry": None})
        return update


def refused_before(view):
    """True if the application already refused a question or an answer in this run."""
    return any(o.get("error") in REFUSED_CODES.values() for o in view["observations"])


def route(s):
    """Every conditional edge reads the label the node set; the route map gives the next node."""
    return s["outcome"]


def model_view(s):
    """The dict the model sees: the agent's input, with the actions and observations so far.
    It is the same dict the old loop gave the model (the same keys, in the same order),
    and has nothing about the graph."""
    return {**s["task"], "actions": list(s["actions"]), "observations": list(s["observations"])}
