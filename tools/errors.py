"""Tool errors: one table of every error code, and ToolError (as in lesson 4).

A temporary error may go away if we try again (a timeout, a file that could
not be read for a moment). The registry retries it, up to config.MAX_ATTEMPTS.
A permanent error gives the same answer every time, so it is never retried.
"""

# code -> (retryable, a short English message). The message never holds a key, a path or a trace.
ERRORS = {
    # Temporary: retried.
    "timeout": (True, "the tool did not finish in its time limit"),
    "temporarily_unavailable": (True, "the tool could not run for a moment (a file or a process could not be used)"),
    # Permanent: the registry refused the call, so the tool never ran.
    "unknown_tool": (False, "there is no tool with this name"),
    "tool_not_allowed": (False, "this agent may not use this tool"),
    "invalid_arguments": (False, "the arguments do not match the tool's input schema"),
    "path_outside_project": (False, "the path is outside the project"),
    "unsupported_language": (False, "only Python (.py) files are supported"),
    "invalid_range": (False, "the line range is not inside the file"),
    "change_too_large": (False, "the change has too many lines"),
    "unknown_copy": (False, "there is no copy with this id"),
    # Permanent: the tool ran and refused.
    "file_not_found": (False, "the file does not exist"),
    "file_too_large": (False, "the file is too large to analyze"),
    "syntax_error": (False, "the code is not valid Python"),
    "empty_change": (False, "the replacement is the same as the original lines"),
    "overlapping_changes": (False, "two changes touch the same lines"),
    "bandit_failed": (False, "Bandit ran but its output could not be read"),
}
UNKNOWN_ERROR = (False, "the tool failed")


class ToolError(Exception):
    """Raised by a tool for a failure. retryable comes from the table unless it is given."""

    def __init__(self, code, retryable=None):
        super().__init__(code)
        self.code = code
        self.retryable = ERRORS.get(code, UNKNOWN_ERROR)[0] if retryable is None else retryable


def is_retryable(code):
    return ERRORS.get(code, UNKNOWN_ERROR)[0]


def failure(code, attempts, retryable=None):
    """The structured result of a failed call. attempts is 0 when the tool never ran."""
    known_retryable, message = ERRORS.get(code, UNKNOWN_ERROR)
    return {"ok": False, "error": code, "message": message,
            "retryable": known_retryable if retryable is None else retryable, "attempts": attempts}
