import os
import sys
import tempfile
import uuid

os.environ.setdefault(
    "DOCMIND_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

import api as api_module  # noqa: E402
import app as docmind  # noqa: E402

client = TestClient(api_module.app)


@pytest.fixture()
def auth_headers(monkeypatch):
    # No real keys / network in tests: keyword fallback path.
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    email = f"api-{uuid.uuid4().hex[:8]}@example.com"
    conn = docmind.get_conn()
    conn.execute(
        "INSERT INTO users(name,email,password_hash) VALUES(?,?,?)",
        ("API", email, generate_password_hash("secret1")))
    conn.commit()
    conn.close()
    r = client.post("/auth/login",
                    json={"email": email, "password": "secret1"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["version"] == "v3"


def test_login_wrong_password(auth_headers):
    r = client.post("/auth/login",
                    json={"email": "nobody@example.com",
                          "password": "wrong-password"})
    assert r.status_code == 401


def test_endpoints_require_token():
    assert client.get("/documents").status_code == 401
    assert client.post("/ask", json={"question": "hi"}).status_code == 401
    bad = {"Authorization": "Bearer not-a-real-token"}
    assert client.get("/documents", headers=bad).status_code == 401


def test_document_lifecycle_search_and_ask(auth_headers):
    doc = b"The refund policy allows returns within 30 days with a receipt. " * 3
    r = client.post(
        "/documents", headers=auth_headers,
        files={"file": ("policy.txt", doc, "text/plain")})
    assert r.status_code == 201
    doc_id = r.json()["id"]
    assert r.json()["chunks"] >= 1

    r = client.get("/documents", headers=auth_headers)
    assert any(d["id"] == doc_id for d in r.json()["documents"])

    r = client.post("/search", headers=auth_headers,
                    json={"query": "refund policy"})
    assert r.status_code == 200
    assert r.json()["results"][0]["source"] == "policy"

    r = client.post("/ask", headers=auth_headers,
                    json={"question": "What is the refund policy?"})
    assert r.status_code == 200
    assert "refund" in r.json()["answer"].lower()
    assert r.json()["sources"][0]["source"] == "policy"
    assert "mode" in r.json()

    r = client.delete(f"/documents/{doc_id}", headers=auth_headers)
    assert r.status_code == 200
    r = client.delete(f"/documents/{doc_id}", headers=auth_headers)
    assert r.status_code == 404


def test_upload_rejects_bad_extension(auth_headers):
    r = client.post(
        "/documents", headers=auth_headers,
        files={"file": ("evil.exe", b"x" * 100, "application/octet-stream")})
    assert r.status_code == 400


def test_token_roundtrip_and_tamper():
    token = api_module.make_token(42)
    assert api_module.parse_token(token) == 42
    assert api_module.parse_token(token + "x") is None
    assert api_module.parse_token("garbage") is None
