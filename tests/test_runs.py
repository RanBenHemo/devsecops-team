"""M4: one review run is one conversation, with its own run_id, state and copies.

As in lesson 5: one compiled graph serves many threads (thread_id = run_id), and
nothing of one run appears in another. The application makes the run_id; the
model can never see or choose it.
"""

import ast
import inspect
import json
import os
import time

import pytest

import config
import state as state_module
from agents.developer import Developer
from agents.pen_tester import PenTester
from agents.tester import Tester
from deadline import Deadline
from main import main
from models.llm_pen_tester import LLMPenTesterModel
from models.scripted import ScriptedDeveloperModel, ScriptedPenTesterModel, ScriptedTesterModel
from orchestrator import Orchestrator, run_config
from state import RUN_ID, ReviewState, new_run_id
from tools import workspace
from tools.contracts import CONTRACTS, validate_input
from tools.registry import execute
from tools.workspace import copy_folder, create_copy, end_run, remove_stale_copies, start_run

RUN_A, RUN_B = "aaaa0001", "bbbb0002"
SQL = {"rule": "sql_concat", "line": 10}
GOOD_SQL_FIX = {"start_line": 9, "end_line": 10,
                "replacement": '    query = "SELECT * FROM users WHERE name = ?"\n'
                               "    return conn.execute(query, (username,)).fetchone()"}


@pytest.fixture(autouse=True)
def no_run_left_open():
    """A failing test must not leave a run open for the next test."""
    yield
    workspace._current_run["run_id"] = None


def team(keep_work=True):
    """One orchestrator (so one compiled graph) with scripted models that record everything they are given.

    seen gets one entry per agent run: {"agent", "inputs": [the state of each decide call, as JSON]}.
    """
    seen = []
    models = {"pen_tester": ScriptedPenTesterModel(), "developer": ScriptedDeveloperModel(),
              "tester": ScriptedTesterModel()}
    agents = {"pen_tester": PenTester(models["pen_tester"]), "developer": Developer(models["developer"]),
              "tester": Tester(models["tester"])}
    for name, agent in agents.items():
        real_run, real_decide = agent.run, agent.model.decide

        def run(agent_state, name=name, real_run=real_run):
            seen.append({"agent": name, "inputs": []})
            return real_run(agent_state)

        def decide(agent_state, real_decide=real_decide):
            seen[-1]["inputs"].append(json.loads(json.dumps(agent_state, default=str)))
            return real_decide(agent_state)

        agent.run, agent.model.decide = run, decide
    orchestrator = Orchestrator(agents["pen_tester"], agents["developer"], agents["tester"], Deadline(600), keep_work)
    return orchestrator, seen


def copy_ids(run_state):
    return {run["copy_id"] for run in run_state["runs"]["tester"]}


def folders(run_id):
    folder = config.WORK_DIR / run_id
    return {path.name for path in folder.iterdir()} if folder.is_dir() else set()


# ---------- 1. two threads on the same compiled graph ----------

def test_two_runs_on_one_compiled_graph_never_mix():
    orchestrator, seen = team()
    graph = orchestrator.graph

    orchestrator.review("samples/login.py", RUN_A)
    seen_a = list(seen)
    seen.clear()
    orchestrator.review("samples/injection.py", RUN_B)
    seen_b = list(seen)

    assert orchestrator.graph is graph  # the same compiled graph, the same agent and model objects
    state_a = graph.get_state(run_config(RUN_A)).values
    state_b = graph.get_state(run_config(RUN_B)).values
    assert graph.get_state(run_config("cccc0003")).values == {}  # a thread that never ran is empty

    # Each thread holds only its own run: its id, file, findings and cards.
    assert (state_a["run_id"], state_b["run_id"]) == (RUN_A, RUN_B)
    assert state_a["final_report"]["run_id"] == RUN_A and state_b["final_report"]["run_id"] == RUN_B
    assert {c["file"] for c in state_a["cards"]} == {"samples/login.py"}
    assert {c["file"] for c in state_b["cards"]} == {"samples/injection.py"}
    assert state_a["findings_report"]["file"] == "samples/login.py"
    assert state_b["findings_report"]["file"] == "samples/injection.py"

    # No copy, trace line or id of one run appears anywhere in the other.
    text_a, text_b = json.dumps(state_a, default=str), json.dumps(state_b, default=str)
    assert "login.py" not in text_b and RUN_A not in text_b
    assert "injection.py" not in text_a and RUN_B not in text_a
    # The copies of each run are in that run's own folder (kept here with keep_work). Run B's
    # only copy is its attack_before copy: the scripted developer skips the injection.py finding.
    assert copy_ids(state_a) and copy_ids(state_a) <= folders(RUN_A)
    assert copy_ids(state_b) <= folders(RUN_B) and folders(RUN_B)
    assert folders(RUN_A).isdisjoint(folders(RUN_B))
    assert not any(copy_id in text_b for copy_id in folders(RUN_A))

    # No history message of run A reached a model in run B.
    inputs_b = json.dumps([entry["inputs"] for entry in seen_b])
    assert seen_a and seen_b
    assert "login.py" not in inputs_b and not any(copy_id in inputs_b for copy_id in folders(RUN_A))


# ---------- 2. two runs on the same file ----------

def test_two_runs_on_the_same_file_have_their_own_ids_copies_and_reports(capsys):
    outputs = []
    for _ in range(2):
        main(["review", "samples/login.py", "--keep-work"])
        outputs.append(json.loads(capsys.readouterr().out))
    first, second = outputs

    assert RUN_ID.match(first["run_id"]) and RUN_ID.match(second["run_id"])
    assert first["run_id"] != second["run_id"]
    for output in outputs:
        files = output["report_files"]
        assert output["run_id"] in files["json"] and output["run_id"] in files["md"]
        saved = config.PROJECT_ROOT / files["json"]  # the tests' reports folder is absolute (conftest.py)
        assert json.loads(saved.read_text(encoding="utf-8"))["run_id"] == output["run_id"]
    assert first["report_files"]["json"] != second["report_files"]["json"]

    assert folders(first["run_id"]) and folders(second["run_id"])
    assert folders(first["run_id"]).isdisjoint(folders(second["run_id"]))


def test_without_keep_work_the_run_folder_is_removed(capsys):
    main(["review", "samples/login.py"])
    run_id = json.loads(capsys.readouterr().out)["run_id"]

    assert not (config.WORK_DIR / run_id).exists()
    assert workspace.current_run_id() is None


def test_every_review_trace_line_has_the_run_id(capsys):
    main(["review", "samples/login.py", "--trace"])
    captured = capsys.readouterr()
    run_id = json.loads(captured.out)["run_id"]

    live = [json.loads(line[len("[trace] "):]) for line in captured.err.splitlines() if line.startswith("[trace] ")]
    assert live and all(line["run_id"] == run_id for line in live)


# ---------- 3. a new run starts with an empty history ----------

def test_every_agent_run_starts_with_an_empty_history():
    orchestrator, seen = team(keep_work=False)

    orchestrator.review("samples/login.py", RUN_A)
    orchestrator.review("samples/login.py", RUN_B)  # the same agents, again

    assert {entry["agent"] for entry in seen} == {"pen_tester", "developer", "tester"}
    for entry in seen:
        first = entry["inputs"][0]
        assert first["actions"] == [] and first["observations"] == [], entry["agent"]


def test_the_request_count_starts_again_in_every_run():
    class Client:
        requests = 7

    model = LLMPenTesterModel(client=Client())
    model.start_run()

    assert model.request_count() == 0


def test_a_run_cannot_reach_the_copies_of_another_run():
    start_run(RUN_A)
    copy_id = create_copy("samples/login.py", SQL, GOOD_SQL_FIX)["copy_id"]
    end_run(keep_work=True)

    start_run(RUN_B)
    try:
        assert copy_folder(copy_id) is None
        result = execute("tester", {"kind": "tool", "name": "rescan", "args": {"copy_id": copy_id}},
                         config.PROJECT_ROOT)
    finally:
        end_run()

    assert result["ok"] is False and result["error"] == "unknown_copy"
    assert (config.WORK_DIR / RUN_A / copy_id).is_dir()  # still there, just out of reach


# ---------- 4. the model cannot choose the run id ----------

def test_run_id_is_in_no_model_facing_schema():
    for name, contract in CONTRACTS.items():
        assert "run_id" not in json.dumps(contract.input_schema), name


@pytest.mark.parametrize("name, args", [
    ("analyze_code", {"file_path": "samples/login.py"}),
    ("read_snippet", {"file_path": "samples/login.py", "line": 5}),
])
def test_a_run_id_from_the_model_is_refused(name, args):
    result = validate_input(name, {**args, "run_id": RUN_A}, config.PROJECT_ROOT)

    assert result["ok"] is False and result["error"] == "invalid_arguments"


def test_no_model_or_agent_mentions_the_run_id():
    """The prompts are built in models/, the agent states in agents/: neither ever holds a run id."""
    for folder in ("agents", "models"):
        for path in (config.PROJECT_ROOT / folder).glob("*.py"):
            assert "run_id" not in path.read_text(encoding="utf-8"), path.name


# ---------- the state schema and the run id ----------

def test_every_state_field_has_a_docstring():
    tree = ast.parse(inspect.getsource(state_module))
    body = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "ReviewState").body
    for index, node in enumerate(body):
        if isinstance(node, ast.AnnAssign):
            after = body[index + 1] if index + 1 < len(body) else None
            assert isinstance(after, ast.Expr) and isinstance(after.value, ast.Constant), node.target.id
    assert "run_id" in ReviewState.__annotations__


def test_new_run_ids_are_8_hex_characters_and_differ():
    ids = {new_run_id() for _ in range(50)}

    assert len(ids) == 50 and all(RUN_ID.match(run_id) for run_id in ids)


@pytest.mark.parametrize("bad", ["../x", "AAAA0001", "aaaa", 42, None])
def test_start_run_refuses_a_bad_run_id(bad):
    with pytest.raises(ValueError):
        start_run(bad)


def test_old_run_folders_are_removed_on_start():
    def make(name, age):
        folder = config.WORK_DIR / name
        folder.mkdir(parents=True)
        old = time.time() - age
        os.utime(folder, (old, old))

    make("0000aaaa", 2 * 3600)   # an old review run folder: removed
    make("0000bbbb", 60)         # a run that may still be going: kept
    make("notes", 2 * 3600)      # old, but not ours: kept

    assert remove_stale_copies() == ["0000aaaa"]
    assert sorted(p.name for p in config.WORK_DIR.iterdir()) == ["0000bbbb", "notes"]
