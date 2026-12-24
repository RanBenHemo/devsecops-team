# BUILD_PLAN_FINAL.md — from milestone 2 to the final submission, instructions for Claude Code

Ran Ben Hemo, Chen Kadosh · written 20.12.2026, revised 20.12.2026 after Claude Code's review of the code
Presentation: **Friday 25.12.2026** · final submission: two weeks after the course ends

Read `AGENTS.md` first; every rule there still holds (branch per step, tests before every
commit, learning mode, no secrets, Hebrew docs, Colab on Linux with Python 3.12 and 3.13,
`docs/ARCHITECTURE.md` updated in every step).
Milestone 2 was submitted as tag `milestone-2` (commit `db6108e`).
**Never move or delete the tags `milestone-1` and `milestone-2`.**
**Do not merge into `main` until the milestone 2 grade arrives.** Each step branches from the
previous step's branch (21b → 22 → 23 → 24 → 25 → 26 → 26b → 28 → 27), and its PR targets that branch's base
only when the user says so. When the grade arrives, the user merges the chain in order.

## 1. What is still missing (promised in the proposal and the milestone reports)

| # | Promise | Where it was promised | Today |
|---|---|---|---|
| 1 | **Evaluation, success metric 9/10 cases** | proposal §10; `docs/milestone2.md` | 6 samples, no eval runner |
| 2 | **A real model for the single agent, and a real team-vs-single comparison** | `CHANGES.md` #32; `ARCHITECTURE.md` §6, §7; the lecturer: "why 3 agents and not 1" | `--team single --model llm` is refused |
| 3 | The scripted developer fixes all three rules (S3) | `BUILD_PLAN.md` S3 | fixes only `hardcoded_secret` |
| 4 | RAG on OWASP and CWE (lesson 6) | `ARCHITECTURE.md` §7, 6e; `milestone2.md` | missing |
| 5 | Docker with no network for the behavior tests | `ARCHITECTURE.md` §7, 6g | missing; the lecturer: only if time remains |
| 6 | Proof levels on cards (O1 / 6f) | `ARCHITECTURE.md` §7 | only the `proof` field exists |

Rows 1–3 come **before the presentation**. Row 4 is built before it, off by default, and measured after it.
Rows 5–6 come after it, before the final submission.

## 2. Ideas taken from other projects (ideas only, never their code)

Write our own code and our own samples. Name the source of each idea in `docs/CHANGES.md`.

| Idea | Taken from | Where it goes |
|---|---|---|
| An expected-results file: every test case is either a true vulnerability or a false positive for **one** CWE; both kinds for every CWE | OWASP Benchmark (`expectedresults-*.csv`) | `eval/cases.json` (step 24) |
| Scorecard: TP, FN, TN, FP, TPR (recall), FPR, and score = TPR − FPR | OWASP Benchmark scoring | `eval/run_eval.py` (step 25) |
| Sample files named by CWE, one weakness per file, short and synthetic | SecurityEval (`CWE-089_...py`) | the new samples (step 24) |
| The model asks for more code itself while it analyses | Vulnhuntr | nothing new is built; the closest ideas we have are `read_snippet` (the developer asks for lines) and `--context full` (the whole file is sent up front, which is not the same idea) |
| SARIF 2.1.0 report, so GitHub and IDEs can show findings | the SARIF standard used by GitHub code scanning (check the source before citing any specific tool in `CHANGES.md`) | `reports.py` writes `.sarif` (step 28) |
| CI: run the tests on every PR on Linux with Python 3.12 and 3.13 | common GitHub practice | `.github/workflows/tests.yml` (step 21b) |

## 3. Steps before the presentation

Each step: its own branch from the previous step's branch (not from `main`), all tests pass, `docs/ARCHITECTURE.md`
updated, then stop and give the owner the files, a commit message and the git commands.
All existing tests must keep passing; if one must change, say which and why first.

### Step 21b · `step21b-ci` — owner Ran, first, before step 22 (moved up from step 28) — built 20.12

- `.github/workflows/tests.yml`: `pytest -q` on `ubuntu-latest` with Python 3.12 and 3.13,
  on every push and PR. No keys in the workflow. With two students merging in parallel and
  a full suite of about 11 minutes on Windows, CI catches a Linux break after every PR.
- README: one line and a CI badge.

### Step 22 · `step22-scripted-fixes` — owner Ran (S3)

- `ScriptedDeveloperModel` also fixes `sql_concat` (parameterised query with `?`) and
  `shell_injection` (argument list, no `shell=True`). Bandit-only rules stay `skipped`.
- Scripted `review samples/login.py` now gives **three `ready` cards**.
- Regenerate every saved scripted trace that changes (`docs/traces/normal_run.json`,
  `transient_failure_run.json`, `single_agent_run.json`, `path_*.json`) with their scripts,
  and list which files changed. **Do not regenerate `docs/team_vs_single.json`:** it is the
  milestone 1 record and `docs/milestone1.md` quotes its numbers.
- `docs/milestone1.md` and `docs/milestone2.md` stay exactly as submitted. In
  `docs/ARCHITECTURE.md` §1ה, the table that quotes `team_vs_single.json` ("F1 ready, F2
  and F3 needs_you … 4.18 seconds") is **not** changed; add one line above it saying it is
  the milestone 1 result with the old scripted developer.
- About six test files expect F2 and F3 `needs_you` today, among them
  `tests/test_paths.py` (written by Chen in M2-3). List every test that must change and why, and wait for a yes,
  before changing any of them. Update every doc that says
  "F2 and F3 `needs_you`" about the current code (README, `ARCHITECTURE.md` §4 and §6),
  but not the milestone records listed above.
- Tests: the two new fixes pass `rescan`, works and attack on `login.py` and `injection.py`.
  The behavior tests for both samples already exist (`samples/behavior/test_login_*.py`,
  `test_injection_*.py`) and `tests/test_behavior_samples.py` already checks good fixes;
  use them as they are and add only what the new fixes need.

### Step 23 · `step23-solo-llm` — owner Ran (row 2)

- `models/llm_solo.py`: one model and **one prompt** with a short section per phase
  (`scan`, `fix`, `verify`); the phase comes from `state.phase()`, as today.
- Provider: **ask the user before writing code** (suggestion: Groq `openai/gpt-oss-120b`,
  the strongest of our three, so the single agent is not handicapped). Override in `.env`
  with `SOLO_PROVIDER` and `SOLO_MODEL`. Keys only in `.env` / Colab Secrets.
- Keep one fresh run per phase, like the team, so the comparison isolates exactly one
  variable: one general model and one prompt for every role, against three focused agents
  with three providers. Everything else (graph order, enforcement, attempts, tools) is the
  same, so any difference in the results comes from that variable. The growing single
  history planned in `ARCHITECTURE.md` §7 is dropped: write this reason in `CHANGES.md` and
  in `EVALUATION.md`, in these words, so the reader does not see it as the same pipeline.
- `--team single --model llm` is no longer refused. All solo enforcement stays as it is.
- Tests with a fake client, like `tests/test_llm_developer.py`: the prompt of each phase,
  JSON parsing, and that a bad reply ends in `invalid_action`.

### Step 24 · `step24-eval-samples` — owner Ran, after step 23

At least **10 evaluation cases** in all (the existing samples count). New synthetic files,
each 10–30 lines, one intended weakness or one intended false positive:

| File | Intended result |
|---|---|
| `samples/sql_fstring.py` | CWE-89, f-string query, `real` |
| `samples/sql_safe_param.py` | parameterised query, no finding (true negative) |
| `samples/secret_attr.py` | CWE-798, secret in a class attribute, `real` |
| `samples/secret_env.py` | secret read from `os.environ`, no finding |
| `samples/shell_list_args.py` | `subprocess.run([...])` without shell, no finding |
| `samples/shell_near_constant.py` | `cmd = "..."` a constant variable, used with `shell=True` two lines below: `false_positive`. Not a literal inside the call: `analyze_code` skips literals (`_is_literal`), so only a variable makes our rule fire |
| `samples/two_findings.py` | CWE-89 and CWE-78 in one file, both `real` |
| `samples/syntax_error.py` | does not parse: a controlled error, no findings |

- Before writing each file, run `analyze_code` and Bandit on it and confirm the rule
  really fires (or really does not). Never write an expected result that was not checked.
- The scripted pen_tester always answers `real`, so `shell_near_constant.py` is expected to
  **fail in the scripted evaluation** and is a test of the real model only. Write this in
  `EXPECTED.md` and in `cases.json` (`"scripted_expected_to_fail": true`).
- A row per file in `samples/EXPECTED.md`: line, CWE, expected verdict, expected card.
- `works` and `attack` behavior tests (`samples/behavior/`) for every file where a `ready`
  card is expected, in the style of `test_login_*.py`.
- `eval/cases.json`: one entry per **sample file**. Of P1–P5 only P1 (`login.py`) and P5
  (`injection.py`) are included. P2, P3 and P4 stay ordinary tests: P2 now stops at
  `interrupt` and exits with code 4, P3 is `login.py` with a mock Bandit that times out
  (a plain review of `login.py` is P1), and P4 is a permission case, not a review. Each entry has `file`,
  `expected_findings` (line, CWE, verdict), `expected_cards` and `kind`
  (`true_positive`, `true_negative`, `false_positive`, `error`). Like OWASP Benchmark,
  every one of our three CWEs has at least one real case and one safe case.
- Tests: **extend** the existing `tests/test_behavior_samples.py` so it proves for each new file that `works` passes and
  `attack` fails on the original, and both pass on a good fix.

### Step 25 · `step25-eval-runner` — owner Ran, after step 24

- `eval/run_eval.py --model scripted|llm --team team|single|both --runs N --cases eval/cases.json`
  runs `review` on every case, in alternating order of teams (`both` is the default), and
  writes `eval/results-<model>-<team>-<date>-<time>.json` with a header: date, model names,
  `REAL-MODEL RUN` or `SCRIPTED`. The date and time are in the name, so a second run never
  overwrites the first.
- First, the review report (`.json` and `.md`) gets every finding with its verdict and
  reason, not only the cards, so the human also sees what the model marked
  `false_positive` (before this step a `false_positive` finding was in no card and not in the
  report). The runner reads the verdicts from the report, never from the trace.
- A review whose findings are all `false_positive` ends as `complete`. `no_findings` now
  means only that the tools found nothing.
- Per case: matched or not (findings by line and CWE, verdicts, card statuses, the report's
  status and `expected_stop_reason` all equal the expected), time, model requests, attempts,
  the stop reason.
- Totals: **matched cases / total**, TP, FN, TN, FP, TPR, FPR,
  score = TPR − FPR, share of `ready` cards, mean attempts, requests, time.
- **The success metric, fixed before any real run:** at least 90% of the cases (12 of 13) in
  **every** real-model run, each run reported separately. A scripted run is not measured
  against it.
- Counting is per finding: a `real` finding is TP or FN, a `false_positive` finding is TN or
  FP, and a clean file is one safe unit. The error case counts only in the matched cases.
- The sha256 of every sample before and after: unchanged, or the run fails.
- It prints a small table. `tests/test_eval.py` runs the scripted mode for both teams on a
  few cases and checks the totals arithmetic on a hand-made result.
- **Quota:** OpenRouter allows about 50 requests per UTC day, and failed requests count too.
  Print the expected request count before a real run and stop if OpenRouter's part is above
  `--max-requests` (default 45); check again before every case. A team that runs out, or
  gets a 429, stops, and its file says `INCOMPLETE` and has no success metric.

### Step 26 · `step26-evaluation-report` — owner Ran

- **No separate quota probe: the first full real run is the probe.** If OpenRouter runs out,
  the guard stops the team and marks its file `INCOMPLETE`. That file is kept, but it has no
  success metric, and the team runs again on another UTC day.
- **One team run per day.** One run over the 13 cases is expected to send about 39 requests to
  OpenRouter, out of about 50 per day. Failed requests count too, and the day is a UTC day.
  Requests sent earlier that day are not known to the runner: lower `--max-requests` by them.
- **The days:** the UTC day starts at 02:00 Israel time, so Tuesday 22.12 has a full
  OpenRouter quota. Real run 1 is on Tuesday, run 2 on Wednesday, and Thursday is a spare day.
- **Run 2 runs from the branch `step26-evaluation-report`**, so it measures the same code as run 1.
  The steps built on Tuesday evening are on later branches and use no model quota.
- **The single agent: see step 26b.** All its requests go to Groq, about 117 per run.
  The plan was to run it on the same day as the team. But Groq's page (read 22.12.2026) gives
  the Free plan 10 requests per minute and 100 per day for `openai/gpt-oss-120b`, for the whole
  account, and the pen_tester needs about 39 of them for a team run. If the account has these
  limits, a single-agent run does not fit in one day, and running it next to the team can also
  stop the team with a 429.
- **Groq's 8,000 tokens per minute** (Free plan): before run 1 the Groq client waits after every
  request in proportion to its tokens (`TOKENS_PER_MINUTE`, 6,000). In a simulation this adds
  about 5 to 7.5 minutes to a team run.
- The user (not Claude Code) runs the real evaluation for both teams, at least 2 runs each,
  so on at least two days. Keys stay in `.env` / Colab Secrets.
- `docs/EVALUATION.md` (Hebrew), **only from the result files**: the totals table team vs
  single, scripted vs real, every failed case with its cause, what was not tested.
- If three agents show no advantage, say so plainly and tell the user: the proposal
  promised to reduce to one agent in that case. Never adjust a number.
- `docs/team_vs_single.json` stays as the milestone 1 record; the new comparison lives in
  `eval/results-*.json`.

### Step 26b · `step26b-solo-resume` — owner Ran, after real run 1

- Prepare the single agent for Groq's free plan. Nothing in the team run changes.
- Resume: `--resume <result file>` continues an `INCOMPLETE` run on another day, in the same file.
  Finished cases are kept, also failed ones; only a case that a 429 stopped runs again. The file
  records when each case ran and the commit of each day. It is refused if the cases, the samples
  or the model changed.
- `--max-solo-requests N`: a case that does not fit today is left, and the next one that fits runs.
- The single agent's review deadline is 1,800 seconds (`SOLO_REVIEW_DEADLINE_SECONDS`): about 27
  seconds per request with the token pacing, 33 requests for `bandit_cases.py` (15 minutes), and 57
  for `login.py` with 3 attempts per finding (26 minutes). The team's stays 600 seconds.
- **Days per run: at least two, three with a safety margin.** Run 1 used 38 of Groq's 100 daily
  requests, so 62 are left; one single-agent run needs about 112 to 117. With a cap of 55 a day it
  takes three days. Its tokens (an estimate: 227,000 to 274,000) are also more than the 200,000 of
  one day, so it does not fit in one day even without a team run.

### Step 28 · `step28-sarif` — owner Ran, after step 26b — built 22.12

- Output only: no decision, status or exit code changes.
- `reports.py` also writes `reports/<name>.sarif` (SARIF 2.1.0): `ruleId` = CWE and rule,
  location = file and line, the card status in `properties`. A test checks the required
  keys and that it is valid JSON.

### Step 27 · `step27-rag` (lesson 6, row 4) — owner Ran, after step 28

- **Behind a `--rag` flag that is off by default.** Without the flag every message to the models
  stays as it is, so the systems measured in the real runs do not change.
- Read the lesson 6 material the user gave first, and follow its pattern and names. If it uses a library
  that is not installed (a vector store, embeddings), ask the user before adding it.
- `knowledge/`: short notes **we write ourselves** for CWE-78, CWE-89, CWE-798 and the
  Bandit rules we see: the weakness, the accepted fix, and the source URL (OWASP Cheat
  Sheets, cwe.mitre.org). No copied text.
- The application (not the model) retrieves by CWE and rule name and attaches the notes as
  DATA to pen_tester and developer. It is **not** a new agent tool, so the approved tools
  table does not change.
- The card lists which notes were used. Tests: retrieval returns the right note; the notes
  reach the prompt wrapped as DATA; an unknown CWE gets no note and nothing breaks.
- Measure **after the presentation**: rerun the evaluation with and without `--rag` and add the
  result to `EVALUATION.md`.

### Presentation prep (Thursday 24.12) — Ran and Chen

- A demo that needs no network: scripted `review samples/login.py` (three `ready`),
  `apply`, the `interrupt` demo, and the eval table.
- Each student explains every part alone (the lecturer's milestone 1 feedback).
  Use the questions document and the milestone 2 map.

## 4. Steps after the presentation, before the final submission

One at a time, in this order; ask the user before starting each one.

### Step 29 · `step29-proof-levels` (optional, row 6)

- `full`, `partial`, `none` on every card as in `ARCHITECTURE.md` §7, 6f. Only `full` can be
  `ready`.

### Step 30 · `step30-docker` (optional, row 5, only if time remains)

- Behavior tests in a container with `--network none`, as in `ARCHITECTURE.md` §7, 6g.
  The subprocess path stays the default, so Colab keeps working without Docker.

### Step 31 · `step31-final`

- One notebook only: `git mv` to `colab/devsecops_final.ipynb` (Ran types it); cells for
  the eval table and the RAG demo; `REF` = the final tag.
- README, `ARCHITECTURE.md` (roadmap section shows only what is still not built),
  `CHANGES.md`, `ai_usage.md` (new rows from the Claude Code log, and Chen's tool if he used one),
  contribution table that is true for both students.
- Scan every submitted document: only work content, no grades, no side notes.
- Clean Colab "Run all"; the user creates the tag `v1.0` and submits.

## 5. Schedule

Ran builds every step; Chen is not assigned a step. The contribution table must say so.

| Day | Ran |
|---|---|
| Sun 20.12 | plan approved, step 21b (CI) |
| Mon 21.12 | step 22, step 23 |
| Tue 22.12 | step 24, step 25, real eval run 1 (it is also the quota probe); then steps 26b, 28, 27, with no model quota |
| Wed 23.12 | real eval run 2 from `step26-evaluation-report`, step 26 |
| Thu 24.12 | presentation prep, with Chen; spare day for a run that was stopped |
| Fri 25.12 | **presentation** |
| after the presentation | the evaluation with and without `--rag` |
| after the grade | merge the chain into `main` in order; then step 31 (29, 30 before it, if time) |

If time runs short, step 24 starts with fewer new samples (at least 10 cases in all) and the
rest are added after the presentation.

## 6. Rules for every step

1. The model chooses, the application enforces. A new rule goes in code with a test.
2. Never invent a result. Every number says whether it is a real-model or a scripted run.
3. Ideas from other projects only; no copied code or copied sample files.
4. Keep it simple: each student, Chen too, explains every line alone at the presentation.
5. No new dependency without the user's yes.
6. If the code and this plan disagree, stop and ask.
