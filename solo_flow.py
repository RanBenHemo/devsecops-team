"""The single-agent run (main.py review --team single): a plain Python loop, no graph.

The lecturer's baseline: one agent (agents/solo.py) does the scan, every fix and
every check. The loop calls the same steps as the team (the node methods of
orchestrator.py), so both runs keep the same rules, the same attempts limit, the
same cards and the same report, and main.py apply works on either report:

    scan (both scanners)
    for each real finding:
        attack test on an unchanged copy (expected: failed)
        up to MAX_ATTEMPTS times: fix -> check on a patched copy
        a card: ready or needs_you
    report

Only the order of the steps is written here; nothing is copied from the team.

There is no graph and no checkpointer here, so there is no interrupt: with no usable
file the run ends as before (the agent's clarify, and an error report).
"""

from orchestrator import Orchestrator
from state import apply_update


class SoloFlow(Orchestrator):
    def __init__(self, solo, deadline, keep_work=False, on_event=None, rag=False):
        # The same agent fills the three roles of the team.
        super().__init__(solo, solo, solo, deadline, keep_work, on_event, rag)

    def build_graph(self):
        return None  # no graph: run_steps below is the whole order

    def run_steps(self, start, run_id):
        state = changed(start, self.scan(start))
        if not state["stop_reason"] and state["queue"]:
            while True:
                state = changed(state, self.next_finding(state))
                if state["stop_reason"] or state["finding"] is None:
                    break
                outcome = "develop"
                while outcome == "develop":  # one attempt: a fix, then its check if one was proposed
                    state = changed(state, self.develop(state))
                    if state["outcome"] == "verify":
                        state = changed(state, self.verify(state))
                    outcome = state["outcome"]
                if outcome == "stop":
                    break
        return changed(state, self.report(state))


def changed(state, update):
    """Each step returns only the keys it changes, as in the graph. The fields with a reducer
    (cards, not_done, node_log) get the new items added, as LangGraph does (state.apply_update)."""
    return apply_update(state, update)
