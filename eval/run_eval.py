"""The evaluation: run main.py review on every case of eval/cases.json and compare with the expected result.

    .venv\\Scripts\\python.exe eval/run_eval.py --model scripted --team both     (Windows)
    python eval/run_eval.py --model llm --team team --runs 1                    (Linux / Colab)

Each team (team = three agents, single = one agent) gets its own result file,
eval/results-<model>-<team>-<date>-<time>.json, so a later run never overwrites an earlier one.
With --team both the two teams take turns on every case, and the one that starts alternates.

A case matches only if the findings (line, CWE, verdict), the cards (line, CWE, status), the
report's status and its stop reason are all as expected: nothing missing and nothing extra.

The success metric, fixed before any real run: at least 90% of the cases (12 of 13) in EVERY
real-model run. Each run is reported on its own. A scripted run checks the pipeline only.

OpenRouter's free tier allows about 50 requests per UTC day, and failed requests count too. So the
expected number of requests is checked against --max-requests before the first request and again
before every case. A team that runs out, or gets a 429 from its provider, stops: its file says
INCOMPLETE, and that run has no success metric.

One run of the single agent does not fit in one day of Groq's free plan, so it can be split:

    ... eval/run_eval.py --model llm --team single --max-solo-requests 55
    ... eval/run_eval.py --model llm --team single --max-solo-requests 55 --resume eval/results-llm-single-<...>.json

--resume keeps every case that finished, also a failed one, so no result is ever replaced by a
better one. Only a case that the provider's limit stopped runs again.

--rag runs every review with --rag. Its result file says "rag": true, has another name
(results-<model>-rag-<team>-...), and is never resumed together with a run without --rag.
"""

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import time
from collections import Counter
from contextlib import redirect_stdout
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # so "import main" works when the script is run directly
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
import main as app  # noqa: E402
from models.llm_adapter import LLMClient  # noqa: E402
from models.llm_solo import solo_provider  # noqa: E402
from reports import file_sha256  # noqa: E402

TEAMS = ("team", "single")
TARGET_PERCENT = 90
# One agent run usually takes 3 requests: two tool calls and the final (docs/traces/normal_run_llm.json).
REQUESTS_PER_AGENT_RUN = 3
LIMITED_PROVIDER = "openrouter"
OUT_OF_QUOTA = "(429)"  # how a rate limit looks in a report's stop_reason: "tester: http_error (429)"
NOTES = {"scripted": "SCRIPTED: no model was asked. This checks the pipeline, not the judgment of a real model.",
         "llm": "REAL-MODEL RUN: real providers answered, so another run can give other results."}
# What must be the same on every day of one run. Otherwise it would mix results of two different things.
SAME_ON_RESUME = ("team", "model", "model_names", "cases_sha256", "samples_sha256", "runs_requested", "rag")


# ---------- one case ----------

def result_of(report):
    """What a case is judged by: the findings, the cards, the status and the stop reason of a report."""
    stop = report["stop_reason"]
    cards = [{key: c[key] for key in ("line", "cwe", "status", "attempts")} for c in report["cards"]]
    for card, full in zip(cards, report["cards"]):
        if "notes" in full:  # only with --rag; not part of what is judged
            card["notes"] = {"given": [note["id"] for note in full["notes"]["given"]], "cited": full["notes"]["cited"]}
    return {
        "findings": [{key: f[key] for key in ("line", "cwe", "verdict", "reason")} for f in report["findings"]],
        "cards": cards,
        "status": report["status"],
        "stop_reason": stop,
    }


def differences(case, got):
    """Every way the result differs from the expected one. An empty list means the case matches."""
    found = []
    for name, last in (("findings", "verdict"), ("cards", "status")):
        want = Counter((x["line"], x["cwe"], x[last]) for x in case[f"expected_{name}"])
        have = Counter((x["line"], x["cwe"], x[last]) for x in got[name])
        for word, items in (("missing", want - have), ("unexpected", have - want)):
            found += [f"{word} {name[:-1]}: line {line} {cwe} {value}" for line, cwe, value in sorted(items.elements())]
    if got["status"] != case["expected_status"]:
        found.append(f"status {got['status']}, expected {case['expected_status']}")
    # "pen_tester: syntax_error" and "solo: syntax_error" are the same reason.
    stop = got["stop_reason"].split(": ", 1)[-1] if got["stop_reason"] else None
    if stop != case["expected_stop_reason"]:
        found.append(f"stop reason {got['stop_reason']}, expected {case['expected_stop_reason']}")
    return found


def count_verdicts(case, got):
    """TP, FN, TN and FP of one case, per finding. A file with no expected findings is one safe unit.

    A review that ended in error judged nothing: a real finding is then missed (FN), and safe code
    is no_result, never a TN. The error case is not about a verdict, so it counts nowhere here.
    """
    counts = Counter()
    if case["kind"] == "error":
        return counts
    if got is None or got["status"] == "error":
        for finding in case["expected_findings"]:
            counts["FN" if finding["verdict"] == "real" else "no_result"] += 1
        if not case["expected_findings"]:
            counts["no_result"] += 1
        return counts

    judged_real = {(f["line"], f["cwe"]) for f in got["findings"] if f["verdict"] == "real"}
    expected = {(f["line"], f["cwe"]): f["verdict"] for f in case["expected_findings"]}
    for place, verdict in expected.items():
        if verdict == "real":
            counts["TP" if place in judged_real else "FN"] += 1
        else:
            counts["FP" if place in judged_real else "TN"] += 1
    extra = judged_real - set(expected)
    counts["FP"] += len(extra)
    if not expected and not extra:
        counts["TN"] += 1
    return counts


def totals(cases, results, complete, model):
    """The numbers of one run. results: one entry per case that ran, as evaluate() makes them."""
    judged = [r for r in results if r["matched"] is not None]  # None: stopped by the provider's limit
    by_file = {case["file"]: case for case in cases}
    counts = Counter()
    for r in judged:
        counts.update(count_verdicts(by_file[r["file"]], r["got"]))
    tpr = share(counts["TP"], counts["TP"] + counts["FN"])
    fpr = share(counts["FP"], counts["FP"] + counts["TN"])
    cards = [card for r in judged if r["got"] for card in r["got"]["cards"]]
    requests = Counter()
    for r in results:
        requests.update(r["requests"] or {})
    matched = sum(r["matched"] for r in judged)
    needed = target_cases(len(cases))
    data = {
        "cases_total": len(cases),
        "cases_judged": len(judged),
        "cases_matched": matched,
        "matched_share": share(matched, len(cases)) if complete else None,
        "target": f"at least {needed} of {len(cases)} cases ({TARGET_PERCENT}%)",
        "target_met": matched >= needed if complete and model == "llm" else None,
        **{name: counts[name] for name in ("TP", "FN", "TN", "FP", "no_result")},
        "TPR": tpr,
        "FPR": fpr,
        "score": round(tpr - fpr, 3) if tpr is not None and fpr is not None else None,
        "cards": len(cards),
        "ready_share": share(sum(card["status"] == "ready" for card in cards), len(cards)),
        "mean_attempts": share(sum(card["attempts"] for card in cards), len(cards)),
        "requests": dict(requests),
        "seconds": round(sum(r["seconds"] for r in results), 2),
    }
    notes = [card["notes"] for card in cards if "notes" in card]
    if notes:  # only with --rag
        data["cards_with_a_note"] = sum(bool(n["given"]) for n in notes)
        data["cards_that_cite"] = sum(bool(n["cited"]) for n in notes)
    if model == "scripted":
        data["as_predicted"] = sum(r["matched"] != by_file[r["file"]]["scripted_expected_to_fail"] for r in judged)
    return data


def share(part, whole):
    return round(part / whole, 3) if whole else None


def target_cases(total):
    return -(-total * TARGET_PERCENT // 100)  # rounded up: 13 cases -> 12


# ---------- requests ----------

def providers_of(team):
    """Which provider each agent of this team asks."""
    return {"solo": solo_provider()} if team == "single" else dict(config.AGENT_PROVIDER)


def estimate(cases, team):
    """Expected requests per provider for one run: one scan per case, and one fix and one check
    per real finding (one attempt). More attempts and HTTP retries send more."""
    providers = providers_of(team)
    needed = Counter()
    for case in cases:
        real = sum(f["verdict"] == "real" for f in case["expected_findings"])
        for role, agent_runs in (("pen_tester", 1), ("developer", real), ("tester", real)):
            needed[providers["solo" if team == "single" else role]] += agent_runs * REQUESTS_PER_AGENT_RUN
    return needed


def model_names(team):
    names = {}
    for agent, provider in providers_of(team).items():
        client = LLMClient(provider, model_env="SOLO_MODEL" if agent == "solo" else None)
        names[agent] = f"{provider}: {client.model}"
    return names


# ---------- the run ----------

def review(file_path, team, model, rag=False):
    """Run the real command in this process. Returns its report, or None if it printed none (a crash)."""
    out = io.StringIO()
    with redirect_stdout(out):
        app.main(["review", file_path, "--team", team, "--model", model, *(["--rag"] if rag else [])])
    try:
        report = json.loads(out.getvalue())
    except ValueError:
        return None
    return report if isinstance(report, dict) and "cards" in report else None


def code_version():
    """The git commit that runs now, with "-dirty" if a tracked file was changed. None without git."""
    try:
        done = subprocess.run(["git", "describe", "--always", "--dirty", "--exclude=*"], cwd=ROOT,
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() or None


class TeamResults:
    """The runs of one team, and its result file. The file is written after every case, so a
    stopped evaluation keeps what it has; it says INCOMPLETE until the last run is done."""

    def __init__(self, team, model, cases, cases_file, runs, started, folder, rag=False):
        self.team, self.model, self.cases = team, model, cases
        self.providers = providers_of(team) if model == "llm" else {}
        self.stopped = False
        # Another name with --rag, so whoever lists the runs without it never takes this one for one of them.
        name = f"{model}-rag-{team}" if rag else f"{model}-{team}"
        self.path = Path(folder) / f"results-{name}-{started:%Y%m%d-%H%M%S}.json"
        # One entry per command that worked on this file: a run that was resumed has more than one.
        day = {"started": started.isoformat(timespec="seconds"), "commit": code_version()}
        self.data = {
            "note": NOTES[model],
            "state": "INCOMPLETE",
            "stopped_because": "not finished",
            "started": started.isoformat(timespec="seconds"),
            "started_utc": started.astimezone(timezone.utc).isoformat(timespec="seconds"),
            "model": model,
            "team": team,
            "model_names": model_names(team) if model == "llm" else {},
            "cases_file": Path(cases_file).name,  # never a full path: the result file goes into git
            # Of the content, not the bytes: git gives the file other line endings on Windows and on Linux.
            "cases_sha256": hashlib.sha256(json.dumps(cases, sort_keys=True).encode("utf-8")).hexdigest(),
            "samples_sha256": {case["file"]: file_sha256(config.PROJECT_ROOT / case["file"]) for case in cases},
            "review_deadline_seconds": (config.SOLO_REVIEW_DEADLINE_SECONDS if team == "single"
                                        else config.REVIEW_DEADLINE_SECONDS),
            "runs_requested": runs,
            "days": [day],
            "runs": [],
        }
        if rag:  # a run without --rag has no such key, like every run from before step 37
            self.data["rag"] = True

    def resume(self, path):
        """Continue the unfinished run of an earlier result file, in that same file.
        Returns why this is not possible, or None. Nothing is written before the next case."""
        try:
            old = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return "not a readable result file"
        if not isinstance(old, dict) or old.get("state") != "INCOMPLETE":
            return "its state is not INCOMPLETE"
        changed = [key for key in SAME_ON_RESUME if old.get(key) != self.data.get(key)]
        if changed:
            return f"not the same as in that run: {', '.join(changed)}"
        for run in old["runs"]:
            stopped = [r for r in run["cases"] if r["matched"] is None]
            run["cases"] = [r for r in run["cases"] if r["matched"] is not None]
            run["interrupted"] = run.get("interrupted", []) + stopped  # they run again, but stay on record
        old["days"] += self.data["days"]
        old["stopped_because"] = "not finished"
        self.path, self.data = Path(path), old
        return None

    def todo(self, run):
        """The cases of this run that have no result yet."""
        runs = self.data["runs"]
        done = {r["file"] for r in runs[run - 1]["cases"]} if len(runs) >= run else set()
        return [case for case in self.cases if case["file"] not in done]

    def add(self, run, result):
        if len(self.data["runs"]) < run:
            self.data["runs"].append({"run": run, "complete": False, "totals": None, "cases": []})
        current = self.data["runs"][run - 1]
        current["cases"].append(result)
        current["complete"] = (len(current["cases"]) == len(self.cases)
                               and all(r["matched"] is not None for r in current["cases"]))
        current["totals"] = totals(self.cases, current["cases"], current["complete"], self.model)
        self.save()

    def stop(self, reason):
        self.stopped = True
        self.data["stopped_because"] = reason
        self.save()

    def finish(self):
        self.data.update(state="COMPLETE", stopped_because=None)
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def evaluate(case, team, model, run_review):
    """One case for one team: run the review and judge its report."""
    day = datetime.now().astimezone().isoformat(timespec="seconds")
    start = time.perf_counter()
    report = run_review(case["file"], team, model)
    seconds = round(time.perf_counter() - start, 2)
    expected = {key[len("expected_"):]: case[key] for key in case if key.startswith("expected_")}
    if report is None:
        return {"file": case["file"], "ran": day, "matched": False, "differences": ["the review gave no report"],
                "expected": expected, "got": None, "requests": None, "seconds": seconds, "report_file": None}
    got = result_of(report)
    found = differences(case, got)
    out_of_quota = model == "llm" and OUT_OF_QUOTA in (got["stop_reason"] or "")
    return {
        "file": case["file"],
        "ran": day,
        # The provider refused, so the case says nothing about the agents: neither matched nor failed.
        "matched": None if out_of_quota else not found,
        "differences": found,
        "expected": expected,
        "got": got,
        "requests": report["model_requests"],
        "seconds": seconds,
        "report_file": report.get("report_files", {}).get("json"),
    }


def run_all(all_results, cases, runs, max_requests, run_review, max_solo_requests=None):
    """Every case for every team, in turns. Returns False if a sample file changed."""
    sent = 0  # requests to the limited provider, by every team of this evaluation
    solo_sent = 0  # requests of the single agent today, to any provider
    for run in range(1, runs + 1):
        for index, case in enumerate(cases):
            order = all_results if (run + index) % 2 else all_results[::-1]
            for results in order:
                if results.stopped or case not in results.todo(run):  # done on an earlier day
                    continue
                solo_needed = sum(estimate([case], "single").values()) if results.team == "single" else 0
                if solo_needed and max_solo_requests is not None and solo_sent + solo_needed > max_solo_requests:
                    continue  # left for another day; a smaller case may still fit today
                limited = LIMITED_PROVIDER in results.providers.values()  # never for a scripted run
                needed = estimate([case], results.team)[LIMITED_PROVIDER] if limited else 0
                if limited and sent + needed > max_requests:
                    results.stop(f"{LIMITED_PROVIDER}: {sent} requests sent, {case['file']} needs about {needed} "
                                 f"more, and --max-requests is {max_requests}")
                    continue
                path = config.PROJECT_ROOT / case["file"]
                before = file_sha256(path)
                result = evaluate(case, results.team, results.model, run_review)
                if result["requests"] is None:
                    sent += needed  # unknown, so assume the estimate
                else:
                    sent += sum(count for agent, count in result["requests"].items()
                                if results.providers.get(agent) == LIMITED_PROVIDER)
                if results.team == "single":
                    solo_sent += solo_needed if result["requests"] is None else sum(result["requests"].values())
                results.add(run, result)
                word = {True: "match", False: "NO MATCH", None: "stopped"}[result["matched"]]
                print(f"run {run} {results.team:6} {case['file']:32} {word:9} {result['seconds']}s", flush=True)
                if file_sha256(path) != before:
                    for each in all_results:
                        each.stop(f"{case['file']} changed during the evaluation")
                    return False
                if result["matched"] is None:
                    results.stop(f"{case['file']}: {result['got']['stop_reason']}")
    for results in all_results:
        left = [case["file"] for case in results.todo(runs)]
        if left and not results.stopped:
            results.stop(f"{solo_sent} requests sent today, --max-solo-requests is {max_solo_requests}. "
                         f"Left for another day: {', '.join(left)}")
        if not results.stopped:
            results.finish()
    return True


def print_table(all_results):
    print(f"\n{'team':7}{'run':4}{'matched':9}{'TP':>4}{'FN':>4}{'TN':>4}{'FP':>4}{'TPR':>7}{'FPR':>7}{'score':>7}"
          f"{'ready':>7}{'att.':>6}{'req.':>6}{'sec.':>8}  target")
    for results in all_results:
        for run in results.data["runs"]:
            t = run["totals"]
            matched = f"{t['cases_matched']}/{t['cases_total']}" if run["complete"] else "-"
            target = {True: "met", False: "NOT met", None: "-"}[t["target_met"]]
            print(f"{results.team:7}{run['run']:<4}{matched:9}{t['TP']:>4}{t['FN']:>4}{t['TN']:>4}{t['FP']:>4}"
                  f"{number(t['TPR']):>7}{number(t['FPR']):>7}{number(t['score']):>7}{number(t['ready_share']):>7}"
                  f"{number(t['mean_attempts']):>6}{sum(t['requests'].values()):>6}{t['seconds']:>8}  {target}")
            if "cards_that_cite" in t:
                print(f"        rag: {t['cards_with_a_note']} of {t['cards']} cards got a note, "
                      f"{t['cards_that_cite']} cite one")
            if "as_predicted" in t:
                print(f"        scripted: {t['as_predicted']} of {t['cases_judged']} cases ended as predicted")
        if results.stopped:
            print(f"{results.team}: INCOMPLETE, no success metric. {results.data['stopped_because']}")
        print(f"{results.team}: wrote {results.path.name}")


def number(value):
    return "-" if value is None else f"{value:.2f}"


def main(argv=None, run_review=review, folder=ROOT / "eval"):
    parser = argparse.ArgumentParser(description="Evaluate the team and the single agent on eval/cases.json.")
    parser.add_argument("--model", choices=("scripted", "llm"), default="scripted")
    parser.add_argument("--team", choices=(*TEAMS, "both"), default="both")
    parser.add_argument("--runs", type=int, default=1, help="runs per team (default: 1)")
    parser.add_argument("--cases", default=str(ROOT / "eval" / "cases.json"))
    parser.add_argument("--max-requests", type=int, default=45,
                        help="stop before sending more than about this many requests to OpenRouter (default: 45)")
    parser.add_argument("--max-solo-requests", type=int,
                        help="the single agent's requests today: a case that does not fit is left for another day")
    parser.add_argument("--resume", metavar="PATH",
                        help="continue an INCOMPLETE result file of the single agent; finished cases are kept")
    parser.add_argument("--rag", action="store_true",
                        help="run every review with --rag, into a result file of its own")
    args = parser.parse_args(argv)
    if args.rag:
        run_review = partial(run_review, rag=True)
    if args.runs < 1:
        parser.error("--runs must be 1 or more")
    if args.resume and args.team != "single":
        parser.error("--resume works with --team single only")
    if args.runs > 1 and (args.resume or args.max_solo_requests is not None):
        parser.error("--resume and --max-solo-requests work with one run (--runs 1)")
    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    teams = TEAMS if args.team == "both" else (args.team,)

    if args.model == "llm":
        try:
            providers = {provider for team in teams for provider in providers_of(team).values()}
        except ValueError as error:  # an unknown SOLO_PROVIDER
            print(f"error: {error}", file=sys.stderr)
            return 2
        missing = sorted(config.PROVIDERS[p]["key_env"] for p in providers
                         if not os.environ.get(config.PROVIDERS[p]["key_env"]))
        if missing:
            print(f"error: missing in .env: {', '.join(missing)}. Nothing was sent.", file=sys.stderr)
            return 2

    started = datetime.now().astimezone()
    all_results = [TeamResults(team, args.model, cases, args.cases, args.runs, started, folder, args.rag)
                   for team in teams]
    if args.resume:
        [results] = all_results
        problem = results.resume(args.resume)
        if problem:
            print(f"error: cannot resume {args.resume}: {problem}. Nothing was sent.", file=sys.stderr)
            return 2
        print(f"resuming {results.path.name}: {len(cases) - len(results.todo(1))} finished cases are kept, "
              f"{len(results.todo(1))} are left")
    if "single" in teams and args.max_solo_requests is not None:
        left = all_results[-1].todo(1)
        biggest = max(((sum(estimate([case], "single").values()), case["file"]) for case in left),
                      default=(0, None))
        if biggest[0] > args.max_solo_requests:
            print(f"error: {biggest[1]} needs about {biggest[0]} requests, more than --max-solo-requests "
                  f"{args.max_solo_requests}, so it could never run. Nothing was sent.", file=sys.stderr)
            return 2

    if args.model == "llm":
        expected = Counter()
        for team, results in zip(teams, all_results):
            one_run = estimate(results.todo(1), team)
            print(f"expected requests, {team}, {args.runs} run(s): "
                  + ", ".join(f"{name} {count * args.runs}" for name, count in sorted(one_run.items()) if count))
            expected.update({name: count * args.runs for name, count in one_run.items()})
        print(f"{LIMITED_PROVIDER}: about 50 requests per UTC day, failed ones count too. "
              "What was already sent today is not known here: lower --max-requests by it.")
        if expected[LIMITED_PROVIDER] > args.max_requests:
            print(f"error: {expected[LIMITED_PROVIDER]} expected {LIMITED_PROVIDER} requests are more than "
                  f"--max-requests {args.max_requests}. Nothing was sent.", file=sys.stderr)
            return 2

    unchanged = run_all(all_results, cases, args.runs, args.max_requests, run_review, args.max_solo_requests)
    print_table(all_results)
    return 0 if unchanged and not any(results.stopped for results in all_results) else 2


if __name__ == "__main__":
    sys.exit(main())
