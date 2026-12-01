"""The only way an agent can run a tool.

The model only *asks* for a tool. execute() decides if the request is allowed
and runs it. Every call passes the same checks, in this order:

  1. known tool        - the name has a contract    -> else unknown_tool
  2. allowed           - this agent may call it      -> else tool_not_allowed
  3. input valid       - types and values, from the contract (tools/contracts.py)
                                                     -> else invalid_arguments, path_outside_project, ...
  4. run, with retries - a temporary error (tools/errors.py) is tried again, up to
                         config.MAX_ATTEMPTS; a permanent error never is

A failed check returns a structured error (attempts 0), and the tool does not run.
"""

import time

import config
from tools.analyze_code import analyze_code
from tools.contracts import CONTRACTS, allowlist, validate_input
from tools.errors import ToolError, failure, is_retryable
from tools.patch_tools import make_diff, read_snippet
from tools.run_bandit import run_bandit
from tools.verify_tools import rescan, run_behavior_tests

# The function behind each tool an agent may call. apply has a contract but no function
# here: only a human runs it, with main.py apply.
FUNCTIONS = {
    "analyze_code": analyze_code,
    "run_bandit": run_bandit,
    "read_snippet": read_snippet,
    "make_diff": make_diff,
    "rescan": rescan,
    "run_behavior_tests": run_behavior_tests,
}

# Which tools each agent may use, taken from the contracts' allowed_agents.
ALLOWLIST = allowlist()

# Seconds to wait before attempt 2 and before attempt 3. Tests replace sleep, so they never wait.
RETRY_WAITS = (0.5, 1.0)
sleep = time.sleep


def execute(agent_name, action, project_root, max_attempts=None, attempts_log=None):
    """Check the request, then run the tool. max_attempts may be lower than MAX_ATTEMPTS
    when the agent has fewer steps left. Every attempt is appended to attempts_log."""
    name = action.get("name")
    args = action.get("args")

    if not isinstance(name, str) or name not in CONTRACTS:
        return failure("unknown_tool", 0)
    if name not in ALLOWLIST.get(agent_name, set()):
        return failure("tool_not_allowed", 0)
    checked = validate_input(name, args, project_root)
    if not checked["ok"]:
        return failure(checked["error"], 0)
    return call_tool(name, checked["args"], max_attempts, attempts_log)


def call_tool(name, args, max_attempts=None, attempts_log=None):
    """Run a tool whose input is already valid, retrying temporary errors.

    The application also calls this directly (orchestrator, apply) for tools it runs itself.
    """
    max_attempts = config.MAX_ATTEMPTS if max_attempts is None else max_attempts
    attempts_log = [] if attempts_log is None else attempts_log
    attempt = 0
    while True:
        attempt += 1
        started = time.monotonic()
        try:
            result = FUNCTIONS[name](**args)
            code = None if result.get("ok") else result.get("error")
            retryable = None if code is None else is_retryable(code)
        except ToolError as error:
            code, retryable = error.code, error.retryable
        except OSError:  # a file or a process could not be used right now
            code, retryable = "temporarily_unavailable", True
        latency_ms = round((time.monotonic() - started) * 1000)

        if code is None:
            attempts_log.append({"attempt": attempt, "ok": True, "latency_ms": latency_ms})
            return result
        attempts_log.append({"attempt": attempt, "error": code, "latency_ms": latency_ms})
        if not retryable or attempt >= max_attempts:
            return failure(code, attempt, retryable)
        sleep(RETRY_WAITS[min(attempt, len(RETRY_WAITS)) - 1])
