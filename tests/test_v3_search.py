import json
import os
import sqlite3
import sys
import tempfile
import uuid

os.environ.setdefault(
    "DOCMIND_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import app as docmind  # noqa: E402


def make_user(conn):
    email = f"v3-{uuid.uuid4().hex[:8]}@example.com"
    cur = conn.execute(
        "INSERT INTO users(name,email,password_hash) VALUES(?,?,?)",
        ("V3", email, "x"))
    conn.commit()
    return cur.lastrowid


def add_doc(conn, user_id, title, chunks):
    """chunks: list of (text, embedding-or-None)."""
    cur = conn.execute(
        "INSERT INTO documents(user_id,title,filename,char_count) "
        "VALUES(?,?,?,?)", (user_id, title, title + ".txt", 100))
    doc_id = cur.lastrowid
    for i, (text, vector) in enumerate(chunks):
        conn.execute(
            "INSERT INTO chunks(document_id,position,text,embedding) "
            "VALUES(?,?,?,?)",
            (doc_id, i, text, json.dumps(vector) if vector else None))
    conn.commit()
    return doc_id


def test_cosine_similarity():
    assert docmind.cosine_similarity([1, 0], [1, 0]) == 1.0
    assert docmind.cosine_similarity([1, 0], [0, 1]) == 0.0
    assert docmind.cosine_similarity([], [1]) == 0.0
    assert docmind.cosine_similarity([1, 2], [1]) == 0.0
    assert docmind.cosine_similarity([0, 0], [1, 1]) == 0.0


def test_hybrid_ranking_prefers_meaning_match(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    # Question embeds near the "returns" chunk even though the
    # question shares no exact keywords with it.
    monkeypatch.setattr(
        docmind, "embed_text",
        lambda text, task_type="RETRIEVAL_DOCUMENT": [1.0, 0.0])
    conn = docmind.get_conn()
    user_id = make_user(conn)
    add_doc(conn, user_id, "returns", [
        ("You may send items back within thirty days for your money back.",
         [0.99, 0.01])])
    add_doc(conn, user_id, "shipping", [
        ("Delivery trucks leave the warehouse every morning.", [0.0, 1.0])])
    results = docmind.search_conn(conn, user_id, "refund policy")
    conn.close()
    assert results
    assert results[0]["source"] == "returns"


def test_keyword_fallback_when_embedding_fails(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(
        docmind, "embed_text",
        lambda text, task_type="RETRIEVAL_DOCUMENT": None)
    conn = docmind.get_conn()
    user_id = make_user(conn)
    add_doc(conn, user_id, "policy", [
        ("The refund policy allows returns within 30 days.", None)])
    results = docmind.search_conn(conn, user_id, "What is the refund policy?")
    conn.close()
    assert results and results[0]["source"] == "policy"


def test_keyword_fallback_without_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    assert docmind.semantic_enabled() is False
    assert docmind.embed_text("hello") is None
    conn = docmind.get_conn()
    user_id = make_user(conn)
    add_doc(conn, user_id, "policy", [
        ("The refund policy allows returns within 30 days.", None)])
    results = docmind.search_conn(conn, user_id, "refund policy")
    conn.close()
    assert results and results[0]["source"] == "policy"


def test_embed_text_parses_gemini_response(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)

    def fake_post(url, payload, headers):
        assert "embedContent" in url
        assert "gemini-embedding-001" in url
        assert headers["x-goog-api-key"] == "test-key"
        assert payload["taskType"] == "RETRIEVAL_QUERY"
        return {"embedding": {"values": [0.1, 0.2, 0.3]}}

    monkeypatch.setattr(docmind, "post_json", fake_post)
    vector = docmind.embed_text("refund?", task_type="RETRIEVAL_QUERY")
    assert vector == [0.1, 0.2, 0.3]


def test_embed_text_network_failure_returns_none(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    def boom(url, payload, headers):
        raise OSError("no network")

    monkeypatch.setattr(docmind, "post_json", boom)
    assert docmind.embed_text("hello") is None


def test_backfill_embeds_old_chunks(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(
        docmind, "embed_text",
        lambda text, task_type="RETRIEVAL_DOCUMENT": [0.5, 0.5])
    conn = docmind.get_conn()
    user_id = make_user(conn)
    add_doc(conn, user_id, "old", [("An old chunk with no embedding.", None)])
    assert docmind.backfill_embeddings(conn, user_id) == 1
    row = conn.execute(
        "SELECT embedding FROM chunks WHERE embedding IS NOT NULL "
        "ORDER BY id DESC LIMIT 1").fetchone()
    conn.close()
    assert json.loads(row["embedding"]) == [0.5, 0.5]


def test_migration_adds_embedding_column(tmp_path, monkeypatch):
    # Build a v2-shaped database (chunks without embedding), then
    # point init_db at it and check the column appears, data intact.
    db_path = str(tmp_path / "v2.db")
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT,
            email TEXT, password_hash TEXT, plan TEXT DEFAULT 'free',
            created_at TEXT);
        CREATE TABLE documents (id INTEGER PRIMARY KEY, user_id INTEGER,
            title TEXT, filename TEXT, char_count INTEGER, created_at TEXT);
        CREATE TABLE chunks (id INTEGER PRIMARY KEY, document_id INTEGER,
            position INTEGER, text TEXT);
        INSERT INTO chunks VALUES (1, 1, 0, 'old chunk text');
        """)
    conn.commit()
    conn.close()

    monkeypatch.setattr(docmind, "DB_PATH", db_path)
    docmind.init_db()
    docmind.init_db()  # idempotent: running twice must not crash

    conn = sqlite3.connect(db_path)
    columns = [row[1] for row in conn.execute("PRAGMA table_info(chunks)")]
    text = conn.execute("SELECT text FROM chunks WHERE id=1").fetchone()[0]
    conn.close()
    assert "embedding" in columns
    assert text == "old chunk text"
