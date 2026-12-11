"""The agent loop: the model chooses, the application enforces.

THE LESSON 4 VERSION, kept unchanged as a comparison (milestone 2). The application no
longer uses it: agents/base_agent.py now runs the same loop as a LangGraph subgraph
(agents/agent_graph.py). tests/test_agent_graph.py checks that both give the same runs.

Every run ends with one status:
  final            the model finished the work
  clarify          the model needs an answer from the human
  invalid_action   the model returned something that is not a valid action
  budget_exhausted the model used all max_steps, or the run deadline passed, without finishing
  loop_detected    the model asked again for a tool call that already succeeded (lesson 4)

A tool that fails with a temporary error on every attempt also ends the run: the
status is final, and the result is the agent's error result (finish_with_error).

Every tool request passes the checks in lesson 4's order: budget (the while loop),
repeat (done_calls), permission and input (tools/registry.py), run.
"""

import json

import config
from models.llm_adapter import LLMError
from tools.registry import execute

DEADLINE_RESULT = "run deadline passed"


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

    def run(self, state):
        """
        Run the agent loop for up to max_steps iterations.
        Each step asks the model to decide an action (final, clarify, or tool)
        and executes it. Returns a dict with status, result, and trace.
        """
        outcome = self._loop(state)
        if self.on_end is not None:
            self.on_end(self.name, (state.get("finding") or {}).get("id"), outcome["status"])
        return outcome

    def _loop(self, state):
        if type(self.max_steps) is not int or self.max_steps < 1:
            raise ValueError("max_steps must be a positive int")

        state = {
            **state,
            "actions": list(state.get("actions", [])),
            "observations": list(state.get("observations", [])),
        }
        trace = []
        done_calls = set()  # signatures (tool name + arguments) of the calls that succeeded in this run
        if self.deadline is not None:
            self.model.set_deadline(self.deadline)

        used = 0  # steps of the budget used so far: one per decision, plus one per extra tool attempt
        while used < self.max_steps:
            used += 1
            step = used
            if self.out_of_time():
                trace.append({"step": step, "action": None, "error": "run_deadline"})
                return self._end("budget_exhausted", DEADLINE_RESULT, trace, state)
            try:
                action = self.model.decide(state)
            except LLMError as e:
                # The model could not be reached. Only the error code (and HTTP status) is kept.
                entry = {"step": step, "action": None, "error": str(e)}
                self.add_retries(entry)
                trace.append(entry)
                if self.out_of_time():
                    return self._end("budget_exhausted", DEADLINE_RESULT, trace, state)
                return self._end("final", self.finish_with_error(str(e), state), trace, state)

            entry = {"step": step, "action": action}
            self.add_retries(entry)
            extra = self.model.last_extra_objects()
            if extra:  # the reply had more JSON objects after this action; none of them runs
                entry["extra_objects_ignored"] = extra
            trace.append(entry)

            kind = action.get("kind") if isinstance(action, dict) else None
            if kind == "final":
                problem = self.check_final(action, state)
                if problem:
                    return self._end("invalid_action", problem, trace, state)
                return self._end("final", self.finish(action, state), trace, state)
            if kind == "clarify":
                return self._end("clarify", action.get("text"), trace, state)
            if kind != "tool":
                return self._end("invalid_action", f"unknown action kind: {kind!r}", trace, state)

            # Repeat check (lesson 4): the same successful call again would only give the same answer.
            signature = call_signature(action)
            if signature in done_calls:
                entry["attempts"] = []
                entry["decision"] = "rejected: loop_detected"
                return self._end("loop_detected", f"the same call again: {action.get('name')}", trace, state)

            # Tools run only through the registry, which checks the allowlist and the input.
            # As in lesson 4, every failed attempt costs one step, so retries stop when the budget does.
            attempts = []
            allowed = min(config.MAX_ATTEMPTS, self.max_steps - used + 1)
            observation = execute(self.name, action, self.project_root, allowed, attempts)
            entry["attempts"] = attempts
            entry["decision"] = "executed" if attempts else f"rejected: {observation['error']}"
            entry["observation"] = observation
            used += max(len(attempts), 1) - 1  # the first attempt is this step; each retry costs one more
            self.emit(entry, state)
            state["actions"].append(action)
            state["observations"].append(observation)
            if observation.get("ok"):
                done_calls.add(signature)  # only a call that succeeded counts as done

            if not observation["ok"] and observation["retryable"]:
                if len(attempts) < config.MAX_ATTEMPTS:  # the budget ended during the retries
                    return {"status": "budget_exhausted", "result": None, "trace": trace}
                # Every attempt failed (lesson 4: STEP_FAILED). The run stops with the error.
                error = f"{action['name']}: {observation['error']} after {len(attempts)} attempts"
                return {"status": "final", "result": self.finish_with_error(error, state), "trace": trace}

        return {"status": "budget_exhausted", "result": None, "trace": trace}

    def _end(self, status, result, trace, state):
        self.emit(trace[-1], state)
        return {"status": status, "result": result, "trace": trace}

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

    def finish(self, action, state):
        """Turn the final action into the agent's result. Subclasses override this."""
        return action.get("text")

    def finish_with_error(self, error, state):
        """The result when the model itself failed. Subclasses override this."""
        return error


def call_signature(action):
    """The tool name and arguments as one string; the same call always gives the same string."""
    return json.dumps([action.get("name"), action.get("args")], sort_keys=True, default=str)
