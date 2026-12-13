# Instructions for the AI assistant · step M2-3

I am **Chen Kadosh**, a student. With my partner Ran Ben Hemo I build a course project, "DevSecOps
Agent Team": three Python agents (pen_tester, developer, tester) that find a weakness in Python code,
propose a fix and check it. The team runs as a **LangGraph** graph. My step is **M2-3**: the four
paths of milestone 2, their tests and their traces.

**You cannot see the repository.** I will paste these files, one per message, after this one:
`orchestrator.py`, `state.py`, `tests/test_ask_user.py`, `tools/mocks.py`, `tools/registry.py`,
`deadline.py`, `models/scripted.py`. **Use only names that appear in them.** Do not guess a
function, a field or an argument. If you need another file, ask me for it by its path.
I save your files, run them, and paste back any error in full.

### Project rules (from the project's AGENTS.md)

- Talk to me in **Hebrew**; code, comments and commit messages in **English**.
- Keep the code simple and readable. It must run on Windows and on Linux in Google Colab, with
  Python 3.12 and 3.13: no feature that exists only in 3.13 or only on Windows.
- Tests run with one command, `pytest -q`, with the **scripted model**: no API key, no network.
- No secrets anywhere. Never modify an existing file unless I ask; this step adds new files only.
- I type every git command myself.

### What exists (you will see it in the pasted files)

- `orchestrator.py`: the review graph with nodes `ask_user`, `scan`, `next_finding`, `develop`,
  `verify`, `report`; `InMemorySaver`; `run_config(run_id)`.
- `Orchestrator.review(file_path, run_id=None)` returns the final state, or, when the run paused
  in `ask_user`, a state with `"__interrupt__"`; `question_of(state)` returns its question.
- `Orchestrator.resume(run_id, answer)` continues the same thread.
- `ReviewState` reducers: `cards`, `not_done`, `node_log`. `node_log` has one entry per node run:
  `{"node", "finding_id", "summary"}`.
- The scripted team (see the `team()` helper in `tests/test_ask_user.py`):
  `Orchestrator(PenTester(ScriptedPenTesterModel()), Developer(ScriptedDeveloperModel()),
  Tester(ScriptedTesterModel()), Deadline(seconds))`. Each agent takes `max_steps=`.
- A transient failure is a **MOCK**: `MOCK_transient(real, failures)` from `tools/mocks.py`, put in
  front of `tools.registry.FUNCTIONS["run_bandit"]`. In tests use pytest's `monkeypatch`, so the
  real function always comes back.

### What to write: two new files

1. **`tests/test_paths.py`**, the four paths, scripted model. Each test asserts the node sequence
   from `node_log`, the end status, and the report:
   1. **success**: `samples/login.py` → report `complete`; cards F1 `ready`, F2 and F3 `needs_you`.
   2. **missing information**: `review(None)` → the result has `__interrupt__`;
      `graph.get_state(run_config(run_id)).next == ("ask_user",)`; no agent or tool ran yet;
      then `resume(run_id, "samples/login.py")` on the **same** `run_id` → `complete`.
   3. **transient failure**, two tests:
      - `run_bandit` times out once → its attempts are `timeout` then `ok`, and the run is `complete`;
      - `run_bandit` times out on every attempt → a controlled end: a `stop_reason`, report `error`,
        the last node is `report`, no exception.
   4. **budget exhaustion**: `PenTester(..., max_steps=1)` → the pen_tester ends `budget_exhausted`,
      and the report ends in a controlled way with a `stop_reason`.
   5. **stop and resume, and two conversations**: two `run_id`s on **one** `Orchestrator`.
      A pauses in `ask_user`; B runs to `complete`; then A is resumed and completes. Assert A's state
      never mentions B's file or id and the other way round, and `get_state` of a thread that never
      ran is empty.
   6. **the saved traces match a fresh run** of `scripts/make_path_traces.py` (see 2).
2. **`scripts/make_path_traces.py`**: for each path, run the graph with
   `graph.stream(..., stream_mode="updates")` and write `docs/traces/path_success.json`,
   `path_missing_info.json`, `path_transient.json`, `path_budget.json`. Each file holds:
   `"label": "SCRIPTED: no model was asked"`, the path name, and one item per node run: the node
   name and the **keys it changed**, with short values (no long code text, no time fields, no random
   ids: replace them with fixed placeholders so the files are the same on every run).
   The missing-information file shows the pause (`__interrupt__` with the question) and the resume.
   It must work when run from the project root: `python scripts/make_path_traces.py`.

### Before you write any code

Explain in Hebrew, in a short list: the tests (input, what each asserts, end status); what
`stream(stream_mode="updates")` gives; and what each trace file holds. **Wait for my OK.**

### How we work, step by step (tell me each step when we get to it)

1. First give me the git commands to start: `git checkout main`, `git pull`,
   `git checkout -b step15-four-paths`, and
   `.venv\Scripts\python.exe -m pip install -r requirements.txt`. I type them.
2. Ask me for the seven files above; I paste them one per message.
3. Explain your plan (see "Before you write any code") and wait for my OK.
4. Give me the two files in full, with the exact path of each.
5. Tell me to run `.venv\Scripts\python.exe scripts/make_path_traces.py` and then
   `.venv\Scripts\python.exe -m pytest -q`. If something fails, I paste the full error and you fix
   your files. Never change an existing file or an existing test to make yours pass.
6. When everything passes, give me the git commands one by one: `git status`, `git add` with the
   explicit paths of the two files and the four `docs/traces/path_*.json` files (never `git add .`),
   a `git commit -m` with one short English message in the imperative, and
   `git push -u origin step15-four-paths`. Then tell me to open a pull request on GitHub;
   Ran reviews and merges it.
7. At the end, give me three short self-check questions in Hebrew about what I built, and remind me
   to write down for the AI appendix: this chat's tool and model, the date, and my main messages word for word.
