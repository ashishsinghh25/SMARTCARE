"""The call to Google Gemini, with a stand-in for the google-genai library (no network, no key).

The stand-in behaves like the real library: a client closes its connection when nothing refers to it
any more, and a closed client raises RuntimeError. That is what broke every online answer before.
"""
import pytest

from app.config.settings import settings
from app.services import ai_service, integration_health


class _NotFound(Exception):
    """Like google.genai.errors.ClientError for a model name Google does not know (any more)."""

    code = 404


class _BadRequest(Exception):
    code = 400


class _FakeModels:
    def __init__(self, owner):
        self.owner = owner

    def generate_content(self, model, contents, config):
        if self.owner["closed"]:
            raise RuntimeError("Cannot send a request, as the client has been closed.")
        if model in self.owner["gone"]:
            raise _NotFound(f"models/{model} is not found")
        if model in self.owner["no_thinking"] and config.thinking_config is not None:
            raise _BadRequest("Thinking level is not supported for this model.")
        self.owner["calls"].append((model, contents, config.system_instruction))
        self.owner["configs"].append(config)
        return type("Answer", (), {"text": "Around 37 degrees Celsius is normal for most adults."})()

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

    state = {"calls": [], "gone": set(), "available": [], "lists": [], "no_thinking": set(), "configs": []}
    monkeypatch.setattr(settings, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(genai, "Client", _fake_client_class(state))
    monkeypatch.setattr(ai_service, "_found_model", None)
    integration_health.reset()
    return state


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


def test_a_retired_model_is_replaced_by_the_best_flash_model_of_the_key(gemini):
    gemini["gone"].add(settings.GEMINI_MODEL)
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
    assert gemini["calls"][-1][0] == "gemini-3.8-flash" and ai_service.current_model() == "gemini-3.8-flash"
    assert integration_health.last("ai")["detail"] == "gemini-3.8-flash answered"
    # The next question goes straight to the model that works, without asking Google for the list again.
    ai_service.answer("How much water should I drink?", "en", "General Medicine")
    assert len(gemini["lists"]) == 1 and gemini["calls"][-1][0] == "gemini-3.8-flash"


def test_without_any_usable_model_the_guide_answers_and_the_status_names_the_error(gemini):
    gemini["gone"].add(settings.GEMINI_MODEL)
    gemini["available"] = [("gemini-embedding-001", ["embedContent"])]
    result = ai_service.answer("What is a normal body temperature?", "en", "General Medicine")
    assert result["source"] == ai_service.SOURCE_GUIDE
    seen = integration_health.last("ai")
    assert seen["ok"] is False and "code 404" in seen["detail"]


def test_gemini_3_models_think_less_and_others_are_asked_without_it(gemini, monkeypatch):
    from google.genai import types

    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.8-flash")
    ai_service.answer("How can I sleep better?", "en", "General Medicine")
    assert gemini["configs"][-1].thinking_config.thinking_level == types.ThinkingLevel.LOW

    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-2.5-flash")
    ai_service.answer("How can I sleep better?", "en", "General Medicine")
    assert gemini["configs"][-1].thinking_config is None

    # A model that refuses the setting still answers, asked once more without it.
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.9-flash")
    gemini["no_thinking"].add("gemini-3.9-flash")
    result = ai_service.answer("How can I sleep better?", "en", "General Medicine")
    assert result["source"] == ai_service.SOURCE_GEMINI and gemini["configs"][-1].thinking_config is None


def test_google_is_given_enough_time():
    assert settings.AI_TIMEOUT_SECONDS >= 45
