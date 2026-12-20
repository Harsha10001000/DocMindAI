import os
import sys
import tempfile

os.environ["DOCMIND_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import app as docmind  # noqa: E402


def test_ai_answer_groq(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    def fake_post(url, payload, headers):
        assert "groq.com" in url
        assert headers["Authorization"] == "Bearer test-key"
        assert "refund" in payload["messages"][0]["content"].lower()
        return {"choices": [{"message": {"content": "Refunds within 30 days [Source 1]."}}]}

    monkeypatch.setattr(docmind, "post_json", fake_post)
    answer, provider = docmind.ai_answer(
        "What is the refund policy?",
        [{"source": "policy", "text": "The refund policy allows 30 days.", "score": 3}])
    assert answer.startswith("Refunds within 30 days")
    assert provider == "Groq AI"


def test_ai_answer_no_key_falls_back(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    answer, provider = docmind.ai_answer("q", [{"source": "s", "text": "t", "score": 1}])
    assert answer is None and provider is None
