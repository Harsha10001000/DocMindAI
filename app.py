"""DocMind AI - Android-first SaaS-style document assistant.

Runs on a phone with Termux (server) + Acode (editor) + SQLite (database).
Version 2.1 adds a private key file so Termux restarts no longer turn AI off.
Version 2 adds real AI answers (RAG): smart search finds the best
passages in SQLite, then an LLM (Gemini or Groq, free tiers) writes a
natural answer from those passages only, with sources. With no API key
set, it falls back to showing the best passage, so it still works
offline and free. Keys come from environment variables, never code:
  export GEMINI_API_KEY=...   # or
  export GROQ_API_KEY=...
"""
import io
import json
import os
import re
import sqlite3
import urllib.error
import urllib.request
from collections import Counter
from functools import wraps

from flask import (Flask, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

def load_private_env(path=None):
    """Load KEY=value lines from ~/.docmind/.env (Termux-private, never shared storage).

    Existing environment variables win. The file is created by start.sh
    with chmod 600, so the key survives Termux restarts without ever
    being put in code, shared storage, GitHub, or chat.
    """
    path = path or os.path.join(os.path.expanduser("~"), ".docmind", ".env")
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))
    except FileNotFoundError:
        pass


load_private_env()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-me-in-termux")
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB uploads

# Keep the database in Termux home (private, fast, reliable locking),
# even if the code lives in shared storage where Acode can edit it.
DB_PATH = os.environ.get(
    "DOCMIND_DB",
    os.path.join(os.path.expanduser("~"), ".docmind", "docmind.db"),
)
ALLOWED = {"txt", "md", "pdf"}
STOP = set("the a an and or of to in is are was were for on with as at by it this that be from".split())


def db():
    if "db" not in g:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            plan TEXT NOT NULL DEFAULT 'free',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            filename TEXT NOT NULL,
            char_count INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            position INTEGER NOT NULL,
            text TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(document_id);
        """
    )
    conn.commit()
    conn.close()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def chunk_text(text, size=800, overlap=120):
    text = re.sub(r"\s+", " ", text).strip()
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks


def extract_text(filename, raw):
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext in ("txt", "md"):
        return raw.decode("utf-8", errors="ignore")
    if ext == "pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ValueError("PDF support needs: pip install pypdf")
        reader = PdfReader(io.BytesIO(raw))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    raise ValueError("Only .txt, .md and .pdf files are supported.")


def tokens(text):
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP and len(t) > 2]


def search(user_id, question, limit=3):
    """Score chunks by keyword overlap. Later: replace/augment with embeddings."""
    q = Counter(tokens(question))
    if not q:
        return []
    rows = db().execute(
        """SELECT c.text, d.title FROM chunks c
           JOIN documents d ON d.id = c.document_id
           WHERE d.user_id = ?""",
        (user_id,),
    ).fetchall()
    scored = []
    for row in rows:
        counts = Counter(tokens(row["text"]))
        score = sum(min(counts[word], 3) for word in q)
        if score:
            scored.append((score, row["title"], row["text"]))
    scored.sort(reverse=True)
    return [{"source": t, "text": x, "score": s} for s, t, x in scored[:limit]]


def post_json(url, payload, headers):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode())


def ai_answer(question, results):
    """RAG generation step. Returns (answer, provider) or (None, None)."""
    context = "\n\n".join(
        f"[Source {i+1}: {r['source']}]\n{r['text']}"
        for i, r in enumerate(results))
    prompt = (
        "You are DocMind AI, a document assistant. Answer the question "
        "using ONLY the sources below. Be clear and concise. Cite the "
        "source like [Source 1] after each fact. If the sources do not "
        "contain the answer, say so honestly.\n\n"
        f"{context}\n\nQuestion: {question}")
    groq_key = os.environ.get("GROQ_API_KEY")
    gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    try:
        if groq_key:
            data = post_json(
                "https://api.groq.com/openai/v1/chat/completions",
                {"model": os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b"),
                 "messages": [{"role": "user", "content": prompt}],
                 "temperature": 0.2},
                {"Authorization": f"Bearer {groq_key}"})
            return data["choices"][0]["message"]["content"].strip(), "Groq AI"
        if gemini_key:
            model = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
            data = post_json(
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent",
                {"contents": [{"parts": [{"text": prompt}]}]},
                {"x-goog-api-key": gemini_key})
            parts = data["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts).strip(), "Gemini AI"
    except Exception:
        return None, None  # fall back to the passage; never crash on AI errors
    return None, None


def ai_enabled():
    return bool(os.environ.get("GROQ_API_KEY")
                or os.environ.get("GEMINI_API_KEY")
                or os.environ.get("GOOGLE_API_KEY"))


@app.route("/")
def index():
    return redirect(url_for("dashboard" if "user_id" in session else "login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        if len(password) < 6:
            flash("Password must be at least 6 characters.")
        else:
            try:
                cur = db().execute(
                    "INSERT INTO users(name,email,password_hash) VALUES(?,?,?)",
                    (name, email, generate_password_hash(password)),
                )
                db().commit()
                session["user_id"] = cur.lastrowid
                session["name"] = name
                return redirect(url_for("dashboard"))
            except sqlite3.IntegrityError:
                flash("That email is already registered. Try logging in.")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = db().execute(
            "SELECT * FROM users WHERE email=?",
            (request.form["email"].strip().lower(),),
        ).fetchone()
        if user and check_password_hash(user["password_hash"], request.form["password"]):
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            return redirect(url_for("dashboard"))
        flash("Wrong email or password.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    docs = db().execute(
        """SELECT d.*, COUNT(c.id) AS chunk_count FROM documents d
           LEFT JOIN chunks c ON c.document_id = d.id
           WHERE d.user_id=? GROUP BY d.id ORDER BY d.id DESC""",
        (session["user_id"],),
    ).fetchall()
    return render_template("dashboard.html", docs=docs,
                           name=session.get("name", ""), ai=ai_enabled())


@app.route("/upload", methods=["POST"])
@login_required
def upload():
    file = request.files.get("document")
    if not file or not file.filename:
        flash("Choose a file first.")
        return redirect(url_for("dashboard"))
    filename = secure_filename(file.filename)
    if filename.rsplit(".", 1)[-1].lower() not in ALLOWED:
        flash("Only .txt, .md and .pdf files are supported.")
        return redirect(url_for("dashboard"))
    try:
        text = extract_text(filename, file.read())
    except ValueError as exc:
        flash(str(exc))
        return redirect(url_for("dashboard"))
    if len(text.strip()) < 20:
        flash("I could not read enough text from that file.")
        return redirect(url_for("dashboard"))
    cur = db().execute(
        "INSERT INTO documents(user_id,title,filename,char_count) VALUES(?,?,?,?)",
        (session["user_id"], filename.rsplit(".", 1)[0], filename, len(text)),
    )
    doc_id = cur.lastrowid
    db().executemany(
        "INSERT INTO chunks(document_id,position,text) VALUES(?,?,?)",
        [(doc_id, i, c) for i, c in enumerate(chunk_text(text))],
    )
    db().commit()
    flash(f"Uploaded {filename}. Now ask it a question below.")
    return redirect(url_for("dashboard"))


@app.route("/documents/<int:doc_id>/delete", methods=["POST"])
@login_required
def delete_document(doc_id):
    db().execute("DELETE FROM documents WHERE id=? AND user_id=?",
                 (doc_id, session["user_id"]))
    db().commit()
    return redirect(url_for("dashboard"))


@app.route("/ask", methods=["POST"])
@login_required
def ask():
    question = (request.get_json(silent=True) or {}).get("question", "").strip()
    if not question:
        return jsonify(error="Ask a question first."), 400
    results = search(session["user_id"], question)
    if not results:
        return jsonify(answer="I could not find that in your documents. Try different words, or upload a document about it first.", sources=[])
    answer, provider = ai_answer(question, results)
    if answer:
        return jsonify(answer=answer, sources=results, mode=provider)
    # No key / AI unavailable: extractive answer, the best passage itself.
    return jsonify(answer=results[0]["text"], sources=results,
                   mode="Smart search (add an AI key for AI answers)")


init_db()

if __name__ == "__main__":
    # 127.0.0.1 = only this phone. Use host="0.0.0.0" to open it to
    # other devices on your Wi-Fi (know the risk before you do).
    app.run(host="127.0.0.1", port=5000, debug=True)
