"""Data shapes: the state of one review run (ReviewState), and what agents return."""

import operator
import re
import uuid
from dataclasses import asdict, dataclass, field
from typing import Annotated, TypedDict, get_origin, get_type_hints

# A run id: 8 hex characters, made by the application (new_run_id), never by a model.
RUN_ID = re.compile(r"^[0-9a-f]{8}$")


def new_run_id():
    return uuid.uuid4().hex[:8]


def phase(agent_state):
    """Which part of the work an agent run does, from the state the application gave it:
    verify (a patched copy to check), fix (a finding to fix) or scan (a file to scan).
    The single agent (agents/solo.py) and its scripted model use it to pick the rules."""
    if agent_state.get("copy_id"):
        return "verify"
    if agent_state.get("finding"):
        return "fix"
    return "scan"


class ReviewState(TypedDict, total=False):
    """The state of ONE review run (one conversation), shared by the nodes of the graph.

    The orchestrator makes a fresh one for every run, and LangGraph keeps it under
    thread_id = run_id (InMemorySaver), so two runs never share a state. Nothing in
    it is kept after the run except the report the application writes to reports/.
    Each node returns only the keys it changes.

    The lists that grow (cards, not_done, node_log) have a reducer, operator.add: a node
    returns only its NEW items ({"cards": [card]}), and LangGraph adds them to the end.
    The start input passes through the reducer too, so every run starts them empty.
    """

    run_id: str
    """The run's id. Made by the application when the run starts; never changes."""
    file_path: str | None
    """The file under review, as the user gave it. Set at the start; ask_user replaces it
    with the human's answer when it was missing or not usable."""
    questions: int
    """How many questions ask_user has asked in this run (at most config.MAX_QUESTIONS)."""
    sha256: str | None
    """The sha256 of the original file. Written by scan; apply checks it later."""
    findings_report: dict | None
    """pen_tester's report, or None if its run failed. Written once, by scan."""
    queue: list
    """Real findings not started yet. Filled by scan; next_finding takes them one by one."""
    finding: dict | None
    """The finding being worked on. Set by next_finding; None when none is left."""
    attack_before: str
    """Its attack test on an unchanged copy (expected: failed). Set by next_finding."""
    notes: list
    """Our notes for the developer about this finding (main.py review --rag). Set by next_finding, only with --rag.
    No reducer: each finding needs only its own notes. A reducer would add them to the notes of the
    finding before it, and the developer would get notes about another weakness."""
    attempts: list
    """Its attempts so far: {"number", "proposal", "verification", "feedback"}.
    Emptied by next_finding; develop and verify add one per attempt."""
    proposal: dict | None
    """The developer's latest proposal, waiting for verify. Set by develop; cleared on a retry."""
    outcome: str
    """What develop or verify decided (verify, develop, done, stop). Read only by the conditional edges."""
    cards: Annotated[list, operator.add]
    """One decision card per finished finding. develop and verify add them (reducer: only the new card)."""
    not_done: Annotated[list, operator.add]
    """Findings that were not finished. scan or ask_user add "all findings" if the run cannot
    start; report adds the rest (reducer: only the new items)."""
    node_log: Annotated[list, operator.add]
    """The readable trace of the graph: one {"node", "finding_id", "summary"} per node run, in order
    (reducer: each node run adds its own entry)."""
    stop_reason: str | None
    """Why the run stopped early (a deadline, an agent error, or no usable file), or None. Set by any node that stops."""
    runs: dict
    """The traces of every agent run in this run. scan, develop and verify add theirs."""
    final_report: dict
    """The report for the human. Written once, by report, at the end."""


# The ReviewState fields with a reducer: a node's update ADDS to them instead of replacing them.
ADDED_FIELDS = tuple(name for name, kind in get_type_hints(ReviewState, include_extras=True).items()
                     if get_origin(kind) is Annotated)


def apply_update(state, update):
    """A node's update applied as LangGraph applies it: the fields with a reducer get the new
    items added at the end, every other field is replaced. solo_flow.py uses it (no graph)."""
    merged = {**state, **update}
    for name in ADDED_FIELDS:
        if name in update:
            merged[name] = list(state.get(name, [])) + list(update[name])
    return merged


REPORT_STATUSES = ("findings", "no_findings", "input_error")
PROPOSAL_STATUSES = ("proposed", "skipped")
FIX_REPORT_STATUSES = ("fixes", "no_fixes", "input_error")
VERDICTS = ("approve", "retry", "human")
VERIFICATION_REPORT_STATUSES = ("verified", "no_proposals", "input_error")


@dataclass
class Finding:
    id: str
    cwe: str
    rule: str
    line: int
    evidence: str
    verdict: str
    reason: str
    # Which tools found it, each with its own rule name, e.g. [{"tool": "bandit", "rule": "B602"}].
    sources: list = field(default_factory=list)
    # Bandit's own description of the problem, if Bandit found it.
    message: str = ""

    def to_dict(self):
        return asdict(self)


@dataclass
class FindingsReport:
    file: str
    status: str
    findings: list = field(default_factory=list)
    error: str | None = None

    def __post_init__(self):
        if self.status not in REPORT_STATUSES:
            raise ValueError(f"unknown status: {self.status}")

    def to_dict(self):
        return {
            "file": self.file,
            "status": self.status,
            "findings": [f.to_dict() for f in self.findings],
            "error": self.error,
        }


@dataclass
class PatchProposal:
    """One suggested fix for one finding. The diff is always made by the application."""
    finding_id: str
    status: str
    start_line: int | None = None
    end_line: int | None = None
    replacement: str | None = None
    diff: str | None = None
    explanation: str = ""

    def __post_init__(self):
        if self.status not in PROPOSAL_STATUSES:
            raise ValueError(f"unknown status: {self.status}")

    def to_dict(self):
        return asdict(self)


@dataclass
class FixReport:
    file: str
    status: str
    proposals: list = field(default_factory=list)
    error: str | None = None

    def __post_init__(self):
        if self.status not in FIX_REPORT_STATUSES:
            raise ValueError(f"unknown status: {self.status}")

    def to_dict(self):
        return {
            "file": self.file,
            "status": self.status,
            "proposals": [p.to_dict() for p in self.proposals],
            "error": self.error,
        }


@dataclass
class Verification:
    """The tester's result for one proposal.

    closed, new_findings, works and attack always come from the tools, never
    from the model. status is how the tester's run ended (final, invalid_action, ...).
    """
    finding_id: str
    closed: bool | None
    new_findings: list | None
    works: str
    attack: str
    verdict: str
    feedback: str
    status: str

    def __post_init__(self):
        if self.verdict not in VERDICTS:
            raise ValueError(f"unknown verdict: {self.verdict}")

    def to_dict(self):
        return asdict(self)


@dataclass
class VerificationReport:
    file: str
    status: str
    verifications: list = field(default_factory=list)
    error: str | None = None

    def __post_init__(self):
        if self.status not in VERIFICATION_REPORT_STATUSES:
            raise ValueError(f"unknown status: {self.status}")

    def to_dict(self):
        return {
            "file": self.file,
            "status": self.status,
            "verifications": [v.to_dict() for v in self.verifications],
            "error": self.error,
        }
