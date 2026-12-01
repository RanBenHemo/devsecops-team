# MOCK: simulated failure, used only in tests and in the --simulate-transient demo
"""Mock tools and failure injectors (M3).

A mock stands in for a real tool function in registry.FUNCTIONS, so a test can
decide what the tool does: fail with a temporary error first, fail every time,
or just record that it was called (a spy). Every name here has MOCK in it, and
nothing here is in an agent allowlist: the allowlist comes only from the
contracts in tools/contracts.py, and the agents still call the tool by its real
name, through the same registry checks.
"""

from tools.errors import ToolError

MOCK_REAL = "MOCK_REAL"  # an outcome that means: call the real tool this time


class MOCK_Tool:
    """A fake tool. Each call takes the next outcome in order; the last one repeats.

    An outcome is an exception (raised), a dict (returned as the tool result),
    or MOCK_REAL (the real tool runs with the same arguments).
    `calls` holds the arguments of every call, so a test can check how often it ran.
    """

    def __init__(self, *outcomes, real=None):
        # MOCK: simulated failure, used only in tests and in the --simulate-transient demo
        if MOCK_REAL in outcomes and real is None:
            raise ValueError("MOCK_REAL needs the real tool")
        self.outcomes, self.real, self.calls = list(outcomes), real, []

    def __call__(self, **args):
        outcome = self.outcomes[min(len(self.calls), len(self.outcomes) - 1)]
        self.calls.append(args)
        if isinstance(outcome, Exception):
            raise outcome
        if outcome == MOCK_REAL:
            return self.real(**args)
        return outcome


def MOCK_transient(real, failures=1, code="timeout"):
    """The first `failures` calls raise a temporary ToolError, then the real tool runs."""
    # MOCK: simulated failure, used only in tests and in the --simulate-transient demo
    return MOCK_Tool(*[ToolError(code)] * failures, MOCK_REAL, real=real)


def MOCK_failing(code):
    """Every call fails with the error code; it is temporary or permanent as tools/errors.py says."""
    # MOCK: simulated failure, used only in tests and in the --simulate-transient demo
    return MOCK_Tool(ToolError(code))


def MOCK_spy(real):
    """The real tool, unchanged, but every call is recorded in `calls`."""
    # MOCK: simulated failure, used only in tests and in the --simulate-transient demo
    return MOCK_Tool(MOCK_REAL, real=real)
