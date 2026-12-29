"""Project-wide settings."""

import os
from pathlib import Path

# The folder that contains this file. Tools may only touch files inside it.
PROJECT_ROOT = Path(__file__).resolve().parent

# How many decisions an agent may make before we stop it.
MAX_STEPS = 4

# The developer gets a fresh budget for each finding it fixes.
DEVELOPER_MAX_STEPS = 5

# The tester gets a fresh budget for each proposal it checks.
TESTER_MAX_STEPS = 4

# The single agent (agents/solo.py) gets this budget for each run: the scan, each fix, each check.
SOLO_MAX_STEPS = 5

# Seconds for one Bandit scan of one file.
BANDIT_TIMEOUT = 30

# A tool that fails with a temporary error (tools/errors.py) runs at most this many times in all.
# Every attempt costs the agent one step of its budget (lesson 4).
MAX_ATTEMPTS = 3

# Files larger than this are not analyzed.
MAX_FILE_BYTES = 200_000

# What the pen_tester's LLM sees in each step (main.py --context, experiments/context_compare.py):
#   full    - every earlier step in full, and the whole file under review
#   reduced - the task, the last step only, and the five lines around each finding
CONTEXT_MODES = ("full", "reduced")
CONTEXT_MODE = "full"
# In full mode a longer file is not sent; the model then sees only the context of each finding.
MAX_WHOLE_FILE_CHARS = 20_000

# Seconds to wait for a model API answer: a hard limit for the whole request.
HTTP_TIMEOUT = 30

# Seconds for a whole main.py run. After that no agent starts another step.
RUN_DEADLINE_SECONDS = 300
# The team run (main.py review) may take longer: up to 3 attempts per finding.
REVIEW_DEADLINE_SECONDS = 600
# The single agent (--team single) sends every request to one provider, so the token pacing below
# slows it down: about 27 seconds per request on Groq. bandit_cases.py takes about 33 requests
# (15 minutes), and login.py with 3 attempts per finding about 57 (26 minutes).
SOLO_REVIEW_DEADLINE_SECONDS = 1800

# When main.py review has no usable file, the graph asks the human (interrupt) at most this
# many times in one run. After that the run ends in a controlled way, with an error report.
MAX_QUESTIONS = 3

# At most this many requests to a provider in one run (OpenRouter's free tier has about 50 a day).
MAX_REQUESTS_PER_RUN = {"openrouter": 20}

# Decision cards of main.py review are written here (git-ignored).
REPORTS_DIR = PROJECT_ROOT / "reports"

# Run folders in WORK_DIR older than this are left over from a stopped run and removed on start.
STALE_RUN_SECONDS = 3600

# The tester's patched copies live in run-<id> folders here (git-ignored).
WORK_DIR = PROJECT_ROOT / ".work"

# The behavior tests of each sample, and how long one pytest run may take.
BEHAVIOR_DIR = PROJECT_ROOT / "samples" / "behavior"
BEHAVIOR_TIMEOUT = 30

# Our notes about weaknesses (tools/knowledge.py).
KNOWLEDGE_DIR = PROJECT_ROOT / "knowledge"

# OpenAI-compatible model providers. Keys and model names come from the environment.
PROVIDERS = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "key_env": "GROQ_API_KEY",
        "model_env": "GROQ_MODEL",
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "key_env": "GEMINI_API_KEY",
        "model_env": "GEMINI_MODEL",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "key_env": "OPENROUTER_API_KEY",
        "model_env": "OPENROUTER_MODEL",
    },
}

# Minimum seconds between two requests to the same provider (Gemini's free tier is easy to overload).
MIN_REQUEST_INTERVAL = {"gemini": 4.0, "groq": 0.0, "openrouter": 3.0}

# Tokens per minute we allow ourselves: after a request, the client waits in proportion to its tokens.
# Groq's free plan allows 8,000 (and 10 requests) per minute for gpt-oss-120b, for the whole account.
# 6,000 leaves room for the next request, whose size is not known yet.
TOKENS_PER_MINUTE = {"groq": 6000}

# Which provider each agent uses.
AGENT_PROVIDER = {
    "pen_tester": "groq",
    "developer": "gemini",
    "tester": "openrouter",
}

# The single agent's provider when SOLO_PROVIDER in .env is empty (SOLO_MODEL picks another model).
# Groq's default model is the strongest of our three, so the single agent is not handicapped.
SOLO_PROVIDER = "groq"


def load_env(path):
    """Copy KEY=VALUE lines from a .env file into os.environ.

    Values that are already set in the environment win. Values are never printed.
    """
    path = Path(path)
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


load_env(PROJECT_ROOT / ".env")
