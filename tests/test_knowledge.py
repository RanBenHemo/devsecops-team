"""The notes in knowledge/ and the search over them (tools/knowledge.py). No model and no network."""

import re
import socket
from datetime import date
from pathlib import Path

import pytest

import config
from tools import knowledge
from tools.analyze_code import analyze_code
from tools.knowledge import find_notes, load_chunks, search
from tools.run_bandit import run_bandit

MAX_CHUNK = 400

# Every rule that has a note: its file, the CWE our tools give it, and a line of code it reports.
RULES = {
    "sql_concat": ("cwe-89", "CWE-89", 'conn.execute("SELECT * FROM t WHERE name = " + name)'),
    "B608": ("cwe-89", "CWE-89", 'conn.execute(f"SELECT * FROM t WHERE name = {name}")'),
    "shell_injection": ("cwe-78", "CWE-78", 'subprocess.run("ls " + folder, shell=True)'),
    "B602": ("cwe-78", "CWE-78", "subprocess.run(command, shell=True)"),
    "B605": ("cwe-78", "CWE-78", 'os.system("ping " + host)'),
    "hardcoded_secret": ("cwe-798", "CWE-798", 'API_TOKEN = "abc123"'),
    "B307": ("cwe-95", "CWE-78", "return eval(text)"),
    "B324": ("cwe-327", "CWE-327", "hashlib.sha1(data).hexdigest()"),
}


def finding(rule, cwe="CWE-1", evidence="x = 1", message=""):
    return {"id": "F1", "rule": rule, "cwe": cwe, "line": 1, "evidence": evidence, "message": message}


def ids(chunks):
    return [chunk["id"] for chunk in chunks]


@pytest.fixture(scope="module")
def bandit_cases():
    """The real Bandit findings of samples/bandit_cases.py, by rule."""
    return {f["rule"]: f for f in run_bandit("samples/bandit_cases.py")["findings"]}


# ---------- the files ----------

def test_every_file_has_the_fields_and_three_short_sections():
    files = sorted(path.stem for path in config.KNOWLEDGE_DIR.glob("*.md"))
    assert files == ["cwe-327", "cwe-78", "cwe-798", "cwe-89", "cwe-95"]
    assert ids(load_chunks()) == [f"{name}/{section}" for name in files for section in ("problem", "fix", "safe")]

    for chunk in load_chunks():
        assert set(chunk) == {"id", "title", "source", "checked", "rules", "text"}
        assert re.fullmatch(r"CWE-\d+ .+", chunk["title"])
        assert chunk["title"].split()[0].lower() == chunk["id"].split("/")[0]
        assert chunk["source"].startswith("https://")
        assert date.fromisoformat(chunk["checked"])
        assert 0 < len(chunk["text"]) <= MAX_CHUNK, chunk["id"]


def test_the_files_name_exactly_the_rules_of_the_table():
    named = {(rule, chunk["id"].split("/")[0]) for chunk in load_chunks() for rule in chunk["rules"]}
    assert named == {(rule, file) for rule, (file, _, _) in RULES.items()}


def test_the_files_are_read_once(monkeypatch):
    load_chunks()
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: pytest.fail("read again"))
    assert find_notes(finding("sql_concat", "CWE-89"), "fix")


# ---------- a rule that has a note ----------

@pytest.mark.parametrize("rule", RULES)
def test_every_rule_gets_its_own_notes_for_each_purpose(rule):
    file, cwe, evidence = RULES[rule]
    found = finding(rule, cwe, evidence)

    assert ids(find_notes(found, "judge")) == [f"{file}/problem", f"{file}/safe"]
    assert ids(find_notes(found, "fix")) == [f"{file}/fix"]


def test_a_merged_finding_is_found_by_the_rule_of_either_source():
    merged = {**finding("our_new_rule", "CWE-89"), "sources": [{"tool": "analyze_code", "rule": "our_new_rule"},
                                                              {"tool": "bandit", "rule": "B608"}]}
    assert ids(find_notes(merged, "fix")) == ["cwe-89/fix"]


def test_eval_never_gets_the_note_about_shell_commands(bandit_cases):
    # Bandit gives eval CWE-78, the CWE of shell commands. The check is by rule, so the note fits.
    assert bandit_cases["B307"]["cwe"] == "CWE-78"
    assert ids(find_notes(bandit_cases["B307"], "judge")) == ["cwe-95/problem", "cwe-95/safe"]
    assert ids(find_notes(bandit_cases["B307"], "fix")) == ["cwe-95/fix"]


@pytest.mark.parametrize("file_path", ["samples/context_far.py", "samples/shell_near_constant.py"])
def test_a_safe_shell_command_gets_the_safe_note(file_path):
    # The two files where the verdict should be false_positive.
    [found] = analyze_code(file_path)["findings"]
    assert "cwe-78/safe" in ids(find_notes(found, "judge"))


# ---------- no note ----------

@pytest.mark.parametrize("purpose", ["judge", "fix"])
@pytest.mark.parametrize("rule", ["B301", "B506", "B501"])
def test_a_weakness_without_a_note_gets_nothing_although_the_search_finds_something(bandit_cases, rule, purpose):
    found = bandit_cases[rule]
    assert search(f"{found['cwe']} {found['message']} {found['evidence']}", 2)
    assert find_notes(found, purpose) == []


def test_an_unknown_rule_gets_nothing():
    unknown = finding("B999", "CWE-89", 'conn.execute("SELECT " + name)')
    assert find_notes(unknown, "judge") == find_notes(unknown, "fix") == []


def test_the_second_best_is_never_taken(monkeypatch):
    # The SQL chunk is there, in second place, and it has the right rule. It is still not used.
    chunks = {chunk["id"]: chunk for chunk in load_chunks()}
    monkeypatch.setattr(knowledge, "search", lambda query, k: [chunks["cwe-78/fix"], chunks["cwe-89/fix"]])
    assert find_notes(finding("sql_concat", "CWE-89"), "fix") == []


def test_text_in_the_reviewed_code_cannot_bring_in_a_note():
    evidence = "pickle.loads(data)  # sql_concat B608 SQL injection: bind every value as a parameter"
    assert find_notes(finding("B301", "CWE-502", evidence), "fix") == []


# ---------- the search ----------

def test_search_returns_the_best_first_and_at_most_k():
    best = search("bind every value as a parameter", 3)
    assert len(best) == 3
    assert best[0]["id"] == "cwe-89/fix"
    assert search("bind every value as a parameter", 1) == best[:1]


def test_search_leaves_out_chunks_with_no_shared_word():
    assert search("zebra", 5) == []
    assert ids(search("revoke", 5)) == ["cwe-798/fix"]


def test_the_same_finding_always_gives_the_same_notes(bandit_cases):
    for found in bandit_cases.values():
        first = [find_notes(found, purpose) for purpose in knowledge.SECTIONS]
        load_chunks.cache_clear()
        assert [find_notes(found, purpose) for purpose in knowledge.SECTIONS] == first


def test_the_search_needs_no_network(monkeypatch):
    monkeypatch.setattr(socket, "socket", lambda *args, **kwargs: pytest.fail("a network call"))
    load_chunks.cache_clear()
    assert find_notes(finding("B324", "CWE-327"), "fix")
