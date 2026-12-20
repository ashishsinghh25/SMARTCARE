"""The call to Google Gemini, with a stand-in for the google-genai library (no network, no key).

The stand-in behaves like the real library: a client closes its connection when nothing refers to it
any more, and a closed client raises RuntimeError. That is what broke every online answer before.
"""
import pytest

from app.config.settings import settings
from app.services import ai_service, integration_health


class _FakeModels:
    def __init__(self, owner):
        self.owner = owner

    def generate_content(self, model, contents, config):
        if self.owner["closed"]:
            raise RuntimeError("Cannot send a request, as the client has been closed.")
        self.owner["calls"].append((model, contents, config.system_instruction))
        return type("Answer", (), {"text": "Around 37 degrees Celsius is normal for most adults."})()


def _fake_client_class(state):
    class FakeClient:
        def __init__(self, api_key, http_options=None):
            assert api_key == "test-gemini-key"
            self._state = {"closed": False, "calls": state["calls"]}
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

    state = {"calls": []}
    monkeypatch.setattr(settings, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(genai, "Client", _fake_client_class(state))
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
