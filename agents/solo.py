"""The single agent: ONE agent, with ONE model, does the work of the whole team.

The lecturer's recommendation for the first check: a full pipeline with a single
agent on login.py, as the comparison baseline and as a backup version.

It is the same loop (agents/base_agent.py) and the same rules as the team. The
class takes the check functions of the three agents as they are (it inherits
them), and the phase of each run picks which one checks the model's final and question:
  scan    PenTester rules: both scanners first, no added or dropped findings
  fix     Developer rules: near the finding line, never the same change, the
          application makes the diff with make_diff
  verify  Tester rules: approve only if every check in the tool results passed
Its allowlist (tools/contracts.py) holds the six agent tools, never apply.
"""

import config
from agents.base_agent import BaseAgent
from agents.developer import Developer
from agents.pen_tester import PenTester
from agents.tester import Tester
from state import phase

ROLES = {"scan": PenTester, "fix": Developer, "verify": Tester}


class SoloAgent(PenTester, Developer, Tester):
    __test__ = False  # it inherits from Tester, so tell pytest this is not a test class

    def __init__(self, model, max_steps=config.SOLO_MAX_STEPS, project_root=config.PROJECT_ROOT):
        # One name and one model for every run; the three parents' __init__ would each set another name.
        BaseAgent.__init__(self, "solo", model, max_steps, project_root)

    def check_final(self, action, state):
        return ROLES[phase(state)].check_final(self, action, state)

    def check_answer(self, action, state):
        return ROLES[phase(state)].check_answer(self, action, state)

    def check_clarify(self, action, state):
        return ROLES[phase(state)].check_clarify(self, action, state)

    def finish(self, action, state):
        return ROLES[phase(state)].finish(self, action, state)

    def finish_with_error(self, error, state):
        return ROLES[phase(state)].finish_with_error(self, error, state)
