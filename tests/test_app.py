import io
import os
import sys
import tempfile

os.environ["DOCMIND_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import app  # noqa: E402


def test_register_upload_and_ask():
    client = app.test_client()
    r = client.post("/register", data={
        "name": "Test", "email": "t@example.com", "password": "secret1"})
    assert r.status_code == 302
    doc = b"The refund policy allows returns within 30 days with a receipt. " * 3
    r = client.post("/upload", data={
        "document": (io.BytesIO(doc), "policy.txt")},
        content_type="multipart/form-data")
    assert r.status_code == 302
    r = client.post("/ask", json={"question": "What is the refund policy?"})
    data = r.get_json()
    assert "refund" in data["answer"].lower()
    assert data["sources"][0]["source"] == "policy"
