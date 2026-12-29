"""The team run (main.py review) as a LangGraph graph. Only this file and
agents/agent_graph.py (each agent's own loop, run inside the nodes) import LangGraph.

LangGraph in four words:
- State: one dict that the whole run shares (ReviewState). Every node reads it
  and returns only the keys it changes.
- Node:  one step of the run, a plain function (scan, next_finding, develop,
  verify, report). Each node calls at most one agent.
- Edge:  "after this node, go to that node" (START -> scan, report -> END).
- Conditional edge: a small function that looks at the state and returns the
  name of the next node, for example retry -> develop, approve -> next_finding.

The agents do not know about the graph. The graph only decides the order;
every rule is still enforced by the agents and the application.

A finding that only Bandit reported has no attack test, so it can never be
proven fixed: it gets one attempt (no retry), and its card is always needs_you.

Runs (lesson 5): one review run is one conversation, with its own run_id. The
graph is compiled once with a checkpointer (InMemorySaver), and every invoke
passes thread_id = run_id, so LangGraph keeps each run's state apart and
graph.get_state(run_config(run_id)) reads one run. The model never sees or
chooses the run_id.

Missing information (lesson 5): when the run has no usable file, the graph stops
in ask_user with interrupt() and waits for the human's answer. review() then
returns a state with "__interrupt__", and resume(run_id, answer) continues the
same run (the same thread_id) from ask_user. The checkpointer is in memory, so
this works only inside the same process.
"""

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

import config
import reports
from agents.base_agent import ended_in
from state import ReviewState, new_run_id
from tools.findings import only_bandit
from tools.knowledge import find_notes
from tools.registry import call_tool
from tools.workspace import create_original_copy, end_run, remove_copy, resolve_in_project, start_run

MAX_ATTEMPTS = 3
BANDIT_ONLY_ATTEMPTS = 1  # no attack test can prove the fix, so a retry would not prove more
# LangGraph stops a graph after this many node runs; 3 findings x 3 attempts need about 25.
RECURSION_LIMIT = 100
DEADLINE_REASON = "run deadline passed"


def run_config(run_id):
    """The LangGraph config of one run: its thread is the run_id."""
    return {"configurable": {"thread_id": run_id}, "recursion_limit": RECURSION_LIMIT}


class Orchestrator:
    def __init__(self, pen_tester, developer, tester, deadline, keep_work=False, on_event=None, rag=False):
        self.pen_tester, self.developer, self.tester = pen_tester, developer, tester
        self.deadline = deadline
        self.keep_work = keep_work
        # Called with a small dict each time a node starts (main.py prints it with --trace).
        self.on_event = on_event
        # True: the application gives the pen_tester and the developer notes from knowledge/ (main.py review --rag).
        self.rag = rag
        self.graph = self.build_graph()

    def build_graph(self):
        graph = StateGraph(ReviewState)
        # logged() adds each node run's entry to node_log, the readable trace of the graph.
        for name, node in (("ask_user", self.ask_user), ("scan", self.scan), ("next_finding", self.next_finding),
                           ("develop", self.develop), ("verify", self.verify), ("report", self.report)):
            graph.add_node(name, self.logged(name, node))

        # Each conditional edge returns a label; the dict maps the label to the next node.
        # The labels also appear on the arrows of the drawn graph.
        graph.add_conditional_edges(START, self.check_file, {
            "usable file": "scan", "no usable file": "ask_user"})
        graph.add_conditional_edges("ask_user", self.after_ask_user, {
            "usable file": "scan", "not usable: ask again": "ask_user",
            "no answer, or no questions left": "report"})
        graph.add_conditional_edges("scan", self.after_scan, {
            "real findings": "next_finding", "none or error": "report"})
        graph.add_conditional_edges("next_finding", self.after_next_finding, {
            "a finding": "develop", "none left or deadline": "report"})
        graph.add_conditional_edges("develop", self.after_develop, {
            "proposed": "verify", "rejected, try again": "develop",
            "skipped or no attempts left: needs_you": "next_finding", "stop": "report"})
        graph.add_conditional_edges("verify", self.after_verify, {
            "retry, attempts left": "develop", "approve: ready, or needs_you": "next_finding", "stop": "report"})
        graph.add_edge("report", END)
        # The checkpointer keeps the state of each thread (= each run) in memory, apart from the others.
        return graph.compile(checkpointer=InMemorySaver())

    def review(self, file_path, run_id=None):
        """Run the whole graph on one file, as a new run. Returns the final state; the report is in final_report.

        If the file is missing or not usable, the graph stops in ask_user: the returned state
        then has "__interrupt__" (see question_of) and no final_report; continue with resume().

        run_id is made here if the application did not make one. Every run starts from a fresh
        state, the agents' models forget the counts of the last run, and the copies of this run
        live in their own folder (tools/workspace.py).
        """
        run_id = run_id or new_run_id()
        # The lists with a reducer (cards, not_done, node_log) start empty: on a new thread the
        # reducer adds the start input to nothing, so nothing from another run can come in.
        start = {"run_id": run_id, "file_path": file_path, "questions": 0, "queue": [], "finding": None,
                 "attempts": [], "proposal": None, "cards": [], "not_done": [], "node_log": [], "stop_reason": None,
                 "findings_report": None, "runs": {"pen_tester": None, "developer": [], "tester": []}}
        for agent in (self.pen_tester, self.developer, self.tester):
            agent.model.start_run()
        start_run(run_id)
        try:
            return self.run_steps(start, run_id)
        finally:
            end_run(self.keep_work)

    def run_steps(self, start, run_id):
        """Run the nodes from the start state to the report. The team uses the graph;
        solo_flow.py replaces this with a plain loop over the same nodes."""
        return self.graph.invoke(start, run_config(run_id))

    def resume(self, run_id, answer):
        """Continue a run that stopped in ask_user, with the human's answer.

        The same thread_id, so LangGraph continues the same run: ask_user runs again from its
        first line, and interrupt() returns the answer this time. The run deadline starts again,
        because the time spent waiting for the human does not count. The models keep their
        counts: it is the same run.
        """
        if self.deadline is not None:
            self.deadline.restart()
        start_run(run_id)
        try:
            return self.graph.invoke(Command(resume=answer), run_config(run_id))
        finally:
            end_run(self.keep_work)

    # ---------- nodes ----------

    def ask_user(self, state):
        """Missing information: ask the human for a usable file, then use the answer.

        No side effect before the interrupt() line. After the answer, LangGraph runs this node
        again from its first line, so everything above interrupt() runs twice: it only reads the
        state. The --trace line (emit) and the node_log entry come after the answer.
        """
        question = file_question(state["file_path"])
        answer = interrupt({"question": question, "run_id": state["run_id"]})

        self.emit("ask_user")
        answer = answer.strip() if isinstance(answer, str) else ""
        questions = state["questions"] + 1
        if not answer:
            return stop_before_scan(state["file_path"], questions, "no file was given")
        if file_problem(answer) and questions >= config.MAX_QUESTIONS:
            return stop_before_scan(answer, questions, f"no usable file after {config.MAX_QUESTIONS} answers")
        # The answer is checked again, exactly like a file from the command line, by after_ask_user.
        return {"file_path": answer, "questions": questions}

    def scan(self, state):
        self.emit("scan")
        source = resolve_in_project(state["file_path"]) if state["file_path"] else None
        sha256 = reports.file_sha256(source) if source is not None and source.is_file() else None
        run = self.pen_tester.review(state["file_path"], rag=self.rag)
        runs = {**state["runs"], "pen_tester": run["trace"]}
        if run["status"] != "final" or run["result"]["status"] == "input_error":
            if self.out_of_time():
                reason = DEADLINE_REASON
            elif run["status"] == "final":
                reason = f"{self.pen_tester.name}: {run['result']['error']}"
            else:
                reason = ended_in(self.pen_tester.name, run)
            return {"runs": runs, "sha256": sha256, "findings_report": None, "stop_reason": reason,
                    "not_done": ["all findings"]}
        real = [f for f in run["result"]["findings"] if f["verdict"] == "real"]
        return {"runs": runs, "sha256": sha256, "findings_report": run["result"], "queue": real}

    def next_finding(self, state):
        if self.out_of_time():
            return {"stop_reason": DEADLINE_REASON, "finding": None}
        if not state["queue"]:
            return {"finding": None}
        finding, rest = state["queue"][0], state["queue"][1:]
        self.emit("next_finding", finding["id"])
        update = {"finding": finding, "queue": rest, "attempts": [], "proposal": None,
                  "attack_before": self.attack_before(state["file_path"], finding)}
        if self.rag:
            update["notes"] = find_notes(finding, "fix")  # replaces the notes of the finding before
        return update

    def develop(self, state):
        finding, attempts = state["finding"], state["attempts"]
        number = len(attempts) + 1
        if self.out_of_time():
            return {"stop_reason": DEADLINE_REASON, "outcome": "stop"}
        self.emit("develop", finding["id"], number)

        feedback = attempts[-1]["feedback"] if attempts else None
        previous = [a["proposal"] for a in attempts if a["proposal"] and a["proposal"]["status"] == "proposed"]
        run = self.developer.fix_one(state["file_path"], finding, feedback, previous, notes=state.get("notes"))
        runs = self._add_run(state, "developer", finding["id"], number, run["status"], run["trace"])

        if run["status"] == "final" and "error" in run["result"]:  # the model could not be reached, or a tool failed on every attempt
            return {"runs": runs, "stop_reason": f"{self.developer.name}: {run['result']['error']}", "outcome": "stop"}
        if run["status"] == "final":
            proposal = run["result"]
            if proposal["status"] == "proposed":
                return {"runs": runs, "proposal": proposal, "outcome": "verify"}
            attempt = {"number": number, "proposal": proposal, "verification": None,
                       "feedback": f"the developer skipped it: {proposal['explanation']}"}
            card = self.card(state, "needs_you", attempts + [attempt],
                             [f"ה־developer לא הציע תיקון: {proposal['explanation']}"])
            return {"runs": runs, "attempts": attempts + [attempt], "cards": [card], "outcome": "done"}

        if self.out_of_time():
            return {"runs": runs, "stop_reason": DEADLINE_REASON, "outcome": "stop"}
        # The application rejected the attempt (for example the same change again): a failed attempt.
        attempt = {"number": number, "proposal": None, "verification": None,
                   "feedback": f"the application rejected the attempt ({run['status']}): {run['result']}"}
        return self.after_failed_attempt(state, runs, attempt)

    def verify(self, state):
        finding, attempts, proposal = state["finding"], state["attempts"], state["proposal"]
        number = len(attempts) + 1
        if self.out_of_time():
            return {"stop_reason": DEADLINE_REASON, "outcome": "stop"}
        self.emit("verify", finding["id"], number)

        checked = self.tester.verify_one(state["file_path"], finding, proposal, self.keep_work)
        runs = state["runs"]
        if checked["run"] is not None:
            run = checked["run"]
            runs = self._add_run(state, "tester", finding["id"], number, run["status"], run["trace"], run["copy_id"])
        if "error" in checked:  # the model could not be reached, or a tool failed on every attempt
            return {"runs": runs, "stop_reason": f"{self.tester.name}: {checked['error']}", "outcome": "stop"}
        if checked["status"] == "budget_exhausted" and self.out_of_time():
            return {"runs": runs, "stop_reason": DEADLINE_REASON, "outcome": "stop"}

        verification = checked["verification"].to_dict()
        attempt = {"number": number, "proposal": proposal, "verification": verification,
                   "feedback": verification["feedback"]}
        full = reports.proof_level(state["attack_before"], verification) == "full"
        if verification["verdict"] == "approve" and full:
            card = self.card(state, "ready", attempts + [attempt])
            return {"runs": runs, "attempts": attempts + [attempt], "cards": [card], "outcome": "done"}
        if verification["verdict"] == "retry":
            return self.after_failed_attempt(state, runs, attempt)
        card = self.card(state, "needs_you", attempts + [attempt])  # human, or approve without a full proof
        return {"runs": runs, "attempts": attempts + [attempt], "cards": [card], "outcome": "done"}

    def report(self, state):
        self.emit("report")
        added = []  # only the new items: the reducer adds them to what scan or ask_user put there
        finding = state.get("finding")
        if finding and finding["id"] not in {card["id"] for card in state["cards"]}:
            added.append(finding["id"])  # stopped in the middle of this finding
        added += [f["id"] for f in state.get("queue", [])]
        not_done = state["not_done"] + added

        findings = (state.get("findings_report") or {}).get("findings", [])
        if state.get("findings_report") is None:
            status = "error"
        elif state["stop_reason"] or not_done:
            status = "partial"
        elif not findings:
            status = "no_findings"  # the tools found nothing; findings judged false_positive are "complete"
        else:
            status = "complete"
        # Requests per agent name. The single agent plays all three roles, so it has one entry.
        requests = {agent.name: agent.model.request_count()
                    for agent in (self.pen_tester, self.developer, self.tester)}
        final_report = reports.build_report(state["file_path"], state.get("sha256"), findings, state["cards"], not_done,
                                            state["stop_reason"], status, requests, state["run_id"])
        if self.rag:
            # The same search as in the pen_tester's messages, on the same findings, so the same notes.
            for row, found in zip(final_report["findings"], findings):
                row["notes"] = [note["id"] for note in find_notes(found, "judge")]
        return {"final_report": final_report, "not_done": added}

    # ---------- conditional edges: they only choose the next node ----------

    def check_file(self, state):
        """At the start: the file from the command line passes the same checks as an answer."""
        return "no usable file" if file_problem(state["file_path"]) else "usable file"

    def after_ask_user(self, state):
        if state["stop_reason"]:
            return "no answer, or no questions left"
        return "not usable: ask again" if file_problem(state["file_path"]) else "usable file"

    def after_scan(self, state):
        return "none or error" if state["stop_reason"] or not state["queue"] else "real findings"

    def after_next_finding(self, state):
        return "none left or deadline" if state["stop_reason"] or state["finding"] is None else "a finding"

    def after_develop(self, state):
        return {"verify": "proposed", "develop": "rejected, try again",
                "done": "skipped or no attempts left: needs_you", "stop": "stop"}[state["outcome"]]

    def after_verify(self, state):
        return {"develop": "retry, attempts left", "done": "approve: ready, or needs_you",
                "stop": "stop"}[state["outcome"]]

    # ---------- helpers ----------

    @staticmethod
    def logged(name, node):
        """The node, plus one node_log entry per run of it: {node, finding_id, summary}.
        The entry is made from the node's own update, after the node returned, so it adds
        nothing before an interrupt()."""
        def run(state):
            update = node(state)
            finding = update.get("finding", state.get("finding"))
            entry = {"node": name, "finding_id": finding["id"] if finding else None,
                     "summary": summarize(name, update)}
            return {**update, "node_log": [entry]}
        return run

    def after_failed_attempt(self, state, runs, attempt):
        """Try again with the feedback, or give the finding to a human when no attempts are left."""
        attempts = state["attempts"] + [attempt]
        limit = max_attempts(state["finding"])
        if len(attempts) < limit:
            return {"runs": runs, "attempts": attempts, "proposal": None, "outcome": "develop"}
        note = f"{MAX_ATTEMPTS} ניסיונות נכשלו." if limit == MAX_ATTEMPTS else "הניסיון היחיד נכשל."
        card = self.card(state, "needs_you", attempts, [note])
        return {"runs": runs, "attempts": attempts, "cards": [card], "outcome": "done"}

    def card(self, state, status, attempts, notes=()):
        return reports.make_card(state["file_path"], state["finding"], status, state["attack_before"], attempts, notes,
                                 state.get("notes"))

    def attack_before(self, file_path, finding):
        """Run the finding's attack test once on an unchanged copy. Expected: failed."""
        if only_bandit(finding):
            return "not_available"  # Bandit rules have no attack tests
        copy = create_original_copy(file_path, finding)
        if not copy["ok"]:
            return "not_run"
        try:
            result = call_tool("run_behavior_tests", {"copy_id": copy["copy_id"]})  # with retries
        finally:
            if not self.keep_work:
                remove_copy(copy["copy_id"])
        return result["attack"] if result.get("ok") else "not_run"

    def out_of_time(self):
        if self.deadline is None or not self.deadline.passed():
            return False
        self.deadline.hit = True
        return True

    def emit(self, node, finding_id=None, attempt=None):
        if self.on_event is not None:
            self.on_event({"graph": node, "finding_id": finding_id, "attempt": attempt})

    def _add_run(self, state, agent, finding_id, attempt, status, trace, copy_id=None):
        run = {"finding_id": finding_id, "attempt": attempt, "status": status, "trace": trace}
        if copy_id:
            run["copy_id"] = copy_id
        return {**state["runs"], agent: state["runs"][agent] + [run]}


def max_attempts(finding):
    return BANDIT_ONLY_ATTEMPTS if only_bandit(finding) else MAX_ATTEMPTS


# ---------- the file to review: from the command line, or the human's answer ----------

def file_problem(file_path):
    """Why file_path cannot be reviewed, or None if it can. The command line path and every
    answer to ask_user pass exactly these checks (the answer is untrusted input):
    a non-empty string, inside the project, a .py file, and the file exists."""
    if not isinstance(file_path, str) or not file_path.strip():
        return "no file was given"
    try:
        path = resolve_in_project(file_path)
        if path is None:
            return "is outside the project"
        if path.suffix.lower() != ".py":  # the same rule as the tools' contracts
            return "is not a .py file"
        if not path.is_file():
            return "was not found in the project"
    except (OSError, ValueError):  # for example a NUL character in the path
        return "is not a valid path"
    return None


def file_question(file_path):
    """The question ask_user asks. It only reads file_path: no side effect."""
    problem = file_problem(file_path)
    where = "No file was given." if problem == "no file was given" else f"{file_path[:100]!r} {problem}."
    return f"{where} Which .py file inside the project should I review?"


def stop_before_scan(file_path, questions, reason):
    """ask_user's controlled end: no file to review, so nothing was scanned (report: error)."""
    return {"file_path": file_path, "questions": questions, "stop_reason": reason,
            "findings_report": None, "not_done": ["all findings"]}


def question_of(state):
    """The question of a run that stopped in ask_user, or None if the run is not waiting."""
    waiting = state.get("__interrupt__")
    return waiting[0].value["question"] if waiting else None


def summarize(node, update):
    """A short summary of one node run, for node_log."""
    if update.get("stop_reason"):
        return f"stop: {update['stop_reason']}"
    if node == "ask_user":
        return f"answer {update['questions']}: {update['file_path']}"
    if node == "scan":
        return f"{len(update['queue'])} real finding(s)"
    if node == "next_finding":
        return "none left" if update["finding"] is None else f"next: {update['finding']['id']}"
    if update.get("cards"):
        return f"card: {update['cards'][0]['status']}"
    if node in ("develop", "verify"):
        return {"verify": "proposed", "develop": "try again"}[update["outcome"]]
    return f"report: {update['final_report']['status']}"


def draw_mermaid(orchestrator):
    """The graph as Mermaid text, drawn by LangGraph itself (for docs/ARCHITECTURE.md)."""
    return orchestrator.graph.get_graph().draw_mermaid()
