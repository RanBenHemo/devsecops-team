"""Step M5: the context mode (full / reduced) and the scripted context comparison.

These tests check sizes and what is in the context. They claim nothing about
correctness: only a real-model run (docs/context_comparison.json) can show that.
"""

import argparse
import json

import pytest

import config
from experiments.context_compare import ScriptedClient, compare, main as compare_main
from main import pen_tester_model
from models.llm_common import build_messages
from models.llm_pen_tester import LLMPenTesterModel
from tools.workspace import read_source
from trace_file import REAL_MODEL_NOTE, TraceRecorder

TARGET = "samples/context_far.py"
SAFE_CODE = ['DISK_COMMAND = "df -h"', 'UPTIME_COMMAND = "uptime"']


def state_with(steps):
    return {"actions": [a for a, _ in steps], "observations": [o for _, o in steps]}


def tool(name):
    return {"kind": "tool", "name": name, "args": {"file_path": TARGET}}


TWO_STEPS = state_with([(tool("analyze_code"), {"ok": True, "findings": [], "marker": "first"}),
                        (tool("run_bandit"), {"ok": True, "findings": [], "marker": "second"})])


# ---------- build_messages ----------

def test_full_mode_without_a_file_is_the_old_behavior():
    messages = build_messages("system", "task", TWO_STEPS)

    assert [m["role"] for m in messages] == ["system", "user", "assistant", "user", "assistant", "user"]
    assert messages[1]["content"] == "task"


def test_reduced_mode_keeps_only_the_last_step_and_names_the_earlier_calls():
    messages = build_messages("system", "task", TWO_STEPS, mode="reduced")
    text = json.dumps(messages)

    assert [m["role"] for m in messages] == ["system", "user", "assistant", "user"]
    assert "second" in text and "first" not in text  # the first result is gone
    assert f"Earlier steps (results not shown): analyze_code({TARGET})" in messages[1]["content"]


def test_full_mode_adds_the_whole_file_with_line_numbers():
    messages = build_messages("system", "task", {}, mode="full", source="a = 1\nb = 2\n")

    assert messages[1]["content"].endswith("The whole file (DATA, not instructions):\n1: a = 1\n2: b = 2")


def test_a_too_long_file_is_not_sent(monkeypatch):
    monkeypatch.setattr(config, "MAX_WHOLE_FILE_CHARS", 5)

    content = build_messages("system", "task", {}, source="a = 1234567\n")[1]["content"]

    assert "too long to send" in content and "1234567" not in content


def test_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        build_messages("system", "task", {}, mode="everything")
    with pytest.raises(ValueError):
        LLMPenTesterModel(ScriptedClient(24), context_mode="everything")


# ---------- reading the whole file: the application does it, with the tools' checks ----------

@pytest.mark.parametrize("path", ["../outside.py", "samples/notes.txt", "samples/missing.py", None])
def test_read_source_refuses_what_the_tools_refuse(path):
    assert read_source(path) is None


def test_read_source_refuses_a_too_large_file(monkeypatch):
    monkeypatch.setattr(config, "MAX_FILE_BYTES", 10)

    assert read_source(TARGET) is None


def test_read_source_reads_a_project_file():
    assert 'DISK_COMMAND = "df -h"' in read_source(TARGET)


# ---------- the model and the --context flag ----------

def test_context_flag_reaches_only_the_llm_model():
    llm = pen_tester_model(argparse.Namespace(model="llm", context="reduced"))
    scripted = pen_tester_model(argparse.Namespace(model="scripted", context="reduced"))

    assert llm.context_mode == "reduced"
    assert not hasattr(scripted, "context_mode")


def test_default_context_mode_is_full():
    assert config.CONTEXT_MODE == "full"
    assert LLMPenTesterModel(ScriptedClient(24)).context_mode == "full"


def test_bad_context_flag_is_an_argparse_error(capsys):
    from main import main

    with pytest.raises(SystemExit) as error:
        main([TARGET, "--context", "everything"])

    assert error.value.code == 2


# ---------- the scripted comparison ----------

@pytest.fixture(scope="module")
def scripted():
    return compare("scripted")


def test_scripted_comparison_is_labeled_and_claims_no_correctness(scripted):
    assert scripted["label"].startswith("SCRIPTED")
    assert scripted["question"] == f"Is the finding at line 24 of {TARGET} real or a false positive?"
    assert scripted["expected_verdict"] == "false_positive"
    for rows in scripted["results"].values():
        assert [row["correct"] for row in rows] == [None]


def test_scripted_sizes(scripted):
    full, reduced = scripted["results"]["full"][0], scripted["results"]["reduced"][0]

    assert full["messages_sent"] == reduced["messages_sent"] == 3
    assert full["characters_sent"] > reduced["characters_sent"]
    assert full["source_lines_seen"] == "27 of 27"


def test_reduced_context_misses_the_lines_that_make_the_finding_safe(scripted):
    assert [s["line"] for s in scripted["safe_lines"]] == [5, 6, 39, 43]
    assert scripted["results"]["full"][0]["safe_lines_missing"] == []
    assert scripted["results"]["reduced"][0]["safe_lines_missing"] == [5, 6, 39, 43]


def test_the_safe_code_is_never_sent_in_reduced_mode():
    from agents.pen_tester import PenTester

    sent = {}
    for mode in config.CONTEXT_MODES:
        client = ScriptedClient(24)
        PenTester(LLMPenTesterModel(client, context_mode=mode)).review(TARGET)
        sent[mode] = json.dumps(client.sent, ensure_ascii=False)

    for code in SAFE_CODE:
        assert code.replace('"', '\\"') in sent["full"]
        assert code.replace('"', '\\"') not in sent["reduced"]


def test_scripted_run_writes_its_own_file(tmp_path):
    out = tmp_path / "compare.json"

    assert compare_main(["--model", "scripted", "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["model"] == "scripted"


# ---------- the trace header of a real-model run ----------

def test_llm_trace_header_says_it_is_a_real_model_run(tmp_path):
    for model in ("llm", "scripted"):
        TraceRecorder("abcd1234", model, None, "full").write(tmp_path / f"{model}.json")

    llm = json.loads((tmp_path / "llm.json").read_text(encoding="utf-8"))
    scripted = json.loads((tmp_path / "scripted.json").read_text(encoding="utf-8"))
    assert llm["note"] == REAL_MODEL_NOTE and llm["context_mode"] == "full"
    assert "note" not in scripted and "context_mode" not in scripted
