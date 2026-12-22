"""eval/run_eval.py (step 25): matching, counting, totals and the request guard.

Most tests use hand-made reports. Only one runs the real scripted review, on three small cases.
No test asks a real model: the "llm" tests pass a fake review function.
"""

import json
import sys

import pytest

import config
import models.llm_adapter

sys.path.insert(0, str(config.PROJECT_ROOT / "eval"))
import run_eval  # noqa: E402

CASES = json.loads((config.PROJECT_ROOT / "eval" / "cases.json").read_text(encoding="utf-8"))
BY_NAME = {case["file"][len("samples/"):-len(".py")]: case for case in CASES}
KEYS = ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY")


def perfect_report(case, team="team", stop_reason=None, requests=None):
    """The report of a review that ends exactly as expected."""
    agent = "solo" if team == "single" else "pen_tester"
    if case["expected_stop_reason"]:
        stop_reason = f"{agent}: {case['expected_stop_reason']}"
    return {
        "status": case["expected_status"],
        "stop_reason": stop_reason,
        "findings": [{**f, "reason": "test"} for f in case["expected_findings"]],
        "cards": [{**c, "attempts": 1} for c in case["expected_cards"]],
        "model_requests": requests or {},
        "report_files": {"json": "reports/x.json"},
    }


def got(case, **changes):
    return run_eval.result_of({**perfect_report(case), **changes})


def verdict(line, cwe, value):
    return {"line": line, "cwe": cwe, "verdict": value, "reason": "test"}


# ---------- one case matches, or says why not ----------

@pytest.mark.parametrize("name", BY_NAME)
def test_the_expected_result_matches_with_no_differences(name):
    assert run_eval.differences(BY_NAME[name], got(BY_NAME[name])) == []


def test_a_wrong_verdict_is_a_missing_and_an_unexpected_finding():
    case = BY_NAME["context_far"]

    found = run_eval.differences(case, got(case, findings=[verdict(24, "CWE-78", "real")]))

    assert found == ["missing finding: line 24 CWE-78 false_positive", "unexpected finding: line 24 CWE-78 real"]


def test_a_wrong_card_status_and_a_wrong_report_status_are_differences():
    case = BY_NAME["injection"]
    card = {"line": 9, "cwe": "CWE-78", "status": "needs_you", "attempts": 3}

    found = run_eval.differences(case, got(case, cards=[card], status="partial"))

    assert found == ["missing card: line 9 CWE-78 ready", "unexpected card: line 9 CWE-78 needs_you",
                     "status partial, expected complete"]


def test_an_api_failure_does_not_look_like_the_expected_syntax_error():
    case = BY_NAME["syntax_error"]

    assert run_eval.differences(case, got(case, stop_reason="solo: syntax_error")) == []
    assert run_eval.differences(case, got(case, stop_reason="pen_tester: http_error (503)")) == [
        "stop reason pen_tester: http_error (503), expected syntax_error"]


# ---------- TP, FN, TN, FP ----------

@pytest.mark.parametrize("name, changes, expected", [
    ("two_findings", {}, {"TP": 2}),
    ("two_findings", {"findings": [verdict(7, "CWE-89", "real"), verdict(11, "CWE-78", "false_positive")]},
     {"TP": 1, "FN": 1}),
    ("two_findings", {"findings": [verdict(7, "CWE-89", "real")]}, {"TP": 1, "FN": 1}),
    ("context_far", {}, {"TN": 1}),
    ("context_far", {"findings": [verdict(24, "CWE-78", "real")]}, {"FP": 1}),
    ("clean", {}, {"TN": 1}),
    ("clean", {"findings": [verdict(3, "CWE-78", "real")]}, {"FP": 1}),
    ("clean", {"findings": [verdict(3, "CWE-78", "false_positive")]}, {"TN": 1}),
    # A review that failed judged nothing: a missed weakness, but never a TN.
    ("two_findings", {"status": "error", "findings": []}, {"FN": 2}),
    ("context_far", {"status": "error", "findings": []}, {"no_result": 1}),
    ("clean", {"status": "error"}, {"no_result": 1}),
    ("syntax_error", {}, {}),
])
def test_how_each_result_is_counted(name, changes, expected):
    counts = run_eval.count_verdicts(BY_NAME[name], got(BY_NAME[name], **changes))

    assert {key: value for key, value in counts.items() if value} == expected


def result(name, matched=True, seconds=1.0, requests=None, **changes):
    return {"file": BY_NAME[name]["file"], "matched": matched, "got": got(BY_NAME[name], **changes),
            "requests": requests or {}, "seconds": seconds}


def test_the_totals_of_a_hand_made_run():
    names = ("two_findings", "injection", "context_far", "clean")
    results = [
        result("two_findings", requests={"tester": 6},
               cards=[{"line": 7, "cwe": "CWE-89", "status": "ready", "attempts": 1},
                      {"line": 11, "cwe": "CWE-78", "status": "ready", "attempts": 2}]),
        result("injection", matched=False, requests={"tester": 9},
               cards=[{"line": 9, "cwe": "CWE-78", "status": "needs_you", "attempts": 3}]),
        result("context_far", matched=False, findings=[verdict(24, "CWE-78", "real")], seconds=2.5),
        result("clean"),
    ]

    t = run_eval.totals([BY_NAME[name] for name in names], results, True, "llm")

    assert (t["TP"], t["FN"], t["TN"], t["FP"], t["no_result"]) == (3, 0, 1, 1, 0)
    assert (t["TPR"], t["FPR"], t["score"]) == (1.0, 0.5, 0.5)
    assert (t["cases_matched"], t["cases_total"], t["matched_share"], t["target_met"]) == (2, 4, 0.5, False)
    assert (t["cards"], t["ready_share"], t["mean_attempts"]) == (3, 0.667, 2.0)
    assert t["requests"] == {"tester": 15} and t["seconds"] == 5.5


@pytest.mark.parametrize("matched, met", [(13, True), (12, True), (11, False)])
def test_the_target_is_12_of_13(matched, met):
    results = [result(name, matched=index < matched) for index, name in enumerate(BY_NAME)]

    assert run_eval.target_cases(len(CASES)) == 12 and run_eval.target_cases(10) == 9
    assert run_eval.totals(CASES, results, True, "llm")["target_met"] is met
    assert run_eval.totals(CASES, results, True, "scripted")["target_met"] is None  # it only checks the pipeline


def test_no_rate_is_made_up_when_there_is_nothing_to_divide():
    t = run_eval.totals([BY_NAME["syntax_error"]], [result("syntax_error")], True, "llm")

    assert t["TPR"] is None and t["FPR"] is None and t["score"] is None and t["ready_share"] is None


# ---------- the request estimate and the guard ----------

def test_the_estimate_of_one_run_per_provider(monkeypatch):
    monkeypatch.delenv("SOLO_PROVIDER", raising=False)

    assert run_eval.estimate(CASES, "team") == {"groq": 39, "gemini": 39, "openrouter": 39}
    assert run_eval.estimate(CASES, "single") == {"groq": 117}


@pytest.fixture
def llm(tmp_path, monkeypatch):
    """Run the evaluation as --model llm with a fake review. Returns (exit code, files, reviews made)."""
    monkeypatch.delenv("SOLO_PROVIDER", raising=False)
    for key in KEYS:
        monkeypatch.setenv(key, "test-value")

    def run(*flags, answer=perfect_report):
        made = []

        def fake_review(file_path, team, model):
            made.append((file_path, team))
            return answer(BY_NAME[file_path[len("samples/"):-len(".py")]], team)

        code = run_eval.main(["--model", "llm", *flags], run_review=fake_review, folder=tmp_path)
        files = {data["team"]: data for data in
                 (json.loads(p.read_text(encoding="utf-8")) for p in tmp_path.glob("results-llm-*.json"))}
        return code, files, made
    return run


def test_a_missing_key_stops_before_any_review(llm, monkeypatch, capsys):
    monkeypatch.delenv("GEMINI_API_KEY")

    code, files, made = llm("--team", "team")

    assert (code, files, made) == (2, {}, [])
    assert "GEMINI_API_KEY" in capsys.readouterr().err


def test_two_team_runs_are_refused_before_any_review(llm, capsys):
    code, files, made = llm("--team", "team", "--runs", "2")

    assert (code, files, made) == (2, {}, [])
    assert "78 expected openrouter requests are more than --max-requests 45" in capsys.readouterr().err


def test_the_teams_take_turns_and_the_first_one_alternates(llm):
    code, files, made = llm("--team", "both")

    assert code == 0 and set(files) == {"team", "single"}
    assert [team for _, team in made[:4]] == ["team", "single", "single", "team"]
    assert made[0][0] == made[1][0] == CASES[0]["file"]
    for data in files.values():
        assert data["state"] == "COMPLETE" and data["note"].startswith("REAL-MODEL RUN")
        assert data["runs"][0]["totals"]["cases_matched"] == 13 and data["runs"][0]["totals"]["target_met"] is True
    assert files["single"]["model_names"].keys() == {"solo"}
    assert "test-value" not in json.dumps(files)


def test_the_guard_stops_the_team_in_the_middle_and_the_single_agent_goes_on(llm):
    def answer(case, team):  # the checks send more requests than expected (retries)
        return perfect_report(case, team, requests={"tester": 14} if team == "team" and case["expected_cards"] else {})

    code, files, made = llm("--team", "both", answer=answer)

    team, single = files["team"], files["single"]
    assert code == 2 and team["state"] == "INCOMPLETE" and "--max-requests is 45" in team["stopped_because"]
    # login, injection, bandit_cases: 42 sent. sql_fstring needs 3 more (45 is allowed) and sends 14, so 56 were
    # sent. The next case is not started, although sql_safe_param itself is expected to need none.
    assert [case["file"] for case in team["runs"][0]["cases"]] == [case["file"] for case in CASES[:6]]
    assert "56 requests sent, samples/sql_safe_param.py" in team["stopped_because"]
    assert team["runs"][0]["complete"] is False
    assert team["runs"][0]["totals"]["matched_share"] is None and team["runs"][0]["totals"]["target_met"] is None
    assert single["state"] == "COMPLETE" and single["runs"][0]["totals"]["target_met"] is True


def test_a_429_stops_only_that_team_and_is_not_counted_as_a_failed_case(llm, capsys):
    def answer(case, team):
        if team == "team" and case["file"] == "samples/injection.py":
            return {**perfect_report(case, team), "status": "partial", "cards": [],
                    "stop_reason": "tester: http_error (429)"}
        return perfect_report(case, team)

    code, files, made = llm("--team", "both", answer=answer)
    totals = files["team"]["runs"][0]["totals"]

    assert code == 2 and files["team"]["state"] == "INCOMPLETE"
    assert "http_error (429)" in files["team"]["stopped_because"]
    assert (totals["cases_judged"], totals["cases_matched"], totals["target_met"]) == (1, 1, None)
    assert files["single"]["state"] == "COMPLETE"
    assert "INCOMPLETE, no success metric" in capsys.readouterr().out


@pytest.mark.parametrize("team, agent", [("team", "pen_tester"), ("single", "solo")])
def test_a_real_429_goes_through_main_and_stops_the_team(tmp_path, monkeypatch, team, agent):
    monkeypatch.delenv("SOLO_PROVIDER", raising=False)
    for key in KEYS:
        monkeypatch.setenv(key, "test-value")
    monkeypatch.setattr(models.llm_adapter, "urllib_transport", lambda url, headers, body, timeout: (429, "", None))

    code = run_eval.main(["--model", "llm", "--team", team], folder=tmp_path)
    [data] = [json.loads(p.read_text(encoding="utf-8")) for p in tmp_path.glob("results-*.json")]
    [case] = data["runs"][0]["cases"]

    assert code == 2 and data["state"] == "INCOMPLETE"
    assert data["stopped_because"] == f"samples/login.py: {agent}: http_error (429)"
    assert case["matched"] is None
    assert case["requests"][agent] == 3  # the first request and two retries: failed requests are counted


def test_a_review_without_a_report_is_a_failed_case(llm):
    def answer(case, team):
        return None if case["file"] == "samples/clean.py" else perfect_report(case, team)

    code, files, made = llm("--team", "single", answer=answer)
    totals = files["single"]["runs"][0]["totals"]

    assert code == 0 and (totals["cases_matched"], totals["no_result"], totals["target_met"]) == (12, 1, True)


def test_a_changed_sample_fails_the_evaluation(tmp_path, monkeypatch):
    (tmp_path / "samples").mkdir()
    (tmp_path / "samples" / "clean.py").write_text("x = 1\n", encoding="utf-8")
    cases_file = tmp_path / "cases.json"
    cases_file.write_text(json.dumps([BY_NAME["clean"]]), encoding="utf-8")
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)

    def changes_the_file(file_path, team, model):
        (tmp_path / file_path).write_text("x = 2\n", encoding="utf-8")
        return perfect_report(BY_NAME["clean"], team)

    code = run_eval.main(["--team", "team", "--cases", str(cases_file)], run_review=changes_the_file, folder=tmp_path)
    [data] = [json.loads(p.read_text(encoding="utf-8")) for p in tmp_path.glob("results-*.json")]

    assert code == 2 and data["state"] == "INCOMPLETE"
    assert data["stopped_because"] == "samples/clean.py changed during the evaluation"


# ---------- the real scripted review ----------

def test_the_scripted_evaluation_of_three_cases_for_both_teams(tmp_path):
    names = ("injection", "shell_near_constant", "syntax_error")
    cases_file = tmp_path / "cases.json"
    cases_file.write_text(json.dumps([BY_NAME[name] for name in names]), encoding="utf-8")

    code = run_eval.main(["--model", "scripted", "--team", "both", "--cases", str(cases_file)], folder=tmp_path)
    files = [json.loads(p.read_text(encoding="utf-8")) for p in tmp_path.glob("results-scripted-*.json")]

    assert code == 0 and {data["team"] for data in files} == {"team", "single"}
    for data in files:
        [run] = data["runs"]
        assert data["note"].startswith("SCRIPTED") and data["state"] == "COMPLETE" and run["complete"]
        # The scripted pen_tester always says real, so the false_positive case fails, as predicted.
        assert [case["matched"] for case in run["cases"]] == [True, False, True]
        assert (run["totals"]["cases_matched"], run["totals"]["as_predicted"]) == (2, 3)
        assert (run["totals"]["TP"], run["totals"]["FP"], run["totals"]["target_met"]) == (1, 1, None)
