import json

import pytest

from models.llm_adapter import LLMClient, LLMError

FAKE_KEY = "fake-key-for-tests-123"


def answer(content):
    return json.dumps({"choices": [{"message": {"content": content}}]})


class FakeTransport:
    def __init__(self, status=200, text=answer("hi"), error=None):
        self.status, self.text, self.error = status, text, error
        self.calls = []

    def __call__(self, url, headers, body, timeout):
        self.calls.append({"url": url, "headers": headers, "body": json.loads(body)})
        if self.error:
            raise self.error
        return self.status, self.text, None


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", FAKE_KEY)
    monkeypatch.delenv("GROQ_MODEL", raising=False)


def test_chat_sends_an_openai_style_request(key):
    transport = FakeTransport()

    reply = LLMClient("groq", transport).chat([{"role": "user", "content": "hello"}])

    call = transport.calls[0]
    assert reply == "hi"
    assert call["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert call["headers"]["Authorization"] == f"Bearer {FAKE_KEY}"
    assert call["body"]["temperature"] == 0
    assert call["body"]["messages"] == [{"role": "user", "content": "hello"}]


def test_gemini_url_and_key_are_joined_correctly(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    transport = FakeTransport()

    LLMClient("gemini", transport).chat([])

    call = transport.calls[0]
    assert call["url"] == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert call["headers"]["Authorization"] == f"Bearer {FAKE_KEY}"
    assert call["body"]["model"] == "gemini-3.1-flash-lite"


def test_every_agent_has_a_default_model():
    import config
    from models.llm_adapter import DEFAULT_MODELS

    for provider in config.AGENT_PROVIDER.values():
        assert provider in DEFAULT_MODELS


def test_model_env_overrides_the_default(key, monkeypatch):
    monkeypatch.setenv("GROQ_MODEL", "some-other-model")
    transport = FakeTransport()

    LLMClient("groq", transport).chat([])

    assert transport.calls[0]["body"]["model"] == "some-other-model"


def test_missing_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    transport = FakeTransport()

    with pytest.raises(LLMError) as error:
        LLMClient("groq", transport).chat([])

    assert error.value.code == "missing_api_key"
    assert transport.calls == []


@pytest.mark.parametrize("transport, code", [
    (FakeTransport(status=401, text="bad key " + FAKE_KEY), "http_error"),
    (FakeTransport(error=TimeoutError()), "timeout"),
    (FakeTransport(text="not json"), "bad_response"),
    (FakeTransport(text=json.dumps({"choices": []})), "bad_response"),
    (FakeTransport(text=answer(None)), "bad_response"),
])
def test_errors_have_a_clear_code_and_no_key(key, transport, code):
    with pytest.raises(LLMError) as error:
        LLMClient("groq", transport).chat([])

    assert error.value.code == code
    assert FAKE_KEY not in str(error.value)


def reasoning_answer(content, reasoning):
    return json.dumps({"choices": [{"message": {"content": content, "reasoning": reasoning}}]})


ACTION = '{"kind": "tool", "name": "analyze_code", "args": {"file_path": "samples/login.py"}}'


@pytest.mark.parametrize("content", ["", None])
def test_empty_content_uses_the_json_that_ends_the_reasoning(key, content):
    # What gpt-oss on Groq really returned: the action at the end of the reasoning, and no content.
    transport = FakeTransport(text=reasoning_answer(content, "We need to first call analyze_code." + ACTION))

    assert LLMClient("groq", transport).chat([]) == ACTION


@pytest.mark.parametrize("reasoning", [
    "I will call analyze_code and then decide.",       # no JSON at all
    ACTION + " Then I will check the result.",         # the JSON does not end the reasoning
    "Maybe [1, 2]",                                    # JSON, but not an object
])
def test_reasoning_without_a_final_json_object_is_not_used(key, reasoning):
    assert LLMClient("groq", FakeTransport(text=reasoning_answer("", reasoning))).chat([]) == ""


def test_a_tool_call_that_ends_the_reasoning_wins_over_the_content(key):
    # Step M5, what gpt-oss on Groq really returned: the tool call it chose at the end of
    # the reasoning, and content written as if that tool had already run.
    final = '{"kind": "final", "text": "done", "report": {"findings": []}}'
    transport = FakeTransport(text=reasoning_answer(final, "We need to call analyze_code tool." + ACTION))

    assert LLMClient("groq", transport).chat([]) == ACTION


@pytest.mark.parametrize("reasoning", [
    'I will answer. {"kind": "clarify", "text": "draft"}',  # the reasoning ends with an action that is not a tool call
    "thinking " + ACTION + " and then final.",               # the tool call does not end the reasoning
    "no JSON here",
    None,
])
def test_otherwise_the_content_wins(key, reasoning):
    transport = FakeTransport(text=reasoning_answer('{"kind": "clarify", "text": "?"}', reasoning))

    assert LLMClient("groq", transport).chat([]) == '{"kind": "clarify", "text": "?"}'


def test_http_error_keeps_only_the_status(key):
    with pytest.raises(LLMError) as error:
        LLMClient("groq", FakeTransport(status=429, text="slow down")).chat([])

    assert str(error.value) == "http_error (429)"


# ---------- retries (an application rule) and the request gap ----------

class SequenceTransport:
    """Answers each call with the next item: (status, text, retry_after) or an exception."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = 0

    def __call__(self, url, headers, body, timeout):
        self.calls += 1
        item = self.answers.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeSleep:
    def __init__(self):
        self.waits = []

    def __call__(self, seconds):
        self.waits.append(seconds)


OK = (200, answer("hi"), None)


def test_retry_then_success(key):
    transport, sleep = SequenceTransport((503, "", None), OK), FakeSleep()
    client = LLMClient("groq", transport, sleep=sleep)

    assert client.chat([]) == "hi"
    assert transport.calls == 2
    assert sleep.waits == [2]
    assert client.retries == [{"attempt": 1, "status": 503}]


def test_timeout_and_429_are_retried_with_growing_waits(key):
    transport, sleep = SequenceTransport(TimeoutError(), (429, "", None), OK), FakeSleep()
    client = LLMClient("groq", transport, sleep=sleep)

    assert client.chat([]) == "hi"
    assert sleep.waits == [2, 6]
    assert client.retries == [{"attempt": 1, "status": "timeout"}, {"attempt": 2, "status": 429}]


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_client_errors_are_not_retried(key, status):
    transport, sleep = SequenceTransport((status, "", None), OK), FakeSleep()
    client = LLMClient("groq", transport, sleep=sleep)

    with pytest.raises(LLMError) as error:
        client.chat([])

    assert str(error.value) == f"http_error ({status})"
    assert transport.calls == 1
    assert sleep.waits == []
    assert client.retries == []


@pytest.mark.parametrize("failure, message", [
    ((503, "", None), "http_error (503)"),
    (TimeoutError(), "timeout"),
])
def test_gives_up_after_two_retries_with_the_same_error(key, failure, message):
    transport, sleep = SequenceTransport(failure, failure, failure, OK), FakeSleep()
    client = LLMClient("groq", transport, sleep=sleep)

    with pytest.raises(LLMError) as error:
        client.chat([])

    assert str(error.value) == message
    assert transport.calls == 3
    assert sleep.waits == [2, 6]
    assert [r["attempt"] for r in client.retries] == [1, 2]


@pytest.mark.parametrize("retry_after, wait", [
    ("10", 10.0),
    ("60", 20),                              # capped
    ("Wed, 21 Oct 2026 07:28:00 GMT", 2),    # a date, not seconds: our own wait
])
def test_retry_after_header(key, retry_after, wait):
    sleep = FakeSleep()
    client = LLMClient("groq", SequenceTransport((429, "", retry_after), OK), sleep=sleep)

    client.chat([])

    assert sleep.waits == [wait]


def test_gemini_keeps_a_gap_between_requests(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    now = [100.0]
    sleep = FakeSleep()
    client = LLMClient("gemini", SequenceTransport(OK, OK), sleep=sleep, clock=lambda: now[0])

    client.chat([])
    now[0] += 1.5
    client.chat([])

    assert sleep.waits == [2.5]  # 4 seconds gap, 1.5 already passed


def test_groq_has_no_gap(key):
    sleep = FakeSleep()
    client = LLMClient("groq", SequenceTransport(OK, OK), sleep=sleep)

    client.chat([])
    client.chat([])

    assert sleep.waits == []


# ---------- tokens per minute (Groq's free plan: 8,000) ----------

class MovingClock:
    """A clock that moves only when a client sleeps or a request takes time."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def groq_client(clock, transport):
    return LLMClient("groq", transport, sleep=clock.sleep, clock=clock)


def usage_answer(tokens):
    return json.dumps({"choices": [{"message": {"content": "hi"}}], "usage": {"total_tokens": tokens}})


def test_groq_waits_in_proportion_to_the_tokens_it_used(key):
    clock, sleep = MovingClock(), FakeSleep()
    client = LLMClient("groq", SequenceTransport((200, usage_answer(1500), None), OK), sleep=sleep, clock=clock)

    client.chat([])
    clock.now += 4
    client.chat([])

    assert sleep.waits == [11]  # 1,500 tokens at 6,000 a minute are 15 seconds, 4 already passed


def test_without_usage_the_tokens_are_estimated_from_the_characters(key):
    clock, sleep = MovingClock(), FakeSleep()
    client = LLMClient("groq", SequenceTransport(OK, OK), sleep=sleep, clock=clock)

    client.chat([{"role": "user", "content": "x" * 2400}])
    client.chat([])

    assert sleep.waits == [6]  # 2,400 characters are about 600 tokens


def test_reviews_in_a_row_stay_under_groqs_limits(key):
    # The biggest scan of the evaluation (bandit_cases.py), again and again, with a NEW client for each
    # review. Tokens: its characters / 4, and 600 more for the answer and the reasoning.
    clock, sent = MovingClock(), []
    sizes = [chars // 4 + 600 for chars in (3498, 3660, 5886)]

    def transport(url, headers, body, timeout):
        tokens = sizes[len(sent) % 3]
        sent.append((clock.now, tokens))
        clock.now += 1
        return 200, usage_answer(tokens), None

    for _ in range(10):
        client = groq_client(clock, transport)
        for _ in range(3):
            client.chat([])

    for start, _ in sent:
        minute = [tokens for at, tokens in sent if start <= at < start + 60]
        assert sum(minute) <= 8000 and len(minute) <= 10


def test_after_a_429_both_retry_after_and_the_token_gap_are_kept(key):
    clock, times = MovingClock(), []
    answers = [(429, "", "10"), OK]

    def transport(url, headers, body, timeout):
        times.append(clock.now)
        return answers.pop(0)

    groq_client(clock, transport).chat([{"role": "user", "content": "x" * 6000}])

    assert times[1] - times[0] == 15  # Retry-After says 10, but about 1,500 tokens need 15


def test_groqs_token_gap_does_not_slow_another_provider(key, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    clock, sleep = MovingClock(), FakeSleep()
    groq_client(clock, SequenceTransport((200, usage_answer(5000), None))).chat([])

    LLMClient("gemini", SequenceTransport(OK), sleep=sleep, clock=clock).chat([])

    assert sleep.waits == []


def test_openrouter_url_and_default_model(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_KEY)
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    transport = FakeTransport()

    LLMClient("openrouter", transport).chat([])

    call = transport.calls[0]
    assert call["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert call["body"]["model"].endswith(":free")


def test_the_default_tester_model_and_its_override(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_KEY)
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    default, other = FakeTransport(), FakeTransport()

    LLMClient("openrouter", default).chat([])
    monkeypatch.setenv("OPENROUTER_MODEL", "some/other-model:free")
    LLMClient("openrouter", other).chat([])

    assert default.calls[0]["body"]["model"] == "nvidia/nemotron-3.5-lightning:free"
    assert other.calls[0]["body"]["model"] == "some/other-model:free"


# ---------- a hard deadline for the whole request ----------

class FakeClock:
    def __init__(self, step=1.0):
        self.now, self.step = 0.0, step

    def __call__(self):
        self.now += self.step
        return self.now


class TrickleResponse:
    """A response that sends one byte per read and never ends (like a keep-alive space)."""
    status = 200

    def __init__(self, chunks=None):
        self.chunks = chunks
        self.reads = 0

    def read1(self, size):
        self.reads += 1
        if self.chunks is None:
            return b" "
        return self.chunks.pop(0) if self.chunks else b""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_a_trickling_response_hits_the_total_deadline():
    from models.llm_adapter import http_post

    response = TrickleResponse()
    with pytest.raises(TimeoutError):
        http_post("https://x", {}, b"{}", timeout=5, urlopen=lambda request, timeout: response, clock=FakeClock())

    assert response.reads < 10  # stopped after about 5 seconds of fake time, not forever


def test_a_body_in_chunks_is_joined():
    from models.llm_adapter import http_post

    response = TrickleResponse([b'{"a": ', b'"b"}'])
    status, text, retry_after = http_post("https://x", {}, b"{}", timeout=5,
                                          urlopen=lambda request, timeout: response, clock=FakeClock(0.1))

    assert (status, text, retry_after) == (200, '{"a": "b"}', None)


# ---------- requests per run ----------

def test_requests_are_counted_and_capped(monkeypatch):
    import config

    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_KEY)
    monkeypatch.setitem(config.MAX_REQUESTS_PER_RUN, "openrouter", 2)
    transport = FakeTransport()
    client = LLMClient("openrouter", transport)

    client.chat([])
    client.chat([])
    with pytest.raises(LLMError) as error:
        client.chat([])

    assert client.requests == 2
    assert error.value.code == "request_cap"
    assert len(transport.calls) == 2


def test_retries_count_as_requests(key):
    transport = FakeTransport(status=503)
    client = LLMClient("groq", transport, sleep=lambda s: None)

    with pytest.raises(LLMError):
        client.chat([])

    assert client.requests == 3
