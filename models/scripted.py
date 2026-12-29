"""Rule-based models: fixed if/else decisions, no AI and no API.

ScriptedPenTesterModel runs analyze_code and run_bandit and trusts every rule
match. Judging the context of a finding is what the real model adds in step 2.

ScriptedDeveloperModel fixes our three rules when the code has a simple, known shape
(a constant secret, SQL text joined from literals and variables, a shell command joined
from literals and variables) and skips everything else, with the reason.

ScriptedTesterModel runs both checks and approves only if all of them passed.

ScriptedSoloModel, for the single agent, hands each phase to one of the three above.
"""

import ast

from models.base import DecisionModel
from state import phase
from tools.findings import merge_findings
from tools.verify_tools import collect_checks, failed_checks


class ScriptedPenTesterModel(DecisionModel):
    def decide(self, state):
        file_path = state.get("file_path")
        observations = state.get("observations", [])

        if not file_path:
            return {"kind": "clarify", "text": "Which Python file should I check?"}

        if len(observations) == 0:
            return {"kind": "tool", "name": "analyze_code", "args": {"file_path": file_path}}
        if len(observations) == 1:
            return {"kind": "tool", "name": "run_bandit", "args": {"file_path": file_path}}

        failed = next((o for o in observations if not o.get("ok")), None)
        if failed:
            return {
                "kind": "final",
                "text": f"Could not analyze the file: {failed.get('error')}",
                "report": {"findings": [], "error": failed.get("error")},
            }

        findings = [
            {"rule": f["rule"], "line": f["line"], "verdict": "real", "reason": "rule match"}
            for f in merge_findings(observations[0]["findings"], observations[1]["findings"])
        ]
        return {
            "kind": "final",
            "text": f"Found {len(findings)} finding(s).",
            "report": {"findings": findings, "error": None},
        }


MAX_IMPORT_DISTANCE = 15  # make_diff accepts at most 15 original lines
SHELL_CALLS = {"run", "call", "check_call", "check_output", "Popen"}


class ScriptedDeveloperModel(DecisionModel):
    """Step 1: read the code. Step 2: ask make_diff for the fix. Step 3: final."""

    def decide(self, state):
        file_path = state["file_path"]
        finding = state["finding"]
        observations = state.get("observations", [])
        line = finding["line"]

        if finding["rule"] not in PLANS:
            return _skip(finding, "The scripted developer only fixes hardcoded_secret, sql_concat and "
                                  f"shell_injection, not {finding['rule']}.")

        if not observations:
            return {"kind": "tool", "name": "read_snippet",
                    "args": {"file_path": file_path, "start_line": 1, "end_line": line}}

        if len(observations) == 1:
            snippet = observations[0]
            if not snippet.get("ok") or snippet["end_line"] < line:
                return _skip(finding, "Could not read the code up to the finding line.")
            plan = PLANS[finding["rule"]](_snippet_lines(snippet["snippet"]), line)
            if isinstance(plan, str):
                return _skip(finding, plan)
            start, replacement = plan
            return {"kind": "tool", "name": "make_diff",
                    "args": {"file_path": file_path, "start_line": start, "end_line": line,
                             "replacement": replacement}}

        diff = observations[-1]
        if not diff.get("ok"):
            return _skip(finding, f"make_diff failed: {diff.get('error')}")
        args = state["actions"][-1]["args"]
        proposal = {
            "finding_id": finding["id"],
            "status": "proposed",
            "start_line": args["start_line"],
            "end_line": args["end_line"],
            "replacement": args["replacement"],
            "explanation": EXPLANATIONS[finding["rule"]],
        }
        if state.get("notes"):  # --rag: cite the first note, so the path can be tested without a model
            proposal["cited_notes"] = [state["notes"][0]["id"]]
        return {"kind": "final", "text": "Proposed a fix.", "proposal": proposal}


def _skip(finding, explanation):
    return {
        "kind": "final",
        "text": "Skipped.",
        "proposal": {"finding_id": finding["id"], "status": "skipped", "explanation": explanation},
    }


def _snippet_lines(snippet):
    """'5: code' lines -> {5: 'code'}"""
    lines = {}
    for row in snippet.splitlines():
        number, _, code = row.partition(": ")
        lines[int(number)] = code
    return lines


# Each _plan_*_fix returns (start_line, replacement) for one hunk that ends on the finding
# line, or a reason string to skip.

def _plan_secret_fix(lines, line):
    """A constant secret -> read it from an environment variable."""
    indent, _, node = _parse_line(lines[line])
    if not isinstance(node, ast.Assign) or len(node.targets) != 1:
        return "The finding line is not a simple assignment."
    target = node.targets[0]
    name = target.id if isinstance(target, ast.Name) else getattr(target, "attr", None)
    if not name:
        return "The finding line is not a simple assignment."

    fixed = f'{indent}{ast.unparse(target)} = os.environ.get("{name.upper()}", "")'
    return _with_import(lines, line, fixed, "os")


def _plan_sql_fix(lines, line):
    """SQL text joined from literals and variables -> one ? parameter per variable."""
    indent, code, node = _parse_line(lines[line])
    call = _first_call(node, lambda c: isinstance(c.func, ast.Attribute) and c.func.attr == "execute")
    if call is None or len(call.args) != 1 or call.keywords:
        return "The finding line has no execute() call with exactly one argument."

    query, start = call.args[0], line
    if isinstance(query, ast.Name):  # query = "..." + name on the line just above
        _, _, above = _parse_line(lines.get(line - 1, ""))
        if not (isinstance(above, ast.Assign) and len(above.targets) == 1
                and isinstance(above.targets[0], ast.Name) and above.targets[0].id == query.id):
            return "The query is not built on the line just above the execute() call."
        query, start = above.value, line - 1

    parts = _joined_parts(query) or []
    literals = [p for p in parts if isinstance(p, str)]
    if not literals or len(literals) == len(parts):
        return "The query is not SQL text joined from literals and variables."
    text, names, drop_quote = "", [], False
    for number, part in enumerate(parts):
        if isinstance(part, str):
            text += part[1:] if drop_quote else part
            drop_quote = False
            continue
        following = parts[number + 1] if number + 1 < len(parts) else None
        # '...' + name + '...' : the quotes around the value go away with the ? parameter.
        drop_quote = text.endswith("'") and isinstance(following, str) and following.startswith("'")
        text = (text[:-1] if drop_quote else text) + "?"
        names.append(part.id)

    values = "(" + ", ".join(names) + ("," if len(names) == 1 else "") + ")"
    fixed = indent + _replace_node(code, call.args[0], f"{_quote(text)}, {values}")
    return start, fixed


def _plan_shell_fix(lines, line):
    """A shell command joined from literals and variables -> a list of words, no shell."""
    indent, code, node = _parse_line(lines[line])
    call = _first_call(node, _is_shell_call)
    if call is None:
        return "The finding line has no subprocess call with shell=True and no os.system() call."
    if call.func.attr == "system" and not (isinstance(node, ast.Expr) and node.value is call):
        return "The os.system() result is used, and subprocess.run() returns something else."

    words = _command_words(_joined_parts(call.args[0]) if call.args else None)
    if words is None:
        return "The command is not plain words joined with variables, so it cannot be split safely."

    word_list = "[" + ", ".join(words) + "]"
    if call.func.attr == "system":
        new_call = f"subprocess.run({word_list})"
    else:  # the same call and arguments, the command as a list, and no shell=True
        arguments = [word_list] + [_source(code, arg) for arg in call.args[1:]]
        arguments += [_source(code, kw) for kw in call.keywords if kw.arg != "shell"]
        new_call = f"{_source(code, call.func)}({', '.join(arguments)})"
    fixed = indent + _replace_node(code, call, new_call)
    return _with_import(lines, line, fixed, "subprocess")


PLANS = {"hardcoded_secret": _plan_secret_fix, "sql_concat": _plan_sql_fix, "shell_injection": _plan_shell_fix}
EXPLANATIONS = {
    "hardcoded_secret": "Read the secret from an environment variable instead of the source code.",
    "sql_concat": "Pass the value as a ? parameter instead of joining it into the SQL text.",
    "shell_injection": "Run the command as a list of words without a shell, so the value stays one argument.",
}


def _parse_line(code):
    """'    x = 1' -> ('    ', 'x = 1', the statement), or a None statement if the line is not one."""
    stripped = code.strip()
    try:
        node = ast.parse(stripped).body[0]
    except (SyntaxError, IndexError):
        node = None
    return code[: len(code) - len(code.lstrip())], stripped, node


def _first_call(node, test):
    if node is None:
        return None
    return next((c for c in ast.walk(node) if isinstance(c, ast.Call) and test(c)), None)


def _is_shell_call(call):
    func = call.func
    if not (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)):
        return False
    if (func.value.id, func.attr) == ("os", "system"):
        return len(call.args) == 1 and not call.keywords
    shell_true = any(kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                     for kw in call.keywords)
    return func.value.id == "subprocess" and func.attr in SHELL_CALLS and shell_true


def _joined_parts(node):
    """'a ' + x + ' b' or f'a {x} b' -> ['a ', <Name x>, ' b']; None for any other shape."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.Name):
        return [node]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _joined_parts(node.left), _joined_parts(node.right)
        return None if left is None or right is None else left + right
    if isinstance(node, ast.JoinedStr):
        parts = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            elif (isinstance(value, ast.FormattedValue) and isinstance(value.value, ast.Name)
                  and value.conversion == -1 and value.format_spec is None):
                parts.append(value.value)
            else:
                return None
        return parts
    return None


def _command_words(parts):
    """['cp users.db ', <Name target>] -> ['"cp"', '"users.db"', 'target'].
    None if the command does not start with a literal, if a literal holds quotes or other
    shell characters, or if a variable is glued to other text (its own word only)."""
    if not parts or not isinstance(parts[0], str) or not parts[0].split():
        return None  # the program name must be a literal word
    words = []
    for number, part in enumerate(parts):
        if isinstance(part, str):
            if any(char in part for char in "'\"\\;|&$<>`*?(){}"):
                return None
            words += [_quote(word) for word in part.split()]
            continue
        before = parts[number - 1] if number > 0 else " "
        after = parts[number + 1] if number + 1 < len(parts) else " "
        if not (isinstance(before, str) and before[-1:].isspace()):
            return None
        if not (isinstance(after, str) and (after == "" or after[:1].isspace())):
            return None
        words.append(part.id)
    return words


def _with_import(lines, line, fixed, module):
    """The fixed line, with 'import <module>' added in the same hunk if the file lacks it."""
    if any(_imports(text, module) for n, text in lines.items() if n < line):
        return line, fixed

    # The import is missing: add it in the same hunk, just above the last import.
    import_lines = [n for n, text in lines.items() if n < line and text.startswith(("import ", "from "))]
    if import_lines and line - import_lines[-1] + 1 <= MAX_IMPORT_DISTANCE:
        start = import_lines[-1]
        kept = [lines[n] for n in range(start, line)]
        return start, "\n".join([f"import {module}"] + kept + [fixed])
    if not import_lines and not fixed[:1].isspace():
        return line, f"import {module}\n" + fixed
    return f"Adding 'import {module}' would need a second change far from the finding."


def _imports(text, module):
    _, _, node = _parse_line(text)
    return isinstance(node, ast.Import) and any(alias.name == module for alias in node.names)


def _source(code, node):
    """The text of one node of a one-line statement (ast offsets count UTF-8 bytes)."""
    return code.encode()[node.col_offset:node.end_col_offset].decode()


def _replace_node(code, node, new):
    data = code.encode()
    return (data[:node.col_offset] + new.encode() + data[node.end_col_offset:]).decode()


def _quote(text):
    return f'"{text}"' if '"' not in text and "\\" not in text else repr(text)


class ScriptedTesterModel(DecisionModel):
    """Step 1: rescan. Step 2: behavior tests. Step 3: approve, or retry with what failed."""

    def decide(self, state):
        copy_id = state["copy_id"]
        observations = state.get("observations", [])

        if len(observations) == 0:
            return {"kind": "tool", "name": "rescan", "args": {"copy_id": copy_id}}
        if len(observations) == 1:
            return {"kind": "tool", "name": "run_behavior_tests", "args": {"copy_id": copy_id}}

        problems = failed_checks(collect_checks(state["actions"], observations, copy_id))
        verification = {"finding_id": state["finding"]["id"], "verdict": "approve", "feedback": ""}
        if problems:
            verification.update(verdict="retry", feedback="Fix these checks: " + "; ".join(problems) + ".")
        return {"kind": "final", "text": f"Verdict: {verification['verdict']}.", "verification": verification}


class ScriptedSoloModel(DecisionModel):
    """The one model of the single agent (agents/solo.py). It decides nothing new: each phase
    of the work gets the decisions of the scripted model of that role, unchanged."""

    def __init__(self):
        self.roles = {"scan": ScriptedPenTesterModel(), "fix": ScriptedDeveloperModel(),
                      "verify": ScriptedTesterModel()}

    def decide(self, state):
        return self.roles[phase(state)].decide(state)
