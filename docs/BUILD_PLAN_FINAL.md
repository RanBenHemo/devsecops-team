# BUILD_PLAN_FINAL.md — what is left until the final submission, instructions for Claude Code

Ran Ben Hemo, Chen Kadosh · version 5, 25.12.2026 · replaces the version of 20.12.2026
Presentation: **Friday 1.1.2027, 09:35–09:47** (lesson 11), be in class and ready from 08:30 ·
slides and notebook link uploaded **24 hours before** · final submission: **20.1.2027** (the
lecturer's sheet says two weeks after lesson 12, 8.1.2027, on a date published on the course site: check it there)

Read `AGENTS.md` first; every rule there still holds (branch per step, tests before every commit,
learning mode, no secrets, Hebrew docs, Linux and Colab with Python 3.12 and 3.13,
`docs/ARCHITECTURE.md` updated in every step).
**Never move or delete the tags `milestone-1` (`44fd8b1`) and `milestone-2` (`db6108e`).**

## 1. Where the repo stands (checked on GitHub, 25.12.2026)

- Steps 21b to 26b are in `main` (PR #44): CI, scripted fixes, a real model for the single agent, 13
  evaluation cases, the evaluation runner, Groq pacing, resume. 782 tests pass; the CI is green on
  Python 3.12 and 3.13.
- `step26c-evaluation-doc`: the result files of the real runs, and this plan. To be merged now.
- `step28-sarif`: a backup of the SARIF work inside `reports.py`. **Not to be merged**; step 33 moves
  the idea into `extras/`.

### Merging rules

- Every new step branches from an up-to-date `main`, and its PR goes to `main`. Merge with "Create a
  merge commit", never "Squash" or "Rebase": the result files name commits.
- The user merges, after the CI is green. Claude Code never merges, and deletes no branch without a yes.

### Still missing from the user

- The lecturer's feedback on milestone 2. When it arrives, every comment gets a row here and a step.

## 2. What is left, in order

**The demo runs from the latest version in the repo, and each student is asked about its code and must
be able to change it (30 of the 100 points, graded per student). So before the presentation only one
change enters the core: the first rule of step 32, decided by the user on 25.12 after the real runs
showed one repeated failure. Nothing else.** The lecturer then gives feedback and a list of
completions; the bigger steps wait for it.

### Before the presentation

| Day | What |
|---|---|
| Thu 24.12 – Fri 25.12 | done: PR #44 merged, team runs 2 and 3, single agent run 1 |
| Fri 25.12 | merge `step26c-evaluation-doc` (results and this plan); step 32, first rule; one real check |
| Sat 26.12 | after the fix: one team run, single agent first part (`--max-solo-requests 55`) |
| Sun 27.12 | after the fix: single agent, the rest; `docs/EVALUATION.md` (section 3) |
| Mon 28.12 | step 34: the presentation notebook (section 5); at most 6 slides; step 33: `extras/` (section 4) |
| Tue 29.12 | both students learn the core and the lecturer's sample questions |
| Wed 30.12 | **code freeze**; tag `presentation`; clean Colab "Run all" without keys; upload the slides and the link |
| Thu 31.12 | rehearsal with a timer; spare day. Upload deadline: 08:30 |
| Fri 1.1.2027 | **presentation** |

### After the presentation

| Dates | Step | Must / optional |
|---|---|---|
| Sat 2.1 – Sun 3.1 | the lecturer's list of completions: write it down, decide what each one needs | must, first |
| Sun 3.1 – Thu 7.1 | the completions; step 32, the rest: held-out cases, the second rule, their runs | must |
| Fri 8.1 | lesson 12, attendance is required | — |
| Fri 8.1 – Wed 13.1 | step 27: RAG (lesson 6), and one team run with it | must |
| Thu 14.1 – Fri 15.1 | step 29 proof levels, step 30 Docker | optional, only if all the rest is done |
| Sat 16.1 | code freeze | |
| Sun 17.1 – Tue 19.1 | step 31: documents, notebook, clean Colab, tag `v1.0` | must |
| Wed 20.1 | submission | must |

If the completions take longer, the optional steps go first, then RAG gets smaller. The final documents
are never shortened.

**Decided not to build:** pip-audit, Semgrep, `suspected` findings, the audit mode, native tool
calling. The scope is already the largest in the course. They stay in `ARCHITECTURE.md` §7 as ideas
that were not built. Material from lessons 7–9 can add a step: stop and ask the user first.

## 3. Step 26 — finish the measurement

**The runs before the fix are finished (25.12.2026). They stay as they are, whatever comes later.**

| Run | File `eval/results-llm-...` | Matched | TP / FN / FP | What failed |
|---|---|---|---|---|
| team 1 | `team-20261222-172553` | 11/13 | 11 / 2 / 0 | Gemini timeout (1), the pen_tester asked for a tool result (1) |
| team 2 | `team-20261224-212209` | 6/13 | 11 / 2 / 0 | tester model gone, 404 (5), the pen_tester asked (2) |
| team 3, another tester model | `team-20261225-001814` | 11/13 | 11 / 2 / 0 | the pen_tester asked (2) |
| single agent 1 | `single-20261222-230531` | 11/13 | 13 / 0 / 0 | read the two causes from the file |

Runs 1 and 2 used `nvidia/nemotron-3-ultra-550b-a55b:free` as the tester. It answers 404 since 24.12,
so from run 3 on `.env` has `OPENROUTER_MODEL=nvidia/nemotron-3.5-lightning:free`. Make it the default in
`models/llm_adapter.py` in step 32 (README, `ARCHITECTURE.md`, `CHANGES.md`, `.env.example` too).

So far the team shows **no advantage in quality** over the single agent. Say this plainly in
`EVALUATION.md`. The decision (keep three agents or reduce to one, as the proposal promised) is the
user's, after the runs that follow the fix.

### Rules for real runs (the user runs them; keys only in `.env`)

Free limits per day, from 02:00 Israel time: OpenRouter about 50 requests; Groq `gpt-oss-120b` 100
requests and 200K tokens. A 429 stops the run as `INCOMPLETE`; the single agent goes on with `--resume`.

- One command at a time: two `--model llm` commands do not know about each other.
- While a run is going, no file is edited and no branch is switched in the folder it runs from.
  To build during a run, the user can keep a second folder for the runs (once, in PowerShell):
  `git worktree add ..\devsecops-eval <branch> --detach`, then
  `Copy-Item .env ..\devsecops-eval\.env` and `cd ..\devsecops-eval`. There Python is
  `..\devsecops-team\.venv\Scripts\python.exe`. The result files are written in that folder, so
  copy them back to `devsecops-team\eval\`, and copy an unfinished file there before `--resume`.
- Commit a single-agent result file only when its `state` is `COMPLETE`.
- A run that is not complete has no success metric.

### `docs/EVALUATION.md` (Hebrew), branch `step26d-evaluation-report`, after the fix is merged

Written only from `eval/results-*.json`:

1. The question and the metric: at least 12 of 13 cases in **every** real run, fixed before run 1.
2. A table with one row per run: matched, TP, FN, TN, FP, TPR, FPR, score, ready cards, requests,
   time, target met or not. Real and scripted runs in separate tables. Never only the best run.
3. Every case that did not match, with its cause: judgment of a model, or infrastructure. In the three
   team runs the pen_tester asked the human for a tool result in 5 of 39 scans; the runs before and
   after the fix stand in separate tables.
4. Team against single agent: correctness, requests, time, what stopped each one. Say that the
   single agent had 1,800 seconds and the team 600, and why.
5. The answer to "why 3 agents and not 1", from the numbers. If the team shows no advantage, say so
   plainly and tell the user: the proposal promised to reduce to one agent in that case.
6. Limits: 13 cases we wrote ourselves; only two cases test whether a model can dismiss a finding;
   few runs; free models.

Also in this branch:
- `README.md`: the example `--model llm --team both` cannot finish on Groq's free plan (about 156
  requests, and the limit is 100 a day). Show the team and the single agent as separate commands.
- `ARCHITECTURE.md` §7: remove "real comparison" from the roadmap once it exists.

## 4. Step 33 · `step33-extras` — keep the ideas from GitHub apart from the core

The user wants a clear line: the core that both students explain line by line, and extensions whose
idea came from other projects.

- **Core:** `agents/`, `tools/`, `models/`, `orchestrator.py`, `state.py`, `solo_flow.py`, `reports.py`,
  `main.py`, `config.py`, `deadline.py`, `trace_file.py`.
- **Extensions:** `eval/`, `.github/workflows/tests.yml`, and a new folder `extras/`.
- `eval/` stays where it is: it is already a separate folder, and nothing in the core imports it.
  Moving it would only change paths in the middle of the measurement.
- **SARIF goes into `extras/sarif.py`, not into `reports.py`.** It is its own command that reads a
  finished `reports/*.json` and writes a `.sarif` file next to it:
  `python extras/sarif.py reports/<name>.json`. The rest of the approved plan stays: SARIF 2.1.0, one
  result per finding, `false_positive` as `suppressions` with the reason, a failed or stopped review
  is marked so. If the branch `step28-sarif` already changed `reports.py`, show the user what is
  there, and move it.
- `extras/README.md` (Hebrew), one table: the idea, the project it came from with a link, what we
  wrote, and where it is. Sources: OWASP Benchmark (expected results, TPR − FPR), SecurityEval (one
  weakness per file, by CWE), the SARIF standard, GitHub Actions.
- **Say only what is true:** the *ideas* came from these projects; the code is not copied from them, it
  was written for this project with Claude Code. Never write that the code is "from GitHub".
- A test that no core file imports `eval` or `extras`.
- `ARCHITECTURE.md` §2 and §3: mark every file as core or extension.

## 5. Step 34 · `step34-presentation` — the notebook for the presentation

From the lecturer's sheet for lessons 11–12: 8 minutes of presentation and demo, then 4 minutes of
questions. A live demo of a success and of missing information or a failure is 40 of the 100 points.
What was not shown within 8 minutes gets no points.

- `git mv colab/devsecops_milestone2.ipynb colab/devsecops_final.ipynb` (the user types it). Exactly
  one notebook. `REF = "presentation"`. The old name is also in `README.md` (4 places),
  `ARCHITECTURE.md` §3, the docstring of `scripts/milestone2_demo.py`, and `AGENTS.md` still names the
  milestone 1 notebook. The README maps of milestones 1 and 2 say that their notebooks are in the tags.
- The notebook must show: the commit that runs, the number of tests that passed, the graph, and a
  readable summary of each path. No long raw JSON, and no subprocess output that is not captured.
- **Cells to prepare before class:** clone, install, tests (several minutes), graphs.
  **Cells to run live:** `review_demo` (success, 3 `ready` cards) and `ask_user_demo` (`interrupt`,
  then resume). Each took about 3 seconds in our check. The input is already in the cell.
- `paths_demo()`: the transient path looks exactly like the success path today, because the retry is
  inside `scan`. Print the attempts of `run_bandit` (`1: timeout`, `2: ok`), so it can be seen.
  The saved trace already has them (`"attempts": ["timeout", "ok"]`).
- A cell with the evaluation table from the saved `eval/results-llm-*.json`: team and single agent, one
  row per run, target met or not. It sends no request.
- The real-model cell stays optional and is skipped without keys. The live demo uses the scripted model.
- A copy of the notebook with the outputs of a good run, kept outside the repo as a backup.
- `ai_usage.md`: the missing rows for steps 21b to 34, so both students can open it when they are asked
  which part AI suggested.
- Checklist for the day: charged laptop and screen adapter, large font, the Secrets panel closed, three
  tabs open (slides, notebook, GitHub), the cells before the demo already run, no typing during the demo.

### The 8 minutes

| Part | Time | Who | What |
|---|---|---|---|
| Problem and user | 1 | Ran | who the user is, the problem, why an agent and not ordinary software, the success metric |
| Architecture | 2 | Ran | the graph, conditional edges, tools with their input and output contracts, what State keeps |
| Demo: success | 1.5 | Ran | `review_demo` |
| Demo: missing information | 1.5 | Chen | `ask_user_demo`; he built the four paths (PR #33) |
| Tests and results | 1 | Chen | number of tests, the evaluation, target met or not |
| Limits and AI use | 1 | Chen | what does not work yet, how AI output was checked |

The split is a proposal; the user confirms it.

### What both students must be able to show in the code

| The lecturer's sample question | Where |
|---|---|
| The conditional edge that stops on the step limit | `agents/agent_graph.py`: `decide`, `NO_STEPS`, `AFTER_DECIDE` → `stop_budget` |
| State at `interrupt` and on resume | `orchestrator.py`: `ask_user`, `resume`; `InMemorySaver`, `thread_id` |
| Why one tool failure is retried and another is not | `tools/errors.py` (`retryable`), `tools/registry.py` (`call_tool`) |
| How to add a tool, which files change | `tools/<new>.py`, `tools/errors.py`, `tools/contracts.py`, `tools/registry.py` (`FUNCTIONS`), the agent's prompt and scripted model, `tests/tools/`, `docs/TOOLS.md` |
| A real model returns invalid output | `models/llm_common.py` (`parse_action`) → `invalid_action` |
| Which part did you write, and which did AI suggest | `docs/ai_usage.md`; answer truthfully |

They are also asked to change code. Each student practises alone, on a branch that is thrown away:
1. Change an agent's step limit in `config.py`, and show which test and which path react.
2. Make one error code in `tools/errors.py` retryable, and explain what happens to the budget.
3. Add a small read-only tool with a contract, an allowed agent and a test.
4. Add a field to `ReviewState`, say whether it needs a reducer, and why.

## 6. Step 32 · `step32-robustness`

### Now, before the presentation: a question the application does not pass on

Cause: in 5 of 39 real scans the pen_tester ended the review with `clarify` ("Please provide the
Bandit scan results") instead of calling the tool. The prompt already forbids it, so the fix is an
**application rule, not a prompt change**. No prompt changes in this step.

- `BaseAgent.check_clarify(action, state)` returns None by default, next to `check_final`.
- `PenTester.check_clarify`: when a file was given, a required tool has not run on it yet, and no
  question was refused before in this run, it returns the reason, which names the missing tool.
  With no file nothing changes (P2). When both tools ran, nothing changes.
- `SoloAgent.check_clarify` picks the role by phase, like `check_final`, so only `scan` is affected.
- `decide` in `agents/agent_graph.py`: a refused question becomes an observation
  (`{"ok": false, "error": "question_refused", "message": ...}`), is written to the trace with the
  decision `rejected: question_refused`, costs its step, and goes back to `decide` through a new label
  in `AFTER_DECIDE`. A second question ends the run as `clarify`, as today.
- The budget holds: pen_tester has 4 steps, two tools, one final, and one refused question.
- Tests: refused after no tool and after one tool, then `final`; the second question → `clarify`; both
  tools ran → `clarify`; no file → `clarify`; the same for the single agent, and its `fix` and
  `verify` phases unchanged; the trace line; the budget; the equivalence with the lesson 4 loop still
  holds for the scripted runs. In a trial of this rule on `main` the only existing test that failed
  was `test_the_docs_have_the_mermaid_of_the_subgraph`, because the diagram gets a new arrow.
- `ARCHITECTURE.md` §1ו, §5, §6 and `CHANGES.md`, with the reason and the numbers.
- A scripted trial does not prove that the real model then calls the tool. Check it with one real
  `main.py review samples/two_findings.py --model llm`, which is not counted as an evaluation.
- Then one team run and one single-agent run, labelled **"after the fix"**, in their own table.

### After the presentation

1. **Held-out cases, before any further change:** `eval/cases_heldout.json`, 5 new cases in new sample
   files (SQL, secret, shell; at least one `false_positive` and one clean file), checked with both
   scanners like in step 24, with behavior tests where a `ready` card is expected. They run with
   `--cases eval/cases_heldout.json`, are reported separately, and are never used to tune anything.
2. **One finding whose model does not answer.** Today a `timeout` in `develop` or `verify` stops the
   whole review, and the other findings are never tried. New rule: that finding goes to `not_done`
   with its reason, and the review goes on. A second failure in the same review stops it. `401`, `403`,
   `404` and `429` stop at once, as today. The report stays `partial`.
3. In `eval/run_eval.py`: a `404` stops the run as `INCOMPLETE`, like a `429`, for runs from then on.

## 7. Step 27 · `step27-rag` — lesson 6

- Read `.work/lesson6/` first. In a short Hebrew list: the pattern of the lesson, its names, its
  libraries. Ask before adding any dependency. The lesson 7 code: only say what it covers.
- Behind `--rag`, **off by default**. A test proves that without the flag every message to every
  model is identical, character for character (`tests/team_messages.json` already does this
  for the team; add the same for the single agent).
- `knowledge/`: short notes we write ourselves for CWE-89, CWE-78, CWE-798 and the Bandit rules in
  the samples: the weakness, how to tell that it is safe, the accepted fix, and the source URL
  (OWASP Cheat Sheets, cwe.mitre.org). No copied text.
- The application retrieves; the model does not choose. It is not a new agent tool, so the approved
  tools table does not change. Notes reach the pen_tester and the developer (and the same phases of
  the single agent) wrapped as DATA.
- The card and the report say which notes were used, with their source.
- Tests: the right note for every rule; an unknown rule gets no note and nothing breaks; a note that
  contains an instruction stays DATA; the size of the added text is limited (Groq: 8K tokens a minute).
- Measure retrieval by itself (does the right note come first, for every rule), and one team run with
  `--rag` against the "after the fix" run without it. Add both to `EVALUATION.md`, also if RAG does not help.

## 8. Step 29 · `step29-proof-levels` (optional)

`proof_level` on every card and in SARIF: `full` (attack failed before and passed after, `rescan`
closed, works passed), `partial` (some evidence is missing), `none`. Only `full` can be `ready`.
The application already refuses an approve without this evidence, so it is a clearer label and a
test, not a new decision.

## 9. Step 30 · `step30-docker` (optional)

Only if everything else is done. Behavior tests in a container with `--network none`; the subprocess
stays the default, so Colab keeps working without Docker.

## 10. Step 31 · `step31-final`

- **Notebook:** exactly one, `colab/devsecops_final.ipynb` from step 34. `REF` = the final
  tag. New cells: the scripted evaluation and RAG retrieval.
- **Test report**, `docs/TEST_REPORT.md` (Hebrew, short; required and missing today): the date, the
  commit, the command, the number of tests that passed on Windows, Linux (CI, 3.12 and 3.13) and Colab,
  what each group of tests checks, a test for each of the four paths, the evaluation results with a
  link to `EVALUATION.md`, and what is not tested. Only from real output.
- **Changes after the feedback:** a list of every comment from the presentation and what was done about
  it (required in the final submission), in `CHANGES.md`.
- The lecturer requires: code, run instructions, a test report, documentation, the AI appendix, and
  that list of changes. **README:** a map from each of them to its file.
- **`ai_usage.md`:** rows for the steps after the presentation: exact quotes from the Claude Code log
  only, and one line per claude.ai use.
- **`CHANGES.md`:** #32 still says that the single agent has only a scripted model; point it to #35.
- **`ARCHITECTURE.md`:** every table and diagram matches the code; §7 lists only what was not built.
- **Only work content** in submitted documents. The three `BUILD_PLAN*.md` files have scheduling and
  personal notes, and the user planned to remove them at the end: ask him, he runs `git rm`, and then fix
  the links to them in `README.md`, `ARCHITECTURE.md` and `CHANGES.md`.
- No new contribution table: the final submission does not ask for one. `milestone1.md` and
  `milestone2.md` stay as submitted.
- **Checks:** the full suite on Windows, the CI on Linux, a key search over the whole history, and
  "Run all" in a clean Colab from the final tag, once without keys and once with the three keys.
- The user creates the tag `v1.0`, opens the notebook from the tag, and submits.

## 11. Rules for every step

1. The model chooses, the application enforces. A new rule goes in code with a test.
2. Never invent a result. Every number says whether it is a real-model or a scripted run.
3. No tuning on the evaluation cases. A fix after a run gets its own label and its own runs.
4. Ideas from other projects only; no copied code or samples.
5. Keep it simple. Core: both students explain every line alone. Extensions: the idea, how to run it,
   and the result.
6. No new dependency without the user's yes.
7. If the code and this plan disagree, stop and ask.
