"""eval/run_eval.py (steps 25 and 26b): matching, counting, totals, the request guard and resume.

Most tests use hand-made reports. Only one runs the real scripted review, on three small cases.
No test asks a real model: the "llm" tests pass a fake review function.
"""

import json
import sys

import pytest

import config
import main as app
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


# ---------- one run of the single agent on more than one day (step 26b) ----------

SOLO = ("--team", "single")


def usual_requests(case, team):
    """A perfect review that sends exactly the expected number of requests."""
    return perfect_report(case, team, requests={"solo": sum(run_eval.estimate([case], "single").values())})


def result_file(folder):
    [path] = folder.glob("results-llm-single-*.json")
    return path


def test_a_case_that_does_not_fit_today_is_left_and_a_smaller_one_runs(llm, capsys):
    code, files, made = llm(*SOLO, "--max-solo-requests", "55", answer=usual_requests)
    data = files["single"]

    # login 21 and injection 9 are 30. bandit_cases (33) does not fit, the small ones after it do.
    names = [path[len("samples/"):-len(".py")] for path, _ in made]
    assert names == ["login", "injection", "clean", "context_far", "sql_fstring", "sql_safe_param",
                     "secret_env", "shell_list_args"]
    assert code == 2 and data["state"] == "INCOMPLETE" and data["runs"][0]["totals"]["target_met"] is None
    assert data["stopped_because"].startswith("54 requests sent today, --max-solo-requests is 55. Left for another day: ")
    assert "samples/bandit_cases.py" in data["stopped_because"]
    assert "INCOMPLETE, no success metric" in capsys.readouterr().out


def test_a_run_continues_on_other_days_and_every_case_runs_once(llm, tmp_path):
    llm(*SOLO, "--max-solo-requests", "55", answer=usual_requests)
    path, days = result_file(tmp_path), 1
    made_later = []
    while json.loads(path.read_text(encoding="utf-8"))["state"] == "INCOMPLETE" and days < 10:
        code, files, made = llm(*SOLO, "--max-solo-requests", "55", "--resume", str(path), answer=usual_requests)
        made_later += made
        days += 1
    data = files["single"]
    cases = data["runs"][0]["cases"]

    assert code == 0 and days == 3 and len(data["days"]) == 3  # 117 requests, at most 55 a day
    assert sorted(r["file"] for r in cases) == sorted(case["file"] for case in CASES) and len(made_later) == 5
    assert data["stopped_because"] is None and data["runs"][0]["complete"] is True
    assert data["runs"][0]["totals"]["cases_matched"] == 13 and data["runs"][0]["totals"]["target_met"] is True
    assert result_file(tmp_path) == path  # still one file for one run


def test_each_case_says_when_it_ran_and_a_resume_does_not_change_it(llm, tmp_path):
    llm(*SOLO, "--max-solo-requests", "55", answer=usual_requests)
    path = result_file(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    for case in data["runs"][0]["cases"]:
        case["ran"] = "2026-12-23T18:00:00+02:00"
    path.write_text(json.dumps(data), encoding="utf-8")

    code, files, made = llm(*SOLO, "--resume", str(path), answer=usual_requests)
    ran = {r["file"]: r["ran"] for r in files["single"]["runs"][0]["cases"]}

    assert code == 0 and ran["samples/login.py"] == "2026-12-23T18:00:00+02:00"
    assert ran["samples/bandit_cases.py"] != "2026-12-23T18:00:00+02:00"
    assert all(day["started"] and "commit" in day for day in files["single"]["days"])


def test_a_failed_case_is_kept_and_only_the_case_with_a_429_runs_again(llm, tmp_path):
    def first_day(case, team):
        if case["file"] == "samples/login.py":  # a wrong answer: a real result, although a bad one
            return {**usual_requests(case, team), "findings": []}
        return {**perfect_report(case, team, requests={"solo": 4}), "status": "partial",
                "stop_reason": "solo: http_error (429)"}

    code, files, made = llm(*SOLO, answer=first_day)
    assert code == 2 and len(made) == 2 and files["single"]["state"] == "INCOMPLETE"

    code, files, made = llm(*SOLO, "--resume", str(result_file(tmp_path)), answer=usual_requests)
    run = files["single"]["runs"][0]

    assert code == 0 and "samples/login.py" not in [path for path, _ in made] and len(made) == 12
    assert run["cases"][0]["file"] == "samples/login.py" and run["cases"][0]["matched"] is False
    assert run["totals"]["cases_matched"] == 12
    [interrupted] = run["interrupted"]  # the stopped attempt and its requests stay on record
    assert interrupted["file"] == "samples/injection.py" and interrupted["requests"] == {"solo": 4}


@pytest.mark.parametrize("change, reason", [
    ({"state": "COMPLETE"}, "its state is not INCOMPLETE"),
    ({"cases_sha256": "other"}, "cases_sha256"),
    ({"model_names": {"solo": "groq: another-model"}}, "model_names"),
    ({"samples_sha256": {"samples/login.py": "other"}}, "samples_sha256"),
    ({"team": "team"}, "team"),
])
def test_a_run_that_would_mix_two_things_is_not_resumed(llm, tmp_path, capsys, change, reason):
    llm(*SOLO, "--max-solo-requests", "55", answer=usual_requests)
    path = result_file(tmp_path)
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), **change}), encoding="utf-8")
    before = path.read_bytes()

    code, files, made = llm(*SOLO, "--resume", str(path), answer=usual_requests)

    assert (code, made) == (2, []) and path.read_bytes() == before
    error = capsys.readouterr().err
    assert reason in error and "Nothing was sent" in error


def test_a_missing_file_is_not_resumed(llm, tmp_path, capsys):
    code, files, made = llm(*SOLO, "--resume", str(tmp_path / "no.json"))

    assert (code, files, made) == (2, {}, []) and "not a readable result file" in capsys.readouterr().err


def test_a_cap_that_is_too_small_for_a_case_is_refused(llm, capsys):
    code, files, made = llm(*SOLO, "--max-solo-requests", "30")

    assert (code, files, made) == (2, {}, [])
    assert "samples/bandit_cases.py needs about 33 requests" in capsys.readouterr().err


@pytest.mark.parametrize("flags", [("--team", "team", "--resume", "x.json"), ("--team", "both", "--resume", "x.json"),
                                   (*SOLO, "--runs", "2", "--max-solo-requests", "55")])
def test_resume_is_only_for_one_run_of_the_single_agent(llm, flags):
    with pytest.raises(SystemExit):
        llm(*flags)


def test_the_cap_of_the_single_agent_does_not_touch_the_team(llm):
    code, files, made = llm("--team", "both", "--max-solo-requests", "55", answer=usual_requests)

    assert files["team"]["state"] == "COMPLETE" and len([1 for _, team in made if team == "team"]) == 13
    assert files["single"]["state"] == "INCOMPLETE"


@pytest.mark.parametrize("team, seconds", [("team", 600), ("single", 1800)])
def test_only_the_single_agent_gets_the_longer_deadline(monkeypatch, capsys, team, seconds):
    made = []

    class RecordedDeadline(app.Deadline):
        def __init__(self, seconds):
            made.append(seconds)
            super().__init__(seconds)

    monkeypatch.setattr(app, "Deadline", RecordedDeadline)

    app.main(["review", "samples/clean.py", "--team", team])

    assert made == [seconds]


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
