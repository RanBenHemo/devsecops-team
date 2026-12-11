"""Draw the team graph (orchestrator.py) as a PNG, into docs/graph.png.

Run from the project root:
    .venv\\Scripts\\python.exe scripts/draw_graph.py      (Windows)
    python scripts/draw_graph.py                          (macOS / Linux / Colab)

LangGraph draws the PNG with draw_mermaid_png(). By default it sends the Mermaid text of the
graph (node names and edge labels only, no code and no keys) to the mermaid.ink service, so this
needs the network. If drawing fails, the script prints the Mermaid text and exits with 1.
The notebook falls back to the saved docs/graph.png, and then to the Mermaid text.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # so "import orchestrator" works when the script is run directly
    sys.path.insert(0, str(ROOT))

from agents.developer import Developer  # noqa: E402
from agents.pen_tester import PenTester  # noqa: E402
from agents.tester import Tester  # noqa: E402
from deadline import Deadline  # noqa: E402
from models.scripted import ScriptedDeveloperModel, ScriptedPenTesterModel, ScriptedTesterModel  # noqa: E402
from orchestrator import Orchestrator  # noqa: E402

GRAPH_PNG = ROOT / "docs" / "graph.png"


def team_graph():
    """The drawable graph of the team. Built with the scripted models: no key and no model call."""
    orchestrator = Orchestrator(PenTester(ScriptedPenTesterModel()), Developer(ScriptedDeveloperModel()),
                                Tester(ScriptedTesterModel()), Deadline(600))
    return orchestrator.graph.get_graph()


def agent_graph():
    """The drawable subgraph of one agent's loop (agents/agent_graph.py). Every agent has the
    same subgraph; only its model and its rules differ. Built with a scripted model."""
    return PenTester(ScriptedPenTesterModel()).graph.graph.get_graph()


def draw_graph(path=GRAPH_PNG):
    """Draw the graph as a PNG and save it at path. Returns the path. Raises if drawing fails."""
    png = team_graph().draw_mermaid_png()
    path = Path(path)
    path.write_bytes(png)
    return path


def main():
    try:
        path = draw_graph()
    except Exception as error:  # no network, or the service is down
        print(f"Could not draw the PNG ({type(error).__name__}). The Mermaid text:", file=sys.stderr)
        print(team_graph().draw_mermaid())
        return 1
    print(f"Saved {path.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
