"""Fixtures for the per-tool tests in tests/tools/ (M3).

Every tool is called the way an agent calls it: through registry.execute, with
the contract checks first and the retries after. The fake tools come from
tools/mocks.py and are put in registry.FUNCTIONS only for one test.
"""

import pytest

import config
from tools import registry
from tools.contracts import CONTRACTS
from tools.registry import execute


@pytest.fixture
def waits(monkeypatch):
    """The waits between attempts, recorded instead of slept."""
    recorded = []
    monkeypatch.setattr(registry, "sleep", recorded.append)
    return recorded


@pytest.fixture
def run_tool(monkeypatch):
    """run_tool(name, args, mock=None, agent=None) -> (result, attempts).

    mock replaces the tool function for this test. agent defaults to the agent the
    contract allows.
    """
    def run(name, args, mock=None, agent=None):
        if mock is not None:
            monkeypatch.setitem(registry.FUNCTIONS, name, mock)
        agent = agent or CONTRACTS[name].allowed_agents[0]
        attempts = []
        result = execute(agent, {"kind": "tool", "name": name, "args": args}, config.PROJECT_ROOT, None, attempts)
        return result, attempts
    return run
