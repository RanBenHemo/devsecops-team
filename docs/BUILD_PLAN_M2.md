# BUILD_PLAN_M2.md — milestone 2, instructions for Claude Code

Ran Ben Hemo, Chen Kadosh · written 11.12.2026 · due **Wednesday 16.12.2026, end of day**

Read `AGENTS.md` first; every rule there still holds (branch per step, tests before every
commit, learning mode, no secrets, Hebrew docs, Colab on Linux with Python 3.12 and 3.13).
Milestone 1 was submitted as tag `milestone-1` (commit `44fd8b1`) and got 100.
**Do not move or delete the tag `milestone-1`.**

## 1. What milestone 2 grades (from the lecturer's sheet)

"The agent works as an orchestrated process: the same logic of milestone 1 and lesson 4,
converted to a LangGraph graph, with conditional paths, a step budget, stop and resume."

| # | Component | Exactly what is required | Points |
|---|---|---|---|
| 1 | Updated repo | README with install/run and the Colab link; exact versions; no secrets | in 10 |
| 2 | LangGraph graph | `StateGraph` with a `TypedDict` State and **reducers where accumulation is needed**; nodes by role, not one giant node; conditional edges; **a model–tools loop**; a step budget and end conditions; the graph drawn (Mermaid or image) in the docs; every approved tool is used | 25 + 20 |
| 3 | Four proven paths | success; **missing information: the agent stops with `interrupt`, asks, and continues after the input**; transient failure (retry then success, or a controlled end); step-budget exhaustion (lesson 4). **An automated test for each path** | 20 |
| 4 | Traces and saved state | for each path: the node sequence and the state changes (`stream` output or a log); a checkpointer demo with `thread_id`: a run that stopped and resumed, and two separate conversations | 15 |
| 5 | Comparison to lesson 4 | a short paragraph: what changed in the conversion, what got simpler, what got harder | in 10 |
| 6 | Progress report | one page: done vs the approved spec; what is left for lessons 6–9; risks; the updated success metric; what changed after the milestone 1 feedback; a tool table (implemented / mocked / missing); a contribution table | 10 |
| 7 | AI appendix | tool and model, date, purpose, key prompts, parts used, fixes and checks | in 10 |

Environment rules from the sheet: code in `.py` files, never in notebook cells; **exactly one
`.ipynb`** in the repo with an Open in Colab link; the notebook clones, installs, runs the
tests and runs the graph **showing the traces**; it runs end to end in a clean Colab with the
scripted model and no key, and with the real model when keys are in Colab Secrets.
**The four paths run with the mock model, no key, in one `pytest` command.**
Lesson 5 FAQ: the lesson 4 implementation may stay in the repo in a separate folder, as a comparison.

Milestone 1 feedback: "In the contribution table Chen appears only with a small change and
the submission approval. Both of you will have to explain all the code." → Chen owns M2-3.

## 2. What exists today (main, 44fd8b1) and the gap

| Exists | Missing |
|---|---|
| `orchestrator.py`: `StateGraph(ReviewState)`, nodes scan / next_finding / develop / verify / report, conditional edges with labelled maps, `InMemorySaver`, `thread_id = run_id`, `recursion_limit` | **No reducers**: nodes build lists by hand (`state["cards"] + [card]`) |
| The agent loop in `agents/base_agent.py`: the lesson 4 state machine as a `while` loop, with five statuses, budget, retries, `loop_detected` | **The model–tools loop is not in the graph** |
| `clarify` status in the agents | **No `interrupt`**: a `clarify` ends the run |
| Transient failure (`--simulate-transient`), budget (`max_steps`), two runs never mix (`tests/test_runs.py`) | **No `stream` traces per path**, no stop-and-resume demo |
| `docs/graph.png`, `draw_mermaid()` | Mermaid text of the **new** graph in the docs |

## 3. Steps

Each step: its own branch from an up-to-date `main`, the tests pass, `docs/ARCHITECTURE.md`
(Hebrew) updated, then stop and give Ran (or Chen) the files, a commit message and the git commands.
**All 595 existing tests must keep passing in every step.** If one must change, say which and why
before changing it.

### M2-1 · `step13-agent-subgraph` — owner Ran (the heart of component 2)

Convert the agent loop of `BaseAgent` into a LangGraph subgraph, as lesson 5 ports lesson 4.

- New file `agents/agent_graph.py`. `AgentState(TypedDict)` with reducers on the lists that grow:
  `trace`, `actions`, `observations`, `done_calls` as `Annotated[list, operator.add]`;
  plain fields for `steps_used`, `max_steps`, `action`, `status`, `result`.
- Nodes, one job each:
  - `decide`: budget and deadline check, then `model.decide(state)` (the model chooses).
  - `execute`: repeat check, then `tools.registry.execute` with the retries (the application enforces);
    every attempt costs one step, exactly as now.
  - terminal nodes `finish`, `ask_human` (clarify), `invalid`, `stop_loop`, `stop_budget`.
- Conditional edges with **route maps** (a dict per source node, like `AFTER_EXECUTE` in lesson 5);
  the labels appear on the drawn graph.
- The model–tools loop: `decide → execute → decide` until a terminal node.
- `BaseAgent.run()` keeps its signature and return value (`status`, `result`, `trace`) and now
  invokes the compiled subgraph. `recursion_limit` is derived from `max_steps`.
- Keep the old `while` loop, unchanged, in `lesson4_loop/base_agent_loop.py` with a README line,
  as the comparison the sheet allows. It is not used by the application.
- New test `tests/test_agent_graph.py`:
  - **equivalence**: for the scripted runs of `samples/login.py`, `samples/injection.py` and
    `samples/context_far.py`, the subgraph and the old loop give the same status, result and trace
    (except timing fields);
  - each of the five statuses is reached through its terminal node;
  - a failed attempt costs a step (`allowed = min(MAX_ATTEMPTS, max_steps - used + 1)`).
- `docs/ARCHITECTURE.md`: the subgraph's Mermaid (drawn by LangGraph) and a table node → job.

### M2-2 · `step14-graph-reducers-interrupt` — owner Ran (components 2 and 3)

- `ReviewState`: reducers where lists accumulate: `cards`, `not_done`, and a new `node_log`
  (`Annotated[list, operator.add]`): one entry per node run `{node, finding_id, summary}` —
  this is the readable trace of the graph. Nodes return **only the new items**
  (`{"cards": [card]}`). Watch the lesson 5 trap: the start input also passes through the reducer.
- **Missing information → `interrupt`**: a node `ask_user` with
  `answer = interrupt({"question": ..., "run_id": ...})`, **with no side effect before the
  `interrupt` line** (lesson 5, section 14: the node runs again from the start after resume).
  It runs when the review has no usable file: no `file_path`, a path that is not found, or not
  a `.py` file. The answer becomes `file_path`, and the graph goes back to `scan`.
  The orchestrator gets `resume(run_id, answer)` = `graph.invoke(Command(resume=answer), run_config(run_id))`.
  An empty answer ends the run in a controlled way (`stop_reason`), never a crash.
- `main.py review` with no file (or a bad one): when stdin is a terminal it prints the question and
  reads the answer; otherwise it prints the question and the `run_id`, and exits with code 4.
  `main.py resume <run_id> <answer>` is **not** needed: the checkpointer is in memory.
- The graph budget and end conditions stay as they are (agent `max_steps`, run deadline,
  `recursion_limit`); list them in one place in `docs/ARCHITECTURE.md`.
- A test that the Mermaid in `docs/ARCHITECTURE.md` equals `draw_mermaid()` of the graph
  (like `test_graph_matches_the_lesson4_table` in lesson 5).

### M2-3 · `step15-four-paths` — owner **Chen** (components 3 and 4), after M2-2 is merged

- `tests/test_paths.py`, scripted model, no key, no network:
  1. **success**: `samples/login.py` → report `complete`, cards F1 ready, F2 and F3 needs_you.
  2. **missing information**: start with no file → the result has `__interrupt__`;
     `graph.get_state(cfg).next == ("ask_user",)`; no tool ran yet; then
     `Command(resume="samples/login.py")` on the **same** `thread_id` → `complete`.
  3. **transient failure**: `run_bandit` times out once → `1: timeout | 2: ok`, the run completes;
     and times out on every attempt → a controlled end with a `stop_reason`, report `error`.
  4. **budget exhaustion**: a small `max_steps` → `budget_exhausted`, a controlled report.
- Stop and resume + two conversations: two `thread_id`s, one paused at `ask_user` while the other
  runs to the end; resume the first; their states never mix.
- `scripts/make_path_traces.py` writes `docs/traces/path_success.json`, `path_missing_info.json`,
  `path_transient.json`, `path_budget.json` from `graph.stream(..., stream_mode="updates")`:
  for every node, its name and the keys it changed. A test checks the saved files match a fresh run.

### M2-4 · `step16-milestone2-notebook` — owner Ran

- `git mv colab/devsecops_milestone1.ipynb colab/devsecops_milestone2.ipynb` (Ran types it; the
  old notebook stays in tag `milestone-1`). Cells: clone with `REF = "milestone-2"`, install, tests,
  draw the graph and the agent subgraph, the four paths with their `stream` traces, stop and resume,
  two conversations, the optional real-model demo (all three keys, as now). Hebrew markdown in
  `<div dir="rtl">`. README: Colab link and a requirements map for milestone 2.

### M2-5 · `step17-milestone2-docs` — Ran, with Chen's rows

- `docs/milestone2.md`, one page: progress report (all items of component 6), the lesson 4
  comparison paragraph (component 5), the graph Mermaid or a link to it, and the contribution
  table as it really happened. Both names on top. Hebrew, with the RTL rules of milestone 1.
- `docs/ai_usage.md`: new rows, exact quotes from the Claude Code log only.

### M2-6 · submit — Ran and Chen

Clean Colab "Run all" from the README button; tag `milestone-2` on the merge commit in `main`;
submit the repo link and the commit id.

## 4. Schedule

| Day | Who | What |
|---|---|---|
| Fri 11.12 – Sat 12.12 | Ran | M2-1 |
| Sun 13.12 | Ran | M2-2 |
| Mon 14.12 | Chen | M2-3 |
| Tue 15.12 | Ran, Chen | M2-4, M2-5 |
| Wed 16.12 | both | M2-6, submit |
