"""A small client for OpenAI-compatible chat APIs (Groq and others).

The transport (the function that really sends HTTP) can be replaced, so tests
use a fake one and never call the real API. Errors carry only a short code,
never the API key or the answer body.

Retries are an application rule, not the model's choice: only a timeout or a
temporary server status is retried, at most twice.
"""

import json
import os
import socket
import time
import urllib.error
import urllib.request

import config

# Used when the provider's model_env variable is not set.
DEFAULT_MODELS = {
    "groq": "openai/gpt-oss-120b",
    # The bigger Flash models timed out or returned 503 when tested; flash-lite answered in ~1.5s.
    "gemini": "gemini-3.1-flash-lite",
    # A free model from a third family (NVIDIA), so the tester does not share the developer's blind spots.
    # Two earlier defaults were removed and return 404: cohere/north-mini-code:free (step M5) and
    # nvidia/nemotron-3-ultra-550b-a55b:free (24.12.2026).
    # Free OpenRouter models come and go; OPENROUTER_MODEL in .env picks another one.
    "openrouter": "nvidia/nemotron-3.5-lightning:free",
}

# Statuses that may pass if we wait (rate limit, server trouble). 400/401/403/404 never do.
RETRY_STATUSES = {429, 500, 502, 503, 504}
# Seconds to wait before retry 1 and retry 2.
RETRY_WAITS = (2, 6)
# A Retry-After header is followed, but never longer than this.
MAX_RETRY_AFTER = 20

# A rough size of text, used only when the answer does not say how many tokens the request took.
CHARS_PER_TOKEN = 4
# provider -> (when its last request ended, seconds to wait after it). Shared by every client of the
# process: the limit belongs to the account, and each review of an evaluation makes new clients.
token_gaps = {}


class LLMError(Exception):
    """A model call failed. code is one of:
    missing_api_key, http_error, timeout, bad_response, run_deadline, request_cap."""

    def __init__(self, code, status=None):
        self.code = code
        self.status = status
        super().__init__(f"{code} ({status})" if status else code)


READ_CHUNK = 65536


def urllib_transport(url, headers, body, timeout):
    """Send one POST request. Returns (status, text, retry_after). Raises TimeoutError.

    retry_after is the raw Retry-After header of an error answer, or None.
    """
    return http_post(url, headers, body, timeout)


def http_post(url, headers, body, timeout, urlopen=urllib.request.urlopen, clock=time.monotonic):
    """The real HTTP call behind urllib_transport. urlopen and clock can be replaced in tests.

    timeout is a hard deadline for the whole request. The socket timeout alone
    only limits each read, so a server that sends a byte now and then could
    keep the request open forever.
    """
    deadline = clock() + timeout
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, read_until(response, deadline, clock), None
    except urllib.error.HTTPError as e:
        return e.code, "", e.headers.get("Retry-After")
    except urllib.error.URLError as e:
        if isinstance(e.reason, (TimeoutError, socket.timeout)):
            raise TimeoutError() from None
        return 0, "", None


def read_until(response, deadline, clock):
    """Read the body in chunks. Raises TimeoutError once the clock passes the deadline."""
    chunks = []
    while True:
        if clock() > deadline:
            raise TimeoutError()
        chunk = response.read1(READ_CHUNK)  # returns as soon as some bytes arrive
        if not chunk:
            return b"".join(chunks).decode("utf-8")
        chunks.append(chunk)


def real_sleep(seconds):
    time.sleep(seconds)


def retry_wait(retry, retry_after):
    """Seconds to wait before retry number `retry` (1 or 2)."""
    try:
        seconds = float(retry_after)
    except (TypeError, ValueError):
        # No header, or a date instead of seconds: use our own wait.
        return RETRY_WAITS[retry - 1]
    return min(max(seconds, 0), MAX_RETRY_AFTER)


def trailing_json(text):
    """The JSON object that ends text, as text, or None. Words before it are ignored."""
    if not isinstance(text, str):
        return None
    text = text.rstrip()
    decoder = json.JSONDecoder()
    for start in (i for i, char in enumerate(text) if char == "{"):
        try:
            value, end = decoder.raw_decode(text, start)
        except ValueError:
            continue
        if end == len(text) and isinstance(value, dict):
            return text[start:]
    return None


def choose_answer(content, reasoning):
    """The answer text to parse: the content, or the action that ends the reasoning.

    gpt-oss on Groq sometimes writes its action at the end of the "reasoning" field:
    - with empty content (seen in step 6);
    - or with a tool call there, and then content written as if that tool had
      already run, from a result it imagined (seen in step M5). The tool call it
      really chose is the one in the reasoning, so it comes first.
    Only a JSON object that ends the reasoning is used; the agent still checks it
    like any other action.
    """
    from_reasoning = trailing_json(reasoning)
    if not content or not content.strip():
        return from_reasoning or content
    if from_reasoning and json.loads(from_reasoning).get("kind") == "tool":
        return from_reasoning
    return content


def tokens_used(text, estimate):
    """The tokens the provider counted ("usage" in its answer), or the estimate when it gave none."""
    try:
        return int(json.loads(text)["usage"]["total_tokens"])
    except (ValueError, KeyError, TypeError):
        return estimate


class LLMClient:
    def __init__(self, provider, transport=None, timeout=config.HTTP_TIMEOUT, sleep=None, clock=None,
                 model_env=None):
        self.provider = provider
        self.spec = config.PROVIDERS[provider]
        # The variable that may name another model. The single agent passes SOLO_MODEL, so the
        # model of a team agent (GROQ_MODEL, ...) never changes the single agent's model.
        self.model_env = model_env or self.spec["model_env"]
        self.transport = transport or urllib_transport
        self.timeout = timeout
        # sleep and clock can be replaced, so tests never really wait.
        self.sleep = sleep or real_sleep
        self.clock = clock or time.monotonic
        self.min_interval = config.MIN_REQUEST_INTERVAL.get(provider, 0.0)
        self.last_request_end = None
        # The retries of the last chat() call: [{"attempt": 1, "status": 503}, ...]
        self.retries = []
        # The run's Deadline, set by the agent. None means no run limit.
        self.deadline = None
        # Real requests sent by this client (one client per model per run), and the cap.
        self.requests = 0
        self.max_requests = config.MAX_REQUESTS_PER_RUN.get(provider)

    @property
    def model(self):
        return os.environ.get(self.model_env) or DEFAULT_MODELS[self.provider]

    def chat(self, messages):
        """Send the messages and return the answer text."""
        self.retries = []
        key = os.environ.get(self.spec["key_env"])
        if not key:
            raise LLMError("missing_api_key")

        url = self.spec["base_url"] + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "devsecops-team/1.0",
        }
        body = json.dumps({
            "model": self.model,
            "messages": messages,
            "temperature": 0,
        }).encode("utf-8")

        estimate = sum(len(message["content"]) for message in messages) / CHARS_PER_TOKEN
        text = self.send_with_retries(url, headers, body, estimate)
        try:
            message = json.loads(text)["choices"][0]["message"]
            content = message["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise LLMError("bad_response") from None
        content = choose_answer(content, message.get("reasoning"))
        if not isinstance(content, str):
            raise LLMError("bad_response")
        return content

    def send_with_retries(self, url, headers, body, estimated_tokens=0):
        """Send the request, retrying a timeout or a temporary status at most twice.
        Returns the answer text, or raises the LLMError of the last attempt."""
        for attempt in range(1, len(RETRY_WAITS) + 2):
            self.wait_for_gap()
            timeout = self.timeout
            if self.deadline is not None:
                if self.deadline.passed():
                    raise LLMError("run_deadline")
                timeout = min(timeout, self.deadline.remaining())  # never wait past the run deadline
            if self.max_requests is not None and self.requests >= self.max_requests:
                raise LLMError("request_cap")
            self.requests += 1
            text, retry_after = "", None
            try:
                status, text, retry_after = self.transport(url, headers, body, timeout)
                error = None if status == 200 else LLMError("http_error", status)
            except TimeoutError:
                error = LLMError("timeout")
            self.last_request_end = self.clock()
            per_minute = config.TOKENS_PER_MINUTE.get(self.provider)
            if per_minute:
                seconds = tokens_used(text, estimated_tokens) * 60 / per_minute
                token_gaps[self.provider] = (self.last_request_end, seconds)

            if error is None:
                return text
            can_retry = error.code == "timeout" or error.status in RETRY_STATUSES
            if not can_retry or attempt > len(RETRY_WAITS):
                raise error
            wait = retry_wait(attempt, retry_after)
            if self.deadline is not None and wait >= self.deadline.remaining():
                raise error  # no time left for another attempt
            self.retries.append({"attempt": attempt, "status": error.status or error.code})
            self.sleep(wait)

    def wait_for_gap(self):
        """Keep min_interval seconds between two requests of this client, and stay under the
        provider's tokens per minute, whichever takes longer."""
        gaps = [token_gaps[self.provider]] if self.provider in token_gaps else []
        if self.last_request_end is not None:
            gaps.append((self.last_request_end, self.min_interval))
        now = self.clock()
        wait = max((end + seconds - now for end, seconds in gaps), default=0)
        if wait > 0:
            self.sleep(wait)
