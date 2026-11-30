"""Patched copies for the tester. Application code: the model cannot call these.

The application (not the model) applies a proposal to a copy in a fresh folder
run-<id>/, next to a meta.json that says what was changed. The original file is
never written. After each check the application removes only that copy folder,
and only after checking where it is. On start it also removes folders left over
from a run that was stopped (older than STALE_RUN_SECONDS), with the same checks.

During a review run (start_run ... end_run) the copies live in that run's own
folder, WORK_DIR/<run_id>/run-<id>/, and a copy_id is looked up only there: one
run can never reach the copies of another run. Outside a review run (the older
single pass, apply) the copies live directly in WORK_DIR.
"""

import json
import re
import shutil
import time
import uuid
from pathlib import Path

import config
from state import RUN_ID
from tools.findings import rule_names
from tools.patch_tools import apply_changes

COPY_ID = re.compile(r"^run-[0-9a-f]{8}$")
META_FILE = "meta.json"

# The review run whose copies are made now, set by the orchestrator. None outside a review run.
_current_run = {"run_id": None}


def start_run(run_id):
    """From now on, copies go to (and are looked up in) WORK_DIR/<run_id>/ only."""
    if not isinstance(run_id, str) or not RUN_ID.match(run_id):
        raise ValueError("run_id must be 8 hex characters")
    _current_run["run_id"] = run_id


def end_run(keep_work=False):
    """End the review run. Its folder is removed unless keep_work (each copy was already removed)."""
    folder = run_folder()
    _current_run["run_id"] = None
    if not keep_work and folder != Path(config.WORK_DIR) and folder.is_dir():
        shutil.rmtree(folder)


def current_run_id():
    return _current_run["run_id"]


def run_folder():
    """Where copies live now: WORK_DIR/<run_id> during a review run, else WORK_DIR."""
    run_id = _current_run["run_id"]
    return Path(config.WORK_DIR) / run_id if run_id else Path(config.WORK_DIR)


def create_copy(file_path, finding, proposal):
    """Apply one proposal to a copy of file_path. Returns {"ok": True, "copy_id": ...} or an error."""
    return create_combined_copy(file_path, [(finding, proposal)])


def create_original_copy(file_path, finding):
    """An unchanged copy of file_path, to show that the finding's attack works on the original."""
    return create_combined_copy(file_path, [], rules=[finding["rule"]])


def create_combined_copy(file_path, fixes, rules=None):
    """Apply several (finding, proposal) pairs to one copy. They may not overlap.

    meta.json lists each change with its old and new line numbers, so rescan can
    map lines, and the rules whose attack tests run on this copy.
    """
    source = resolve_in_project(file_path)
    if source is None:
        return {"ok": False, "error": "path_outside_project"}
    if fixes:
        change = apply_changes(source, [(p["start_line"], p["end_line"], p["replacement"]) for _, p in fixes])
        if not change["ok"]:
            return change
        text = "".join(change["patched"])
    elif source.is_file():
        text = source.read_bytes().decode("utf-8", errors="replace")
    else:
        return {"ok": False, "error": "file_not_found"}

    changes, delta = [], 0
    for finding, proposal in sorted(fixes, key=lambda fix: fix[1]["start_line"]):
        start, end = proposal["start_line"], proposal["end_line"]
        new_count = len(proposal["replacement"].splitlines())
        changes.append({
            "rule": finding["rule"], "finding_line": finding["line"], "start_line": start, "end_line": end,
            # Every name the finding has (analyze_code and Bandit), so rescan knows it under both.
            "rule_names": sorted(rule_names(finding)),
            "new_start_line": start + delta,
            # The last new line (new_start - 1 if the change only deletes lines).
            "new_end_line": start + delta + new_count - 1,
        })
        delta += new_count - (end - start + 1)

    copy_id = f"run-{uuid.uuid4().hex[:8]}"
    folder = run_folder() / copy_id
    folder.mkdir(parents=True)
    (folder / source.name).write_text(text, encoding="utf-8", newline="")
    meta = {
        "file": source.relative_to(config.PROJECT_ROOT.resolve()).as_posix(),
        "copy_file": source.name,
        "sample": source.stem,
        "rules": rules if rules is not None else [c["rule"] for c in changes],
        "changes": changes,
    }
    (folder / META_FILE).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return {"ok": True, "copy_id": copy_id}


def resolve_in_project(file_path):
    """The absolute path of file_path inside the project, or None if it points outside."""
    root = config.PROJECT_ROOT.resolve()
    path = (root / file_path).resolve()
    return path if path.is_relative_to(root) else None


def read_source(file_path):
    """The text of a .py file inside the project, for the model's full context.

    The same checks as the tools: inside the project, .py only, at most MAX_FILE_BYTES.
    Returns None when the file may not be read; the tools then report the reason.
    """
    if not isinstance(file_path, str):
        return None
    path = resolve_in_project(file_path)
    if path is None or path.suffix.lower() != ".py" or not path.is_file():
        return None
    if path.stat().st_size > config.MAX_FILE_BYTES:
        return None
    return path.read_bytes().decode("utf-8", errors="replace")


def copy_folder(copy_id):
    """The folder of copy_id, or None if it is not a copy folder of the current run (or of WORK_DIR)."""
    if not isinstance(copy_id, str) or not COPY_ID.match(copy_id):
        return None
    parent = run_folder().resolve()
    folder = (parent / copy_id).resolve()
    if folder.parent != parent or not folder.is_dir():
        return None
    return folder


def read_meta(copy_id):
    folder = copy_folder(copy_id)
    if folder is None:
        return None, None
    return folder, json.loads((folder / META_FILE).read_text(encoding="utf-8"))


def remove_copy(copy_id):
    """Delete the folder of copy_id. Refuses anything that copy_folder does not accept."""
    folder = copy_folder(copy_id)
    if folder is None:
        return False
    shutil.rmtree(folder)
    return True


def remove_stale_copies(max_age=None):
    """Remove copy folders (run-<id>) and review run folders (<run_id>) in WORK_DIR
    older than max_age seconds. Returns their names. Nothing else is touched."""
    max_age = config.STALE_RUN_SECONDS if max_age is None else max_age
    work_dir = Path(config.WORK_DIR).resolve()
    if not work_dir.is_dir():
        return []
    cutoff = time.time() - max_age
    removed = []
    for path in sorted(work_dir.iterdir()):
        ours = COPY_ID.match(path.name) or RUN_ID.match(path.name)
        if ours and path.is_dir() and path.resolve().parent == work_dir and path.stat().st_mtime < cutoff:
            shutil.rmtree(path)
            removed.append(path.name)
    return removed
