"""The single agent's real model (models/llm_solo.py), with a fake client: no network.

One model and one prompt for every phase. The application picks the phase, and
each phase gets the same task as the team's agent of that phase.
"""

import json

import pytest

from agents.solo import SoloAgent
from main import main
from models.llm_developer import fix_messages
from models.llm_pen_tester import scan_messages
from models.llm_solo import SYSTEM_PROMPT, LLMSoloModel, phase_line, solo_provider
from models.llm_tester import verify_messages
from tests.test_team_messages import CASES

LOGIN = "samples/login.py"
SQL = {"id": "F2", "cwe": "CWE-89", "rule": "sql_concat", "line": 10,
       "evidence": "return conn.execute(query).fetchone()", "verdict": "real", "reason": "joined into SQL"}
SQL_FIX = '    return conn.execute("SELECT * FROM users WHERE name = ?", (username,)).fetchone()'


class FakeClient:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, messages):
        self.calls.append(messages)
        return self.replies.pop(0)


def clarify():
    return json.dumps({"kind": "clarify", "text": "x"})


def tool(name, **args):
    return json.dumps({"kind": "tool", "name": name, "args": {"file_path": LOGIN, **args}})


# One state per phase, from the team-messages test, and the team function that builds its task.
PHASES = [
    ("scan", CASES["pen_tester_full_after_one_tool"][1], lambda state: scan_messages(SYSTEM_PROMPT, state, "full")),
    ("fix", CASES["developer_with_attempts_and_feedback"][1], lambda state: fix_messages(SYSTEM_PROMPT, state)),
    ("verify", CASES["tester_after_rescan"][1], lambda state: verify_messages(SYSTEM_PROMPT, state)),
]


@pytest.mark.parametrize("current, state, team_messages", PHASES, ids=[p[0] for p in PHASES])
def test_each_phase_has_the_one_prompt_and_the_team_task_after_its_phase_line(current, state, team_messages):
    client = FakeClient(clarify())

    LLMSoloModel(client, "full").decide(state)
    [messages] = client.calls

    assert messages[0] == {"role": "system", "content": SYSTEM_PROMPT}
    assert messages[1]["content"].startswith(phase_line(current) + "\n\n")
    expected = team_messages(state)
    expected[1]["content"] = phase_line(current) + "\n\n" + expected[1]["content"]
    assert messages == expected


def test_the_one_prompt_has_a_section_per_phase_and_each_phase_line_names_one():
    for section in ("== SCAN ==", "== FIX ==", "== VERIFY =="):
        assert SYSTEM_PROMPT.count(section) == 1
    assert phase_line("scan") == "Phase: SCAN. Follow only the SCAN section of your instructions."
    assert phase_line("fix").startswith("Phase: FIX.") and phase_line("verify").startswith("Phase: VERIFY.")


def test_the_scan_phase_ends_with_the_team_progress_note():
    client = FakeClient(clarify())

    LLMSoloModel(client).decide({"file_path": LOGIN})

    assert client.calls[0][-1]["content"].startswith("Application note: Tools that already ran: none.")


def test_scan_without_a_file_asks_for_one_and_sends_nothing():
    client = FakeClient()

    action = LLMSoloModel(client).decide({})

    assert action == {"kind": "clarify", "text": "Which Python file should I check?"}
    assert client.calls == []


def test_a_fix_run_parses_each_json_reply_and_the_agent_makes_the_diff():
    proposal = {"finding_id": "F2", "status": "proposed", "start_line": 10, "end_line": 10,
                "replacement": SQL_FIX, "explanation": "Use a ? parameter."}
    client = FakeClient(
        tool("read_snippet", start_line=1, end_line=18),
        "```json\n" + tool("make_diff", start_line=10, end_line=10, replacement=SQL_FIX) + "\n```",
        json.dumps({"kind": "final", "text": "done", "proposal": proposal}),
    )

    run = SoloAgent(LLMSoloModel(client)).fix_one(LOGIN, SQL)

    assert run["status"] == "final"
    assert "+" + SQL_FIX in run["result"]["diff"].splitlines()
    assert all(messages[1]["content"].startswith("Phase: FIX.") for messages in client.calls)


@pytest.mark.parametrize("reply", ["not json at all", '{"kind": "dance"}', "[1, 2]"])
def test_a_bad_reply_ends_in_invalid_action(reply):
    run = SoloAgent(LLMSoloModel(FakeClient(reply))).review(LOGIN)

    assert run["status"] == "invalid_action"
    assert len(run["trace"]) == 1


def test_the_default_is_groq_with_gpt_oss_and_a_team_model_change_does_not_move_it(monkeypatch):
    monkeypatch.delenv("SOLO_PROVIDER", raising=False)
    monkeypatch.delenv("SOLO_MODEL", raising=False)
    monkeypatch.setenv("GROQ_MODEL", "another-model-for-the-pen-tester")

    client = LLMSoloModel().client

    assert (client.provider, client.model) == ("groq", "openai/gpt-oss-120b")


def test_solo_provider_and_solo_model_override_the_default(monkeypatch):
    monkeypatch.setenv("SOLO_PROVIDER", "openrouter")
    monkeypatch.setenv("SOLO_MODEL", "some/model:free")

    client = LLMSoloModel().client

    assert (client.provider, client.model, client.model_env) == ("openrouter", "some/model:free", "SOLO_MODEL")


def test_an_unknown_solo_provider_is_refused_before_any_request(monkeypatch, capsys):
    monkeypatch.setenv("SOLO_PROVIDER", "nope")

    with pytest.raises(ValueError):
        solo_provider()
    assert main(["review", LOGIN, "--team", "single", "--model", "llm"]) == 2
    assert "unknown SOLO_PROVIDER 'nope'" in capsys.readouterr().err
