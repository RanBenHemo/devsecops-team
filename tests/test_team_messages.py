"""The messages each team model sends must not change when its code is reorganized.

tests/team_messages.json was written from the code BEFORE step 23 moved the task
building of the three team models into functions (so the single agent can reuse
them). Each case is a fixed state; the messages built for it must be the same,
character for character.
"""

import json
from pathlib import Path

import pytest

from models.llm_developer import LLMDeveloperModel
from models.llm_pen_tester import LLMPenTesterModel
from models.llm_tester import LLMTesterModel

EXPECTED = Path(__file__).with_name("team_messages.json")

LOGIN = "samples/login.py"
FINDING = {"id": "F2", "cwe": "CWE-89", "rule": "sql_concat", "line": 10,
           "evidence": "return conn.execute(query).fetchone()", "verdict": "real", "reason": "joined into SQL"}
SCAN_RESULT = {"ok": True, "findings": [{"rule": "sql_concat", "cwe": "CWE-89", "line": 10,
                                         "evidence": "return conn.execute(query).fetchone()",
                                         "context": "9: query = ...\n10: return ..."}]}
ANALYZE = {"kind": "tool", "name": "analyze_code", "args": {"file_path": LOGIN}}
BANDIT = {"kind": "tool", "name": "run_bandit", "args": {"file_path": LOGIN}}
READ = {"kind": "tool", "name": "read_snippet", "args": {"file_path": LOGIN, "start_line": 1, "end_line": 18}}
RESCAN = {"kind": "tool", "name": "rescan", "args": {"copy_id": "run-abc123"}}

CASES = {
    "pen_tester_full_first_step": (lambda c: LLMPenTesterModel(c, "full"), {"file_path": LOGIN}),
    "pen_tester_full_after_one_tool": (lambda c: LLMPenTesterModel(c, "full"),
                                       {"file_path": LOGIN, "actions": [ANALYZE], "observations": [SCAN_RESULT]}),
    "pen_tester_reduced_after_two_tools": (lambda c: LLMPenTesterModel(c, "reduced"),
                                           {"file_path": LOGIN, "actions": [ANALYZE, BANDIT],
                                            "observations": [SCAN_RESULT, {"ok": True, "findings": []}]}),
    "developer_first_step": (LLMDeveloperModel, {"file_path": LOGIN, "finding": FINDING}),
    "developer_with_attempts_and_feedback": (LLMDeveloperModel, {
        "file_path": LOGIN, "finding": FINDING,
        "previous_proposals": [{"start_line": 10, "end_line": 10, "replacement": "    pass", "diff": "x"}],
        "feedback": {"verdict": "retry", "feedback": "the attack test still passes"},
        "actions": [READ], "observations": [{"ok": True, "text": "10: return conn.execute(query).fetchone()"}]}),
    "tester_first_step": (LLMTesterModel, {
        "file_path": LOGIN, "finding": FINDING, "copy_id": "run-abc123",
        "proposal": {"finding_id": "F2", "diff": "--- a\n+++ b\n", "explanation": "Use a ? parameter.",
                     "start_line": 10}}),
    "tester_after_rescan": (LLMTesterModel, {
        "file_path": LOGIN, "finding": FINDING, "copy_id": "run-abc123",
        "proposal": {"finding_id": "F2", "diff": "--- a\n+++ b\n", "explanation": "Use a ? parameter."},
        "actions": [RESCAN], "observations": [{"ok": True, "closed": True, "new_findings": []}]}),
}


class RecordingClient:
    def __init__(self):
        self.messages = None

    def chat(self, messages):
        self.messages = messages
        return json.dumps({"kind": "clarify", "text": "x"})


def built_messages(name):
    make_model, state = CASES[name]
    client = RecordingClient()
    make_model(client).decide(state)
    return client.messages


@pytest.mark.parametrize("name", sorted(CASES))
def test_team_messages_are_unchanged(name):
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))

    assert built_messages(name) == expected[name]
