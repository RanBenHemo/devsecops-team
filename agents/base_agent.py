"""The agent: the model chooses, the application enforces.

The loop itself is a LangGraph subgraph (agents/agent_graph.py): decide -> execute ->
decide ... until an end node. The lesson 4 while loop it replaces is kept, unchanged,
in lesson4_loop/base_agent_loop.py, as a comparison.

Every run ends with one status:
  final            the model finished the work
  clarify          the model needs an answer from the human
  invalid_action   the model returned something that is not a valid action
  budget_exhausted the model used all max_steps, or the run deadline passed, without finishing
  loop_detected    the model asked again for a tool call that already succeeded (lesson 4)

A tool that fails with a temporary error on every attempt also ends the run: the
status is final, and the result is the agent's error result (finish_with_error).

Every tool request passes the checks in lesson 4's order: budget (decide), repeat
(execute), permission and input (tools/registry.py), run.
"""

import config
from agents.agent_graph import DEADLINE_RESULT, AgentGraph, call_signature  # noqa: F401 (kept importable here)
from tools.registry import execute


def ended_in(name, run):
    """Short text for a run that did not finish: "<name>: <status>", plus the run's
    result in brackets only when there is one (a budget stop has no result)."""
    if run["result"] is None:
        return f"{name}: {run['status']}"
    return f"{name}: {run['status']} ({run['result']})"


class BaseAgent:
    def __init__(self, name, model, max_steps=config.MAX_STEPS, project_root=config.PROJECT_ROOT):
        self.name = name
        self.model = model
        self.max_steps = max_steps
        self.project_root = project_root
        # The run's Deadline (see deadline.py), set by main.py. None means no time limit.
        self.deadline = None
        # Called with (agent name, finding id, trace entry) as soon as each step is complete.
        # main.py uses it to print the trace live with --trace.
        self.on_step = None
        # Called with (agent name, finding id, status) when a run ends. main.py uses it for --trace-out.
        self.on_end = None
        # The agent's loop as a compiled LangGraph subgraph, built once per agent.
        self.graph = AgentGraph(self)

    def run(self, state):
        """
        Run the agent's subgraph for up to max_steps steps.
        Each step asks the model to decide an action (final, clarify, or tool)
        and executes it. Returns a dict with status, result, and trace.
        """
        if type(self.max_steps) is not int or self.max_steps < 1:
            raise ValueError("max_steps must be a positive int")
        if self.deadline is not None:
            self.model.set_deadline(self.deadline)

        last = self.graph.run(state, self.max_steps)
        outcome = {"status": last["status"], "result": last["result"], "trace": last["trace"]}
        if self.on_end is not None:
            self.on_end(self.name, (state.get("finding") or {}).get("id"), outcome["status"])
        return outcome

    def run_tool(self, action, max_attempts, attempts):
        """Tools run only through the registry, which checks the allowlist and the input."""
        return execute(self.name, action, self.project_root, max_attempts, attempts)

    def emit(self, entry, state):
        if self.on_step is not None:
            self.on_step(self.name, state.get("finding", {}).get("id"), entry)

    def out_of_time(self):
        """True if the run deadline passed. Marks the deadline as hit, so main.py reports it."""
        if self.deadline is None or not self.deadline.passed():
            return False
        self.deadline.hit = True
        return True

    def add_retries(self, entry):
        """Record the model call's retries (attempt and status only), if there were any."""
        retries = self.model.last_retries()
        if retries:
            entry["retries"] = retries

    def check_final(self, action, state):
        """Return a short problem description if the final action breaks a rule, else None.
        Subclasses override this."""
        return None

    def check_answer(self, action, state):
        """Return a message for the model if its final came too early or is about something else, else
        None. The application refuses once per run; after that, check_final decides. Subclasses override this."""
        return None

    def check_clarify(self, action, state):
        """Return a message for the model if the application refuses its question, else None (the
        question goes to the human). Subclasses override this."""
        return None

    def finish(self, action, state):
        """Turn the final action into the agent's result. Subclasses override this."""
        return action.get("text")

    def finish_with_error(self, error, state):
        """The result when the model itself failed. Subclasses override this."""
        return error
