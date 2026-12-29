"""Short notes about a weakness, from the files in knowledge/ (RAG: search first, then ask the model).

This is the application's code, not an agent's tool: no model chooses what to search for.
Each section of a file (problem, fix, safe) is one chunk, for example cwe-89/fix.

There are two steps, because a score alone is not enough:
1. search() orders the chunks by BM25: shared words, where a rare word counts more.
2. find_notes() takes the best chunk of each section the agent needs, and drops it if its file
   does not name a rule of the finding. Some chunk almost always shares a word with the finding,
   so without this step a weakness that has no note would get the note of another weakness.
"""

import math
import re
from collections import Counter
from functools import lru_cache

import config
from tools.findings import rule_names

# The sections each agent needs: the pen_tester judges a finding, the developer fixes it.
SECTIONS = {"judge": ("problem", "safe"), "fix": ("fix",)}

# The usual BM25 constants: how fast a repeated word stops adding, and how much a long chunk loses.
K1 = 1.5
B = 0.75


def find_notes(finding, purpose):
    """One chunk for each section of this purpose, "judge" or "fix". An empty list means: no note.

    If the best chunk of a section is about another rule, that section has no note. The second
    best is never taken instead: the search did not find this weakness.
    The evidence is code under review, so it is untrusted. It can change the order, and so make
    us lose a note, but it can never bring in a note about another rule: the names of the rules
    come from our tools."""
    rules = rule_names(finding)
    return [chunk for chunk in best_chunks(finding, purpose) if rules & set(chunk["rules"])]


def best_chunks(finding, purpose):
    """The best chunk of each section by score only, whatever it is about. Never give these to an agent:
    find_notes checks them first. experiments/retrieval_eval.py compares the two."""
    query = " ".join([finding["cwe"], *sorted(rule_names(finding)), finding.get("message", ""), finding["evidence"]])
    found = search(query, len(load_chunks()))
    best = [next((chunk for chunk in found if chunk["id"].endswith(f"/{section}")), None)
            for section in SECTIONS[purpose]]
    return [chunk for chunk in best if chunk]


def search(query, k):
    """The k chunks with the highest BM25 score, the best first. A chunk with no shared word is left out."""
    chunks = load_chunks()
    texts = [words(f"{chunk['title']} {chunk['text']}") for chunk in chunks]
    average = sum(len(text) for text in texts) / len(texts)
    scored = []
    for chunk, text in zip(chunks, texts):
        counts = Counter(text)
        score = 0
        for word in sorted(set(words(query)) & set(text)):  # sorted: the same sum in every run
            having = sum(word in other for other in texts)
            rare = math.log(1 + (len(texts) - having + 0.5) / (having + 0.5))
            length = 1 - B + B * len(text) / average
            score += rare * counts[word] * (K1 + 1) / (counts[word] + K1 * length)
        if score > 0:
            scored.append((score, chunk))
    scored.sort(key=lambda pair: -pair[0])  # equal scores keep the order of the files
    return [chunk for _, chunk in scored[:k]]


def words(text):
    """Lower-case words and numbers: "shell=True" gives shell and true, "CWE-89" gives cwe and 89."""
    return re.findall(r"[a-z0-9]+", text.lower())


@lru_cache
def load_chunks():
    """Every chunk of every file. The files are read once, in the order of their names."""
    return [chunk for path in sorted(config.KNOWLEDGE_DIR.glob("*.md")) for chunk in read_file(path)]


def read_file(path):
    """The chunks of one file: a title, the lines "- source:", "- checked:" and "- rules:", then the sections."""
    head, *sections = path.read_text(encoding="utf-8").split("\n## ")
    title = head.splitlines()[0].removeprefix("# ")
    fields = dict(line.removeprefix("- ").split(": ", 1) for line in head.splitlines() if line.startswith("- "))
    chunks = []
    for section in sections:
        name, text = section.split("\n", 1)
        chunks.append({
            "id": f"{path.stem}/{name}",
            "title": title,
            "source": fields["source"],
            "checked": fields["checked"],
            "rules": fields["rules"].split(", "),
            "text": " ".join(text.split()),
        })
    return chunks
