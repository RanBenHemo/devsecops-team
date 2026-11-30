"""The rules for tools/mocks.py: every name says MOCK, the file says what it is for, no agent can reach it."""

from pathlib import Path

import config
from tools import mocks
from tools.contracts import CONTRACTS
from tools.registry import ALLOWLIST, FUNCTIONS

MOCK_COMMENT = "# MOCK: simulated failure, used only in tests and in the --simulate-transient demo"


def test_the_file_starts_with_the_mock_comment():
    first_line = Path(mocks.__file__).read_text(encoding="utf-8").splitlines()[0]
    assert first_line == MOCK_COMMENT


def test_every_public_name_has_mock_in_it():
    public = [name for name in vars(mocks) if not name.startswith("_") and name not in ("ToolError",)]
    assert public and all("MOCK" in name for name in public)


def test_no_mock_is_in_an_allowlist_or_a_contract():
    allowed = set().union(*ALLOWLIST.values())
    assert allowed <= set(CONTRACTS) and not any("MOCK" in name for name in allowed)
    assert all(not isinstance(tool, mocks.MOCK_Tool) for tool in FUNCTIONS.values())


def test_no_agent_or_model_imports_the_mocks():
    for folder in ("agents", "models"):
        for path in (config.PROJECT_ROOT / folder).glob("*.py"):
            assert "mocks" not in path.read_text(encoding="utf-8"), path.name
