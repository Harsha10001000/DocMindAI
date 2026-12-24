"""DocMind AI v3 - FastAPI REST service.

Shares the same SQLite database, users, documents, hybrid semantic
search, and AI answers as the Flask web UI (app.py). The Flask app
stays the phone-friendly UI; this service is the programmatic API
employers ask about: REST endpoints, bearer-token auth, and automatic
OpenAPI docs at /docs.

Run it (Termux or computer):
    pip install -r requirements.txt -r requirements-api.txt
    uvicorn api:app --host 127.0.0.1 --port 8000

Then open http://127.0.0.1:8000/docs for interactive API docs.

Auth: POST /auth/login with the same email/password as the web UI.
It returns a bearer token signed with HMAC-SHA256 using SECRET_KEY
(set a strong SECRET_KEY in ~/.docmind/.env before exposing this
beyond your own device). Send it as:  Authorization: Bearer <token>
"""
import base64
import hashlib
import hmac
import json
import os
import time

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from pydantic import BaseModel
from werkzeug.security import check_password_hash
from werkzeug.utils import secure_filename

import app as core

app = FastAPI(
    title="DocMind AI API",
    version="3.0.0",
    description="RAG document assistant: upload documents, semantic "
                "search, and AI answers with citations.",
)

TOKEN_TTL_SECONDS = 7 * 24 * 60 * 60  # 7 days
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


# ---------------------------------------------------------------- auth
def _secret():
    return os.environ.get("SECRET_KEY", "change-me-in-termux").encode()


def make_token(user_id):
    payload = {"uid": user_id, "exp": int(time.time()) + TOKEN_TTL_SECONDS}
    body = base64.urlsafe_b64encode(
        json.dumps(payload).encode()).decode().rstrip("=")
    signature = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{signature}"


def parse_token(token):
    """Return the user_id for a valid, unexpired token, else None."""
    try:
        body, signature = token.rsplit(".", 1)
        expected = hmac.new(
            _secret(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        padded = body + "=" * (-len(body) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
        if payload["exp"] < time.time():
            return None
        return int(payload["uid"])
    except Exception:
        return None


def current_user_id(authorization: str = Header(default="")):
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Send Authorization: Bearer <token>")
    user_id = parse_token(authorization[len("Bearer "):].strip())
    if user_id is None:
        raise HTTPException(401, "Invalid or expired token. Log in again.")
    return user_id


# -------------------------------------------------------------- schemas
class LoginRequest(BaseModel):
    email: str
    password: str


class AskRequest(BaseModel):
    question: str


class SearchRequest(BaseModel):
    query: str
    limit: int = 3


# ------------------------------------------------------------- endpoints
@app.get("/health")
def health():
    return {"status": "ok", "version": core.VERSION,
            "ai_answers": core.ai_enabled(),
            "semantic_search": core.semantic_enabled()}


@app.post("/auth/login")
def login(body: LoginRequest):
    conn = core.get_conn()
    try:
        user = conn.execute(
            "SELECT * FROM users WHERE email=?",
            (body.email.strip().lower(),)).fetchone()
    finally:
        conn.close()
    if not user or not check_password_hash(user["password_hash"], body.password):
        raise HTTPException(401, "Wrong email or password.")
    return {"access_token": make_token(user["id"]),
            "token_type": "bearer",
            "expires_in": TOKEN_TTL_SECONDS}


@app.get("/documents")
def list_documents(user_id: int = Depends(current_user_id)):
    conn = core.get_conn()
    try:
        rows = conn.execute(
            """SELECT d.id, d.title, d.filename, d.char_count, d.created_at,
                      COUNT(c.id) AS chunk_count
               FROM documents d LEFT JOIN chunks c ON c.document_id = d.id
               WHERE d.user_id=? GROUP BY d.id ORDER BY d.id DESC""",
            (user_id,)).fetchall()
        return {"documents": [dict(row) for row in rows]}
    finally:
        conn.close()


@app.post("/documents", status_code=201)
async def upload_document(file: UploadFile = File(...),
                          user_id: int = Depends(current_user_id)):
    filename = secure_filename(file.filename or "")
    if not filename or filename.rsplit(".", 1)[-1].lower() not in core.ALLOWED:
        raise HTTPException(400, "Only .txt, .md and .pdf files are supported.")
    raw = await file.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File is larger than 10 MB.")
    try:
        text = core.extract_text(filename, raw)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if len(text.strip()) < 20:
        raise HTTPException(400, "I could not read enough text from that file.")
    conn = core.get_conn()
    try:
        doc_id, chunk_count = core.store_document(conn, user_id, filename, text)
    finally:
        conn.close()
    return {"id": doc_id, "title": filename.rsplit(".", 1)[0],
            "filename": filename, "chunks": chunk_count,
            "semantic_search": core.semantic_enabled()}


@app.delete("/documents/{doc_id}")
def delete_document(doc_id: int, user_id: int = Depends(current_user_id)):
    conn = core.get_conn()
    try:
        cur = conn.execute(
            "DELETE FROM documents WHERE id=? AND user_id=?",
            (doc_id, user_id))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(404, "Document not found.")
        return {"deleted": doc_id}
    finally:
        conn.close()


@app.post("/search")
def search(body: SearchRequest, user_id: int = Depends(current_user_id)):
    query = body.query.strip()
    if not query:
        raise HTTPException(400, "Send a query first.")
    limit = max(1, min(body.limit, 10))
    conn = core.get_conn()
    try:
        results = core.search_conn(conn, user_id, query, limit=limit)
    finally:
        conn.close()
    return {"query": query, "semantic_search": core.semantic_enabled(),
            "results": results}


@app.post("/ask")
def ask(body: AskRequest, user_id: int = Depends(current_user_id)):
    question = body.question.strip()
    if not question:
        raise HTTPException(400, "Ask a question first.")
    conn = core.get_conn()
    try:
        results = core.search_conn(conn, user_id, question)
    finally:
        conn.close()
    if not results:
        return {"answer": "I could not find that in your documents. "
                          "Try different words, or upload a document "
                          "about it first.",
                "sources": [], "mode": "no-match"}
    answer, provider = core.ai_answer(question, results)
    if answer:
        return {"answer": answer, "sources": results, "mode": provider}
    return {"answer": results[0]["text"], "sources": results,
            "mode": "Smart search (add an AI key for AI answers)"}
