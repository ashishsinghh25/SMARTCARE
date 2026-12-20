"""The call to Google Gemini, with a stand-in for the google-genai library (no network, no key).

The stand-in behaves like the real library: a client closes its connection when nothing refers to it
any more, and a closed client raises RuntimeError. That is what broke every online answer before.
"""
import itertools

import pytest

from app.config.settings import settings
from app.services import ai_service, integration_health


class _NotFound(Exception):
    """Like google.genai.errors.ClientError for a model name Google does not know (any more)."""

    code = 404


class _BadRequest(Exception):
    code = 400


class _Busy(Exception):
    """Like google.genai.errors.ServerError when the model is overloaded."""

    code = 503


class _LimitReached(Exception):
    """Like google.genai.errors.ClientError when the free daily limit of a model is used up."""

    code = 429


ANSWER = "Around 37 degrees Celsius is normal for most adults."


class _FakeModels:
    def __init__(self, owner):
        self.owner = owner

    def _request(self, model, contents, config):
        if self.owner["closed"]:
            raise RuntimeError("Cannot send a request, as the client has been closed.")
        if model in self.owner["gone"]:
            raise _NotFound(f"models/{model} is not found")
        thinking = config.thinking_config
        self.owner["attempts"].append((model, thinking.thinking_level.value if thinking else None))
        if thinking is not None and (model in self.owner["no_thinking"] or (model in self.owner["no_minimal"] and thinking.thinking_level.value == "MINIMAL")):
            raise _BadRequest("Thinking level is not supported for this model.")
        if self.owner["busy"]:
            self.owner["busy"].pop()
            raise _Busy("The model is overloaded. Please try again later.")
        if model in self.owner["used_up"]:
            raise _LimitReached("Quota exceeded for this model.")
        self.owner["calls"].append((model, contents, config.system_instruction))
        self.owner["configs"].append(config)

    def generate_content(self, model, contents, config):
        self._request(model, contents, config)
        return type("Answer", (), {"text": ANSWER})()

    def generate_content_stream(self, model, contents, config):
        # Like the real library: nothing is sent before the first piece is asked for.
        self._request(model, contents, config)
        for i, word in enumerate(ANSWER.split(" ")):
            if self.owner["break_after"] is not None and i == self.owner["break_after"]:
                raise _Busy("The connection was lost.")
            yield type("Piece", (), {"text": word if i == 0 else " " + word})()

    def list(self):
        self.owner["lists"].append(1)
        return [type("Model", (), {"name": f"models/{name}", "supported_actions": actions})() for name, actions in self.owner["available"]]


def _fake_client_class(state):
    class FakeClient:
        def __init__(self, api_key, http_options=None):
            assert api_key == "test-gemini-key"
            self._state = state | {"closed": False}
            self.models = _FakeModels(self._state)

        def close(self):
            self._state["closed"] = True

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

        def __del__(self):
            self.close()

    return FakeClient


@pytest.fixture
def gemini(monkeypatch):
    from google import genai

    state = {"calls": [], "gone": set(), "available": [], "lists": [], "no_thinking": set(), "no_minimal": set(), "configs": [], "busy": [], "used_up": set(), "break_after": None, "attempts": []}
    monkeypatch.setattr(settings, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(genai, "Client", _fake_client_class(state))
    monkeypatch.setattr(ai_service, "_found_model", None)
    monkeypatch.setattr(ai_service, "_listed_models", None)
    monkeypatch.setattr(ai_service, "_refused_levels", set())
    monkeypatch.setattr(ai_service, "_answers", ai_service.OrderedDict())
    monkeypatch.setattr(ai_service.time, "sleep", lambda seconds: None)
    integration_health.reset()
    return state


_numbers = itertools.count()


def _ask_new():
    """A question not asked before, so that the remembered answers do not stand in for Google."""
    return ai_service.answer(f"How can I sleep better, question {next(_numbers)}?", "en", "General Medicine")


def test_gemini_answers_when_the_library_closes_unreferenced_clients(gemini):
    result = ai_service.answer("What is a normal body temperature?", "en", "General Medicine")
    assert result["source"] == ai_service.SOURCE_GEMINI
    assert "37 degrees" in result["reply"]
    model, prompt, rules = gemini["calls"][0]
    assert model == settings.GEMINI_MODEL and "normal body temperature" in prompt and "Never state or suggest a diagnosis" in rules
    assert integration_health.last("ai")["ok"] is True


def test_chat_route_marks_gemini_answers(client, gemini):
    login = client.post("/api/auth/login", json={"identifier": "demo.patient@example.org", "password": "SmartCare@2026"})
    headers = {"Authorization": f"Bearer {login.get_json()['access_token']}"}
    res = client.post("/api/ai/chat", json={"message": "What is a normal body temperature?", "language": "en"}, headers=headers)
    body = res.get_json()
    assert res.status_code == 200 and body["source"] == "gemini" and body["emergency_escalation"] is False
    # Emergencies never go to the model.
    calls = len(gemini["calls"])
    res = client.post("/api/ai/chat", json={"message": "I have chest pain", "language": "en"}, headers=headers)
    assert res.get_json()["emergency_escalation"] is True and len(gemini["calls"]) == calls


def test_a_retired_model_is_replaced_by_the_fastest_model_of_the_key(gemini, monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-2.5-flash")
    gemini["gone"].add("gemini-2.5-flash")
    text_only = ["generateContent", "countTokens"]
    gemini["available"] = [
        ("gemini-3.5-flash-lite", text_only),
        ("gemini-3.8-flash", text_only),
        ("gemini-3.9-flash-preview-11-2026", text_only),
        ("gemini-3.8-flash-image", text_only),
        ("gemini-3.8-pro", text_only),
        ("gemini-embedding-001", ["embedContent"]),
        ("gemini-3.5-flash", text_only),
    ]
    first = ai_service.answer("What is a normal body temperature?", "en", "General Medicine")
    assert first["source"] == ai_service.SOURCE_GEMINI
    assert gemini["calls"][-1][0] == "gemini-3.5-flash-lite" and ai_service.current_model() == "gemini-3.5-flash-lite"
    assert integration_health.last("ai")["detail"].startswith("gemini-3.5-flash-lite answered in ")
    # The next question goes straight to the model that works, without asking Google for the list again.
    ai_service.answer("How much water should I drink?", "en", "General Medicine")
    assert len(gemini["lists"]) == 1 and gemini["calls"][-1][0] == "gemini-3.5-flash-lite"


def test_the_fastest_model_is_the_default(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    from app.config.settings import Settings

    assert Settings().GEMINI_MODEL == "gemini-3.5-flash-lite"


def test_without_any_usable_model_the_guide_answers_and_the_status_names_the_error(gemini):
    gemini["gone"].add(settings.GEMINI_MODEL)
    gemini["available"] = [("gemini-embedding-001", ["embedContent"])]
    result = ai_service.answer("What is a normal body temperature?", "en", "General Medicine")
    assert result["source"] == ai_service.SOURCE_GUIDE
    seen = integration_health.last("ai")
    assert seen["ok"] is False and "code 404" in seen["detail"]


def _level(config):
    return config.thinking_config.thinking_level.value if config.thinking_config else None


def test_gemini_3_flash_thinks_minimally_and_other_models_as_little_as_they_allow(gemini, monkeypatch):
    for model, expected in [("gemini-3.8-flash", "MINIMAL"), ("gemini-3.5-flash-lite", "MINIMAL"), ("gemini-3.8-pro", "LOW"), ("gemini-2.5-flash", None)]:
        monkeypatch.setattr(settings, "GEMINI_MODEL", model)
        _ask_new()
        assert _level(gemini["configs"][-1]) == expected, model

    # A model that refuses "minimal" is asked with "low"; one that refuses any setting, without it.
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.9-flash")
    gemini["no_minimal"].add("gemini-3.9-flash")
    assert _ask_new()["source"] == ai_service.SOURCE_GEMINI
    assert _level(gemini["configs"][-1]) == "LOW"
    gemini["no_thinking"].add("gemini-3.9-flash")
    assert _ask_new()["source"] == ai_service.SOURCE_GEMINI
    assert _level(gemini["configs"][-1]) is None


def test_a_refused_thinking_level_is_tried_only_once(gemini, monkeypatch):
    # gemini-3.8-flash refuses "minimal": only the first question pays for the refusal.
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.8-flash")
    gemini["no_minimal"].add("gemini-3.8-flash")
    _ask_new()
    assert gemini["attempts"] == [("gemini-3.8-flash", "MINIMAL"), ("gemini-3.8-flash", "LOW")]
    _ask_new()
    _ask_new()
    assert gemini["attempts"][2:] == [("gemini-3.8-flash", "LOW"), ("gemini-3.8-flash", "LOW")]


def test_gemini_3_models_keep_their_own_temperature(gemini, monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.5-flash-lite")
    _ask_new()
    assert gemini["configs"][-1].temperature is None
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-2.5-flash")
    _ask_new()
    assert gemini["configs"][-1].temperature == 0.3


def test_the_same_question_is_answered_at_once_without_asking_google_again(client, gemini):
    first = ai_service.answer("What does HbA1c mean?", "en", "General Medicine")
    again = ai_service.answer("  what does   HbA1c mean ", "en", "General Medicine")
    assert first["source"] == again["source"] == ai_service.SOURCE_GEMINI and again["reply"] == first["reply"]
    assert len(gemini["calls"]) == 1
    # Another language is another answer.
    ai_service.answer("What does HbA1c mean?", "hi", "General Medicine")
    assert len(gemini["calls"]) == 2
    # Also on the page's word-by-word route: the whole answer comes at once.
    lines = _stream(client, _patient_headers(client), "What does HbA1c mean?")
    assert len(lines) == 1 and lines[0]["type"] == "answer" and lines[0]["source"] == "gemini" and len(gemini["calls"]) == 2
    # A question answered by the guide (Gemini failed) is not remembered: the next time Gemini is asked.
    gemini["used_up"].add(settings.GEMINI_MODEL)
    assert ai_service.answer("How much water should I drink?", "en", "General Medicine")["source"] == ai_service.SOURCE_GUIDE
    gemini["used_up"].clear()
    assert ai_service.answer("How much water should I drink?", "en", "General Medicine")["source"] == ai_service.SOURCE_GEMINI


def test_remembered_answers_expire_and_are_limited(gemini, monkeypatch):
    ai_service.answer("What does HbA1c mean?", "en", "General Medicine")
    monkeypatch.setattr(ai_service, "_REMEMBER_SECONDS", -1)
    ai_service.answer("What does HbA1c mean?", "en", "General Medicine")
    assert len(gemini["calls"]) == 2
    monkeypatch.setattr(ai_service, "_REMEMBER_SECONDS", 3600)
    monkeypatch.setattr(ai_service, "_REMEMBER_AT_MOST", 3)
    for _ in range(5):
        _ask_new()
    assert len(ai_service._answers) == 3


def test_a_busy_model_without_another_one_gets_one_more_try(gemini):
    gemini["busy"].append(1)
    assert _ask_new()["source"] == ai_service.SOURCE_GEMINI
    gemini["busy"].extend([1, 1])
    assert _ask_new()["source"] == ai_service.SOURCE_GUIDE
    assert "code 503" in integration_health.last("ai")["detail"]


_TWO_FLASH_MODELS = [("gemini-3.8-flash", ["generateContent"]), ("gemini-3.5-flash", ["generateContent"])]


def test_when_the_model_is_busy_another_model_of_the_key_answers(gemini, monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.8-flash")
    gemini["available"] = _TWO_FLASH_MODELS
    gemini["busy"].append(1)
    assert _ask_new()["source"] == ai_service.SOURCE_GEMINI
    assert gemini["calls"][-1][0] == "gemini-3.5-flash"
    assert integration_health.last("ai")["detail"].startswith("gemini-3.5-flash answered")
    # Busy is not retired: the next question goes to the configured model first again.
    assert ai_service.current_model() == "gemini-3.8-flash"
    _ask_new()
    assert gemini["calls"][-1][0] == "gemini-3.8-flash"


def test_when_the_daily_limit_of_the_model_is_used_up_another_model_answers(gemini, monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.8-flash")
    gemini["used_up"].add("gemini-3.8-flash")
    assert _ask_new()["source"] == ai_service.SOURCE_GUIDE
    assert "code 429" in integration_health.last("ai")["detail"] and gemini["calls"] == []
    gemini["available"] = _TWO_FLASH_MODELS
    monkeypatch.setattr(ai_service, "_listed_models", None)
    assert _ask_new()["source"] == ai_service.SOURCE_GEMINI
    assert gemini["calls"][-1][0] == "gemini-3.5-flash"


def test_a_slow_failure_is_not_repeated(gemini, monkeypatch):
    monkeypatch.setattr(ai_service, "_QUICK_FAILURE_SECONDS", -1)
    gemini["available"] = _TWO_FLASH_MODELS
    gemini["busy"].append(1)
    assert _ask_new()["source"] == ai_service.SOURCE_GUIDE
    assert gemini["calls"] == [] and gemini["lists"] == []


def _patient_headers(client):
    login = client.post("/api/auth/login", json={"identifier": "demo.patient@example.org", "password": "SmartCare@2026"})
    return {"Authorization": f"Bearer {login.get_json()['access_token']}"}


def _stream(client, headers, message, language="en"):
    import json

    res = client.post("/api/ai/chat/stream", json={"message": message, "language": language}, headers=headers)
    assert res.status_code == 200 and res.mimetype == "application/x-ndjson"
    assert res.headers["X-Accel-Buffering"] == "no"
    return [json.loads(line) for line in res.get_data(as_text=True).splitlines() if line.strip()]


def test_the_answer_arrives_word_by_word_and_whole_at_the_end(client, gemini):
    lines = _stream(client, _patient_headers(client), "What is a normal body temperature?")
    pieces = [line["text"] for line in lines if line["type"] == "text"]
    assert len(pieces) == len(ANSWER.split(" ")) and "".join(pieces) == ANSWER
    final = lines[-1]
    assert final["type"] == "answer" and final["source"] == "gemini" and final["reply"] == ANSWER
    assert final["emergency_escalation"] is False and final["suggested_department"] and final["disclaimer"]
    assert [line["type"] for line in lines].count("answer") == 1
    detail = integration_health.last("ai")["detail"]
    assert "answered in" in detail and "first words after" in detail


def test_stream_emergencies_never_reach_the_model(client, gemini):
    lines = _stream(client, _patient_headers(client), "I have chest pain")
    assert len(lines) == 1 and lines[0]["type"] == "answer" and lines[0]["emergency_escalation"] is True
    assert lines[0]["call_number"] == "112" and gemini["calls"] == []


def test_when_gemini_breaks_halfway_the_guide_answer_replaces_the_words(client, gemini):
    gemini["break_after"] = 3
    lines = _stream(client, _patient_headers(client), "What is a normal body temperature?")
    assert [line["type"] for line in lines] == ["text", "text", "text", "answer"]
    assert lines[-1]["source"] == "built_in_guide" and lines[-1]["reply"] != ANSWER
    assert integration_health.last("ai")["ok"] is False


def test_a_retired_model_is_replaced_also_when_streaming(client, gemini, monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-2.5-flash")
    gemini["gone"].add("gemini-2.5-flash")
    gemini["available"] = [("gemini-3.8-flash", ["generateContent"])]
    lines = _stream(client, _patient_headers(client), "What is a normal body temperature?")
    assert lines[-1]["source"] == "gemini" and gemini["calls"][-1][0] == "gemini-3.8-flash"


def test_a_busy_model_is_replaced_also_when_streaming(client, gemini, monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.8-flash")
    gemini["available"] = _TWO_FLASH_MODELS
    gemini["busy"].append(1)
    lines = _stream(client, _patient_headers(client), "What is a normal body temperature?")
    assert lines[-1]["source"] == "gemini" and lines[-1]["reply"] == ANSWER and gemini["calls"][-1][0] == "gemini-3.5-flash"


def test_stream_without_gemini_gives_the_guide_answer(client):
    lines = _stream(client, _patient_headers(client), "What is a normal body temperature?", "hi")
    assert len(lines) == 1 and lines[0]["source"] == "built_in_guide" and lines[0]["language_note"]


def test_stream_checks_the_question_and_the_sign_in(client):
    assert client.post("/api/ai/chat/stream", json={"message": "hello"}).status_code == 401
    res = client.post("/api/ai/chat/stream", json={"message": "  "}, headers=_patient_headers(client))
    assert res.status_code == 422 and res.get_json()["error"]


def test_google_is_given_enough_time():
    assert settings.AI_TIMEOUT_SECONDS >= 45
