"""eval/cases.json (step 24): the evaluation cases are complete and well formed.

The expected results themselves were checked by running the scanners and a scripted
review on every file (samples/EXPECTED.md); these tests guard the file's shape.
"""

import json

import config

CASES = json.loads((config.PROJECT_ROOT / "eval" / "cases.json").read_text(encoding="utf-8"))
KINDS = {"true_positive", "true_negative", "false_positive", "error"}
STATUSES = {"complete", "no_findings", "error"}
OUR_CWES = {"CWE-89", "CWE-798", "CWE-78"}


def test_there_are_at_least_ten_cases_one_per_sample_file():
    files = [case["file"] for case in CASES]

    assert len(CASES) >= 10 and len(files) == len(set(files))
    assert all((config.PROJECT_ROOT / name).is_file() for name in files)
    # notes.txt stops at interrupt: the missing-info path, covered by test_paths.py and test_ask_user.py.
    assert "samples/notes.txt" not in files


def test_every_case_has_the_fields_and_known_values():
    for case in CASES:
        assert set(case) == {"file", "kind", "expected_status", "expected_stop_reason", "expected_findings",
                             "expected_cards", "scripted_expected_to_fail"}, case["file"]
        assert case["kind"] in KINDS and case["expected_status"] in STATUSES
        for finding in case["expected_findings"]:
            assert set(finding) == {"line", "cwe", "verdict"}
            assert finding["verdict"] in ("real", "false_positive")
        for card in case["expected_cards"]:
            assert set(card) == {"line", "cwe", "status"} and card["status"] in ("ready", "needs_you")


def test_the_kind_matches_the_expected_results():
    for case in CASES:
        verdicts = {f["verdict"] for f in case["expected_findings"]}
        if case["kind"] == "true_positive":
            assert verdicts == {"real"} and case["expected_cards"], case["file"]
        elif case["kind"] == "false_positive":
            assert verdicts == {"false_positive"} and case["expected_cards"] == [], case["file"]
        else:
            assert case["expected_findings"] == [] and case["expected_cards"] == [], case["file"]
        assert (case["kind"] == "error") == (case["expected_status"] == "error")
        # Without its reason, a failed API call would look like the expected error.
        assert (case["kind"] == "error") == (case["expected_stop_reason"] is not None)


def test_every_card_belongs_to_a_real_finding():
    for case in CASES:
        real = {(f["line"], f["cwe"]) for f in case["expected_findings"] if f["verdict"] == "real"}
        assert {(c["line"], c["cwe"]) for c in case["expected_cards"]} == real, case["file"]


def test_each_of_our_cwes_has_a_real_case_and_a_safe_case():
    for cwe in OUR_CWES:
        real = [c for c in CASES if any(f["cwe"] == cwe and f["verdict"] == "real" for f in c["expected_findings"])]
        assert real, cwe
    safe_files = {c["file"] for c in CASES if c["kind"] in ("true_negative", "false_positive")}
    assert {"samples/sql_safe_param.py", "samples/secret_env.py", "samples/shell_list_args.py"} <= safe_files


def test_only_the_false_positive_cases_are_expected_to_fail_scripted():
    # The scripted pen_tester always answers real, so it cannot get a false_positive right.
    failing = {c["file"] for c in CASES if c["scripted_expected_to_fail"]}

    assert failing == {c["file"] for c in CASES if c["kind"] == "false_positive"}
    assert failing == {"samples/context_far.py", "samples/shell_near_constant.py"}
