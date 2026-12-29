"""Measuring --rag: experiments/retrieval_eval.py and eval/run_eval.py --rag. No model and no network."""

import json

import pytest

from eval import run_eval
from experiments import retrieval_eval
from tests.test_eval import BY_NAME, CASES, KEYS, perfect_report, usual_requests

GIVEN = [{"id": "cwe-89/fix", "source": "https://example.test"}]


# ---------- the search ----------

def test_the_numbers_in_the_documents_are_the_numbers_of_the_code(capsys):
    """docs/EVALUATION.md has these numbers. A change in the notes or in the search must change both."""
    assert retrieval_eval.main() == 0
    lines = [" ".join(line.split()) for line in capsys.readouterr().out.splitlines()]

    assert "score only 24 of 24 0 of 6" in lines
    assert "with the rule check 24 of 24 6 of 6" in lines


def test_a_finding_without_an_expected_note_stops_the_experiment(monkeypatch, capsys):
    monkeypatch.setattr(retrieval_eval, "sample_findings", lambda: {("new.py", 1): {}})

    assert retrieval_eval.main() == 2 and "new.py" in capsys.readouterr().err


# ---------- the evaluation ----------

@pytest.fixture
def evaluate(tmp_path, monkeypatch):
    """Run the evaluation as --model llm with a fake review. Returns (exit code, the rag value of each review)."""
    monkeypatch.delenv("SOLO_PROVIDER", raising=False)
    for key in KEYS:
        monkeypatch.setenv(key, "test-value")

    def run(*flags):
        asked = []

        def fake_review(file_path, team, model, rag=False):
            asked.append(rag)
            report = usual_requests(BY_NAME[file_path[len("samples/"):-len(".py")]], team)
            if rag:  # each card got a note, and only the ready ones cite it
                for card in report["cards"]:
                    card["notes"] = {"given": GIVEN, "cited": ["cwe-89/fix"] if card["status"] == "ready" else []}
            return report

        return run_eval.main(["--model", "llm", *flags], run_review=fake_review, folder=tmp_path), asked
    return run


def read(folder, pattern):
    [path] = folder.glob(pattern)
    return path, json.loads(path.read_text(encoding="utf-8"))


def test_a_rag_run_says_so_and_counts_the_notes(evaluate, tmp_path, capsys):
    code, asked = evaluate("--team", "team", "--rag")
    # Another name than results-llm-team-*, so the table of the runs without --rag never takes it.
    path, data = read(tmp_path, "results-llm-rag-team-*.json")
    [run] = data["runs"]
    ready = sum(card["status"] == "ready" for case in CASES for card in case["expected_cards"])
    cards = sum(len(case["expected_cards"]) for case in CASES)

    assert code == 0 and asked == [True] * len(CASES) and data["rag"] is True
    assert run["cases"][0]["got"]["cards"][0]["notes"] == {"given": ["cwe-89/fix"], "cited": ["cwe-89/fix"]}
    assert (run["totals"]["cards_with_a_note"], run["totals"]["cards_that_cite"]) == (cards, ready)
    assert run["totals"]["cases_matched"] == 13  # the notes never decide whether a case matches
    assert f"rag: {cards} of {cards} cards got a note, {ready} cite one" in capsys.readouterr().out


def test_a_run_without_rag_is_as_before(evaluate, tmp_path):
    code, asked = evaluate("--team", "team")
    path, data = read(tmp_path, "results-llm-team-*.json")

    assert code == 0 and not any(asked)
    assert "rag" not in data and "cards_that_cite" not in data["runs"][0]["totals"]
    assert not any("notes" in card for case in data["runs"][0]["cases"] for card in case["got"]["cards"])


@pytest.mark.parametrize("first, second", [(["--rag"], []), ([], ["--rag"])])
def test_resume_never_mixes_runs_with_and_without_rag(evaluate, tmp_path, capsys, first, second):
    evaluate("--team", "single", "--max-solo-requests", "55", *first)
    path, data = read(tmp_path, "results-llm-*.json")
    before = path.read_bytes()

    code, asked = evaluate("--team", "single", "--resume", str(path), *second)

    assert (code, asked) == (2, []) and path.read_bytes() == before
    assert "not the same as in that run: rag" in capsys.readouterr().err


def test_a_rag_run_is_resumed_with_rag(evaluate, tmp_path):
    evaluate("--team", "single", "--max-solo-requests", "55", "--rag")
    path, data = read(tmp_path, "results-llm-rag-single-*.json")

    code, asked = evaluate("--team", "single", "--resume", str(path), "--rag")
    path, data = read(tmp_path, "results-llm-rag-single-*.json")

    assert code == 0 and asked and all(asked) and data["state"] == "COMPLETE" and data["rag"] is True


def test_the_real_review_command_gets_the_flag(tmp_path):
    cases_file = tmp_path / "cases.json"
    cases_file.write_text(json.dumps([BY_NAME["injection"]]), encoding="utf-8")

    code = run_eval.main(["--model", "scripted", "--team", "both", "--rag", "--cases", str(cases_file)], folder=tmp_path)

    assert code == 0
    for team in run_eval.TEAMS:
        path, data = read(tmp_path, f"results-scripted-rag-{team}-*.json")
        [card] = data["runs"][0]["cases"][0]["got"]["cards"]
        assert card["notes"] == {"given": ["cwe-78/fix"], "cited": ["cwe-78/fix"]}
