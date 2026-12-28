"""The trace file of one review run (main.py review --trace-out <path>), step M6.

The file is one JSON object: the run_id, the model mode and a list of lines. Every
line also carries the run_id, so lines from two runs can never be mixed up.
A line is one of:

  graph  a graph node started (scan, next_finding, develop, verify, report)
  step   one agent step: the action, the tool and its arguments, every attempt,
         the decision, latency_ms and a short summary of the result
  end    an agent run ended, with its stop status (final, clarify, ...)
  report the run ended, with the report status and the card statuses

What is never written: keys (the models never see them), long tool output (it
can hold paths outside the project), and the arguments of a rejected call (they
were not checked, so they may hold anything).
"""

import json
from pathlib import Path

SHORT_TEXT = 120  # longer strings in a result are left out; a model's text is cut to this


# The header of a real-model trace says so, because no test can reproduce it.
REAL_MODEL_NOTE = ("REAL-MODEL RUN: every agent asked its LLM provider. Another run can take "
                   "other steps, so no test compares this file with a new run.")


class TraceRecorder:
    def __init__(self, run_id, model, simulate_transient=None, context_mode=None, team="team"):
        self.run_id, self.model, self.simulate_transient = run_id, model, simulate_transient
        self.context_mode = context_mode
        self.team = team  # "single": one agent did all the work (solo_flow.py)
        self.lines = []

    def _add(self, kind, **fields):
        self.lines.append({"run_id": self.run_id, "kind": kind, **fields})

    def graph(self, event):
        self._add("graph", node=event["graph"], finding_id=event["finding_id"], attempt=event["attempt"])

    def step(self, agent, finding_id, entry):
        action = entry.get("action")
        line = {"agent": agent, "finding_id": finding_id, "step": entry["step"]}
        if not isinstance(action, dict):  # the model could not be reached, or the deadline passed
            self._add("step", **line, action=None, error=entry.get("error"))
            return
        line["action"] = action.get("kind")
        if action.get("kind") != "tool":
            if "decision" in entry:  # a question or an answer the application refused
                line["decision"] = entry["decision"]
            self._add("step", **line, result=_short(action.get("text")))
            return
        attempts = entry.get("attempts", [])
        executed = entry.get("decision") == "executed"
        line.update(tool=action.get("name"),
                    args=action.get("args") if executed else "not shown: the call was rejected",
                    attempts=attempts, decision=entry.get("decision"),
                    latency_ms=sum(a["latency_ms"] for a in attempts))
        if "observation" in entry:
            line["result"] = summarize(entry["observation"])
        self._add("step", **line)

    def end(self, agent, finding_id, status):
        self._add("end", agent=agent, finding_id=finding_id, status=status)

    def report(self, report):
        cards = [{"id": card["id"], "status": card["status"]} for card in report["cards"]]
        self._add("report", status=report["status"], cards=cards, not_done=report["not_done"])

    def write(self, path):
        """Write the file: the header, then one line per trace line (still one valid JSON object)."""
        header = {"run_id": self.run_id, "model": self.model, "simulate_transient": self.simulate_transient}
        if self.model == "llm":
            header.update(note=REAL_MODEL_NOTE, context_mode=self.context_mode)
        if self.team != "team":  # the team traces saved before this step have no team field
            header["team"] = self.team
        rows = ",\n".join("    " + json.dumps(line, ensure_ascii=False) for line in self.lines)
        text = json.dumps(header, ensure_ascii=False)[:-1] + ',\n  "lines": [\n' + rows + "\n  ]\n}\n"
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def summarize(observation):
    """A short summary of a tool result: yes/no values, numbers, short words and list sizes."""
    if not observation.get("ok"):
        return {"ok": False, "error": observation.get("error"), "retryable": observation.get("retryable")}
    summary = {}
    for key, value in observation.items():
        if isinstance(value, (bool, int)) or value is None:
            summary[key] = value
        elif isinstance(value, list):
            summary[key] = len(value)  # for example the number of findings
        elif isinstance(value, str) and len(value) <= 40 and "\n" not in value:
            summary[key] = value
    return summary


def _short(text):
    if not isinstance(text, str):
        return None
    return text if len(text) <= SHORT_TEXT else text[:SHORT_TEXT] + "..."


def structure(trace):
    """What must stay the same between two runs of the same command: kinds, agents, tools,
    decisions, statuses and attempt outcomes. Times, run ids and copy ids are left out."""
    shape = []
    for line in trace["lines"]:
        item = {key: line.get(key) for key in ("kind", "node", "agent", "finding_id", "step", "action",
                                               "tool", "decision", "status", "cards")}
        if "attempts" in line:
            item["attempts"] = [a.get("error", "ok") for a in line["attempts"]]
        shape.append(item)
    return {"model": trace["model"], "simulate_transient": trace["simulate_transient"], "lines": shape}
