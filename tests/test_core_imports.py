"""The core never imports an extension: without eval/ and extras/, main.py works the same.

The core is what both students explain line by line. The list is the one in docs/ARCHITECTURE.md.
"""

import ast

import config

CORE_FOLDERS = ("agents", "tools", "models")
EXTENSIONS = {"eval", "extras"}


def core_files():
    """Every .py file in the project root and in the core folders, so a new core file is checked too."""
    root = config.PROJECT_ROOT
    return sorted(root.glob("*.py")) + [path for folder in CORE_FOLDERS for path in sorted((root / folder).glob("*.py"))]


def imported(source):
    """The first name of every import in the code, also inside a function: "eval" for eval.run_eval."""
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def test_no_core_file_imports_an_extension():
    files = core_files()
    names = {path.name for path in files}
    assert {"main.py", "orchestrator.py", "reports.py", "registry.py", "scripted.py", "tester.py"} <= names

    for path in files:
        assert not imported(path.read_text(encoding="utf-8")) & EXTENSIONS, path.name


def test_the_check_sees_every_form_of_import():
    assert imported("import extras.sarif") == {"extras"}
    assert imported("from eval.run_eval import main") == {"eval"}
    assert imported("def f():\n    from extras import sarif") == {"extras"}
