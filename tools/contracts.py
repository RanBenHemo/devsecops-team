"""The contract of every approved tool: what it does, what it takes, what it returns, who may call it.

The registry (for the agents) and main.py apply (for the human) check every call
against these contracts before the tool runs. docs/TOOLS.md is generated from
this file by scripts/make_tools_doc.py, so the doc cannot drift from the code.

Validation uses pydantic, as in lesson 3: one input model per tool with strict
types and extra="forbid", so a wrong type, a missing field or an extra field is
refused, and model_json_schema() gives the input schema. Checks that need the
project folder (the path is inside it, the line numbers are inside the file,
the copy exists) are in check_values(), and keep the error codes the tools use.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

import config
from tools.patch_tools import MAX_ORIGINAL_LINES, MAX_REPLACEMENT_LINES, MAX_SNIPPET_LINES
from tools.workspace import COPY_ID, copy_folder

MAX_PATH_CHARS = 260
MAX_REPLACEMENT_CHARS = 4000
MAX_APPLY_IDS = 50
CARD_ID_PATTERN = r"^F[1-9][0-9]*$"
KINDS = ("read", "compute", "runs_code", "write")


# ---------- input models: types, required fields, no extra fields, simple bounds ----------

class StrictInput(BaseModel):
    # strict: "5" is not an int and True is not an int. extra="forbid": unknown fields are refused.
    model_config = ConfigDict(extra="forbid", strict=True)


FilePath = Annotated[str, Field(min_length=1, max_length=MAX_PATH_CHARS,
                                description="A .py file inside the project, relative to the project root.")]
LineNumber = Annotated[int, Field(ge=1, description="A line number in the file, 1 or more.")]
CopyId = Annotated[str, Field(pattern=COPY_ID.pattern,
                              description="The id of a patched copy made by the application, like run-1a2b3c4d.")]


class FileInput(StrictInput):
    file_path: FilePath


class ReadSnippetInput(StrictInput):
    file_path: FilePath
    start_line: LineNumber
    end_line: LineNumber


class MakeDiffInput(StrictInput):
    file_path: FilePath
    start_line: LineNumber
    end_line: LineNumber
    replacement: str = Field(max_length=MAX_REPLACEMENT_CHARS,
                             description="The complete new lines, with their indentation.")


class CopyInput(StrictInput):
    copy_id: CopyId


class ApplyInput(StrictInput):
    report_path: str = Field(min_length=1, max_length=MAX_PATH_CHARS, pattern=r"\.json$",
                             description="The .json report written by main.py review.")
    ids: list[Annotated[str, Field(pattern=CARD_ID_PATTERN)]] = Field(
        min_length=1, max_length=MAX_APPLY_IDS, description="The card ids to apply, like F1. No repeats.")


# ---------- output models: the shape of every result ----------

class Output(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorResult(Output):
    """Every failed tool result (tools/errors.py). The code is a short name, like file_not_found."""
    ok: Literal[False]
    error: str
    message: str = Field(description="A short English sentence. Never a key, a path or a stack trace.")
    retryable: bool = Field(description="True for a temporary error (timeout, temporarily_unavailable).")
    attempts: int = Field(ge=0, description="How many times the tool ran. 0: the registry refused the call.")


class Finding(Output):
    rule: str
    cwe: str
    line: int
    evidence: str
    context: str


class BanditFinding(Finding):
    message: str


class NewFinding(Output):
    rule: str
    cwe: str
    line: int
    evidence: str


class AnalyzeCodeOutput(Output):
    ok: Literal[True]
    findings: list[Finding]


class RunBanditOutput(Output):
    ok: Literal[True]
    findings: list[BanditFinding]


class ReadSnippetOutput(Output):
    ok: Literal[True]
    start_line: int
    end_line: int
    snippet: str = Field(description=f"Numbered lines, at most {MAX_SNIPPET_LINES}.")


class MakeDiffOutput(Output):
    ok: Literal[True]
    start_line: int
    end_line: int
    diff: str


class RescanOutput(Output):
    ok: Literal[True]
    closed: bool
    new_findings: list[NewFinding]


TestResult = Literal["passed", "failed", "not_available"]


class RunBehaviorTestsOutput(Output):
    ok: Literal[True]
    works: TestResult
    attack: TestResult
    output: str


class ApplyOutput(Output):
    ok: Literal[True]
    file: str
    ids: list[str]
    diff: str


class ApplyRefused(Output):
    """apply refuses with a sentence for the human, not a code."""
    ok: Literal[False]
    reason: str


# ---------- the contracts ----------

@dataclass(frozen=True)
class Contract:
    name: str
    description: str          # what it does, when to use it, what it never does
    kind: str                 # one of KINDS
    allowed_agents: tuple     # empty: no agent may call it; "solo" is the single agent (agents/solo.py)
    timeout_s: int | None     # limit of each subprocess the tool starts; None: no subprocess
    max_attempts: int         # temporary errors are tried again, up to this many attempts in all
    limits: str
    input_model: type
    output_model: type
    error_model: type = ErrorResult

    @property
    def input_schema(self):
        return self.input_model.model_json_schema()

    @property
    def output_schema(self):
        return TypeAdapter(Union[self.output_model, self.error_model]).json_schema()

    def check_output(self, result):
        """Raise pydantic.ValidationError if result does not match the output schema. Used by the tests."""
        TypeAdapter(Union[self.output_model, self.error_model]).validate_python(result)


CONTRACTS = {contract.name: contract for contract in [
    Contract(
        name="analyze_code",
        description=("Find SQL injection (CWE-89), hardcoded secrets (CWE-798) and shell injection (CWE-78) "
                     "in one Python file with our own ast rules. Use it first, on the file under review. "
                     "It only reads the file; it never runs or changes it."),
        kind="read", allowed_agents=("pen_tester", "solo"), timeout_s=None, max_attempts=config.MAX_ATTEMPTS,
        limits=f"a .py file inside the project, at most {config.MAX_FILE_BYTES} bytes; in-process",
        input_model=FileInput, output_model=AnalyzeCodeOutput,
    ),
    Contract(
        name="run_bandit",
        description=("Scan one Python file with Bandit and keep results of MEDIUM or HIGH severity and "
                     "confidence. Use it together with analyze_code, as a second opinion. Bandit runs in a "
                     "subprocess with no keys in its environment; it never runs or changes the file."),
        kind="read", allowed_agents=("pen_tester", "solo"), timeout_s=config.BANDIT_TIMEOUT, max_attempts=config.MAX_ATTEMPTS,
        limits=f"a .py file inside the project, at most {config.MAX_FILE_BYTES} bytes; one subprocess",
        input_model=FileInput, output_model=RunBanditOutput,
    ),
    Contract(
        name="read_snippet",
        description=("Show numbered source lines start_line..end_line of a Python file. Use it to read the "
                     f"code around a finding before proposing a fix. It returns at most {MAX_SNIPPET_LINES} "
                     "lines and stops at the end of the file. It never writes any file."),
        kind="read", allowed_agents=("developer", "solo"), timeout_s=None, max_attempts=config.MAX_ATTEMPTS,
        limits=f"start_line inside the file, end_line >= start_line; at most {MAX_SNIPPET_LINES} lines returned",
        input_model=ReadSnippetInput, output_model=ReadSnippetOutput,
    ),
    Contract(
        name="make_diff",
        description=("Replace lines start_line..end_line with replacement in an in-memory copy and return a "
                     "unified diff. Use it to try a fix; the patched file must still parse. It never writes "
                     "any file."),
        kind="compute", allowed_agents=("developer", "solo"), timeout_s=None, max_attempts=config.MAX_ATTEMPTS,
        limits=(f"lines inside the file; at most {MAX_ORIGINAL_LINES} changed lines and "
                f"{MAX_REPLACEMENT_LINES} new lines; in memory"),
        input_model=MakeDiffInput, output_model=MakeDiffOutput,
    ),
    Contract(
        name="rescan",
        description=("Run analyze_code and Bandit on a patched copy and compare with the original file: is "
                     "the finding closed, and did the fix add new findings? Use it to check a proposal. It "
                     "only reads the copy and the original; it never changes either."),
        kind="compute", allowed_agents=("tester", "solo"), timeout_s=config.BANDIT_TIMEOUT, max_attempts=config.MAX_ATTEMPTS,
        limits="a copy made by the application in .work/; two Bandit subprocesses",
        input_model=CopyInput, output_model=RescanOutput,
    ),
    Contract(
        name="run_behavior_tests",
        description=("Run the sample's works tests and attack tests with pytest on a patched copy. Use it to "
                     "check that the fix keeps the behavior and blocks the attack. The code runs in a "
                     "subprocess in the copy's folder, with no keys in its environment; the original file "
                     "is never run or changed."),
        kind="runs_code", allowed_agents=("tester", "solo"), timeout_s=config.BEHAVIOR_TIMEOUT, max_attempts=config.MAX_ATTEMPTS,
        limits="a copy made by the application in .work/; two pytest subprocesses, no keys in env",
        input_model=CopyInput, output_model=RunBehaviorTestsOutput,
    ),
    Contract(
        name="apply",
        description=("Write chosen ready fixes from a review report into the original file. Only a human "
                     "runs it, with main.py apply. It writes nothing unless every check passes again on a "
                     "combined copy, and it never commits."),
        kind="write", allowed_agents=(), timeout_s=max(config.BANDIT_TIMEOUT, config.BEHAVIOR_TIMEOUT),
        max_attempts=config.MAX_ATTEMPTS,
        limits="human only, never in an agent allowlist; card ids must exist in the report and be ready",
        input_model=ApplyInput, output_model=ApplyOutput, error_model=ApplyRefused,
    ),
]}


def allowlist():
    """Which tools each agent may call, built from the contracts: {agent: {tool names}}."""
    allowed = {}
    for contract in CONTRACTS.values():
        for agent in contract.allowed_agents:
            allowed.setdefault(agent, set()).add(contract.name)
    return allowed


# ---------- validation ----------

def validate_input(name, args, project_root):
    """Check args against the contract of the tool name, before the tool runs.

    Returns {"ok": True, "args": the arguments to call the tool with}, or
    {"ok": False, "error": <code>, "field": <the argument that failed>}.
    """
    try:
        data = CONTRACTS[name].input_model.model_validate(args).model_dump()
    except ValidationError as error:
        location = error.errors()[0]["loc"]
        return _fail("invalid_arguments", ".".join(str(part) for part in location) or "args")
    return check_values(name, data, Path(project_root).resolve())


def check_values(name, data, root):
    """The checks that need the project folder. The error codes are the ones the tools themselves use."""
    if "file_path" in data:
        path = (root / data["file_path"]).resolve()
        if not path.is_relative_to(root):
            return _fail("path_outside_project", "file_path")
        if path.suffix.lower() != ".py":
            return _fail("unsupported_language", "file_path")
        data["file_path"] = str(path)

    if "start_line" in data:
        start, end = data["start_line"], data["end_line"]
        if end < start:
            return _fail("invalid_range", "end_line")
        count = _line_count(Path(data["file_path"]))
        # No count: the file is missing or too large, and the tool itself says so.
        if count is not None and start > count:
            return _fail("invalid_range", "start_line")
        if name == "make_diff":
            if count is not None and end > count:
                return _fail("invalid_range", "end_line")
            if end - start + 1 > MAX_ORIGINAL_LINES or len(data["replacement"].splitlines()) > MAX_REPLACEMENT_LINES:
                return _fail("change_too_large", "replacement")

    if "copy_id" in data and copy_folder(data["copy_id"]) is None:
        return _fail("unknown_copy", "copy_id")

    if "ids" in data and len(set(data["ids"])) != len(data["ids"]):
        return _fail("invalid_arguments", "ids")
    return {"ok": True, "args": data}


def _line_count(path):
    if not path.is_file() or path.stat().st_size > config.MAX_FILE_BYTES:
        return None
    return len(path.read_bytes().decode("utf-8", errors="replace").splitlines())


def _fail(error, field):
    return {"ok": False, "error": error, "field": field}
