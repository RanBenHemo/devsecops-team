"""scripts/draw_graph.py, without the network: the PNG drawing itself is replaced by a fake."""

import sys

from langchain_core.runnables.graph import Graph

import config

sys.path.insert(0, str(config.PROJECT_ROOT / "scripts"))
import draw_graph  # noqa: E402


def test_the_team_graph_has_every_node():
    text = draw_graph.team_graph().draw_mermaid()

    for node in ("scan", "next_finding", "develop", "verify", "report"):
        assert f"{node}({node})" in text


def test_draw_graph_saves_the_png_it_got(tmp_path, monkeypatch):
    monkeypatch.setattr(Graph, "draw_mermaid_png", lambda self, **kwargs: b"\x89PNG fake")

    path = draw_graph.draw_graph(tmp_path / "graph.png")

    assert path.read_bytes() == b"\x89PNG fake"


def test_main_prints_the_mermaid_text_when_drawing_fails(monkeypatch, capsys):
    def no_network(self, **kwargs):
        raise ConnectionError("no network")
    monkeypatch.setattr(Graph, "draw_mermaid_png", no_network)

    assert draw_graph.main() == 1
    out, err = capsys.readouterr()
    assert "scan(scan)" in out
    assert "ConnectionError" in err
