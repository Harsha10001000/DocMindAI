# DocMind AI — AI Document Assistant

DocMind AI is a SaaS-style web application that lets users upload their
documents and ask questions about them in natural language. It finds the
most relevant passages in the uploaded documents and uses an AI model to
write a clear answer **based only on those documents**, with citations to
the source.

It was built and tested entirely on an Android phone — code edited in
**Acode**, server running in **Termux**, database in **SQLite** — and it
also runs on any computer with Python.

## Features

- **User accounts** — register and log in with email + password
  (passwords are stored hashed, never in plain text)
- **Document upload** — `.txt`, `.md`, and `.pdf` files (max 10 MB)
- **Automatic chunking** — each document is split into searchable
  sections ("chunks") and stored in SQLite
- **Ask your documents (RAG)** — smart search retrieves the best-matching
  passages, then an AI model (Google Gemini or Groq) answers using only
  those passages and cites its sources
- **Semantic search (v3)** — each chunk is turned into an embedding
  (a list of numbers that captures its *meaning*) with the Gemini
  embeddings API and stored in SQLite. Questions are embedded too, and
  chunks are ranked by a hybrid score: cosine similarity (meaning)
  plus keyword overlap (exact words). So "How do I get my money back?"
  finds the refund policy even if the document never says "money back"
- **FastAPI REST API (v3)** — `api.py` exposes the same users,
  documents, search, and AI answers as REST endpoints with
  bearer-token auth and automatic OpenAPI docs at `/docs`, sharing the
  one SQLite database with the Flask web UI
- **Honest answers** — if the answer is not in your documents, the app
  says so instead of making something up
- **Offline fallback** — with no API key set, the app still works in
  "smart search" mode and shows the best-matching passage directly
- **Per-user data** — each user only sees their own documents
- **SaaS-ready** — a `plan` column (free/pro) is built into the database,
  ready for subscriptions later
- **Mobile-first UI** — dark, responsive design that works well on phones
- **One-command start** — `start.sh` saves your API key privately on first
  run, so AI stays on after restarts
- **Automated tests** — pytest suite covering auth, upload, search,
  AI answers, and private key loading

## How it works

```
Upload document ──► extract text ──► split into chunks ──► embed each chunk
                                                                  │  (Gemini)
                                                                  ▼
Ask a question ──► embed question ──► hybrid ranking in SQLite ───┘
                   (cosine similarity + keyword score)
                          │
                          ▼
              AI model answers from those
              passages only, with citations
```

Plain-English version: an **embedding** turns a piece of text into a
list of numbers that represents its meaning. Texts with similar
meaning get similar numbers, so the app can compare a question with
every chunk using **cosine similarity** (a score from 0 = unrelated
to 1 = same meaning) and pick the closest ones. DocMind AI combines
that meaning score with the original keyword score — **hybrid
search** — because exact words still matter for names, numbers, and
codes. If there is no Gemini key, or the embedding call fails, or a
chunk was uploaded before v3 and has no embedding yet, search quietly
falls back to keyword ranking, and old chunks are embedded
automatically in small batches the next times you search.

This pattern is called **RAG (Retrieval-Augmented Generation)** — the
standard way production AI assistants answer questions about private
documents without hallucinating.

## Tech stack

| Layer    | Technology                                  |
|----------|---------------------------------------------|
| Frontend | HTML, CSS, JavaScript (mobile-first)        |
| Backend  | Python, Flask (web UI) + FastAPI (REST API) |
| Database | SQLite (built into Python, one file)        |
| AI       | Google Gemini API or Groq API (free tiers)  |
| Search   | Gemini embeddings + cosine similarity, hybrid with keyword score, stored in SQLite |
| PDF      | pypdf                                       |
| Editor   | Acode (Android)                             |
| Server   | Termux (Android) or any Python environment  |
| Tests    | pytest                                      |

## Run it on Android (Termux + Acode)

### 1. Install the tools

- **Termux** — install the maintained version from F-Droid or GitHub
  (the old Play Store version is outdated)
- **Acode** — code editor from the Play Store

### 2. Set up Termux

```bash
pkg update && pkg upgrade
pkg install python git sqlite
termux-setup-storage        # tap Allow — lets Acode and Termux share files
mkdir -p ~/storage/shared/projects
cd ~/storage/shared/projects
```

### 3. Get the code

```bash
git clone https://github.com/Harsha10001000/DocMindAI.git
cd DocMindAI
pip install flask pypdf
```

(Or download the ZIP from GitHub, extract it into
`Internal Storage/projects/`, and `cd` into the folder that contains
`app.py`.)

### 4. Get a free AI API key (optional but recommended)

- Google Gemini: https://aistudio.google.com/apikey
- Groq: https://console.groq.com/keys

Both have free tiers with no credit card required. Without a key, the
app runs in offline smart-search mode.

### 5. Start the app (one command)

```bash
bash start.sh
```

The first time, it asks for your Gemini API key with hidden typing and
saves it privately in `~/.docmind/.env` inside Termux home
(permission `600`) — never in shared storage, code, or GitHub.
After that, the same command starts the app with AI on, every time.

Then open your phone browser at:

**http://127.0.0.1:5000**

> Tip: if Android freezes Termux while the browser is in front, run
> `termux-wake-lock` before starting the server.

### 6. Use the app

1. Tap **Create one free** and register (any email works — there is no
   verification email yet; do **not** use your Gmail password)
2. Upload a `.txt`, `.md`, or `.pdf` document
3. Ask a question about it, e.g. *"What is the refund policy?"*
4. Read the AI answer and check its cited sources

To stop the server, press **Ctrl+C** in Termux.

## Run it on a computer (Windows / macOS / Linux)

```bash
git clone https://github.com/Harsha10001000/DocMindAI.git
cd DocMindAI
pip install flask pypdf
export GEMINI_API_KEY=your-key-here     # or GROQ_API_KEY=...
python app.py
```

Then open http://127.0.0.1:5000 in your browser.
(On Windows PowerShell, use `$env:GEMINI_API_KEY="your-key-here"`.)

## REST API (FastAPI, v3)

The Flask app above is the web UI. `api.py` is a separate FastAPI
service over the **same** database — same accounts, same documents,
same hybrid semantic search. It is optional: the phone UI keeps
working with only `requirements.txt` installed.

### Run the API (Termux or computer)

```bash
pip install -r requirements.txt -r requirements-api.txt
uvicorn api:app --host 127.0.0.1 --port 8000
```

Then open **http://127.0.0.1:8000/docs** — FastAPI generates
interactive OpenAPI documentation there, where you can try every
endpoint from the browser. Stop it with Ctrl+C. (To run the web UI
and the API at the same time in Termux, use two Termux sessions.)

> Termux note: FastAPI depends on pydantic, which has a compiled
> Rust core (`pydantic-core`). Recent Termux Python usually gets a
> ready-made wheel, but if `pip install` tries to compile from source
> and fails, the Flask UI is unaffected — run the API on a computer
> or the Steam Deck instead, and keep using the UI on the phone.

### Endpoints

| Method | Path                | What it does                                  |
|--------|---------------------|-----------------------------------------------|
| GET    | `/health`           | Status, version, AI/semantic-search on or off |
| POST   | `/auth/login`       | Email + password → bearer token               |
| GET    | `/documents`        | List your documents                           |
| POST   | `/documents`        | Upload a `.txt` / `.md` / `.pdf` file         |
| DELETE | `/documents/{id}`   | Delete one of your documents                  |
| POST   | `/search`           | Hybrid semantic search, returns ranked chunks |
| POST   | `/ask`              | Question → AI answer + sources + mode         |

### curl examples

Log in first (use the same email/password as the web UI). The token
in the reply replaces the placeholder below — never share a real
token in chat, screenshots, or GitHub:

```bash
curl -X POST http://127.0.0.1:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "you@example.com", "password": "YOUR-PASSWORD-HERE"}'

curl http://127.0.0.1:8000/documents \
  -H "Authorization: Bearer PASTE-YOUR-TOKEN-HERE"

curl -X POST http://127.0.0.1:8000/documents \
  -H "Authorization: Bearer PASTE-YOUR-TOKEN-HERE" \
  -F "file=@policy.txt"

curl -X POST http://127.0.0.1:8000/search \
  -H "Authorization: Bearer PASTE-YOUR-TOKEN-HERE" \
  -H "Content-Type: application/json" \
  -d '{"query": "How do I get my money back?", "limit": 3}'

curl -X POST http://127.0.0.1:8000/ask \
  -H "Authorization: Bearer PASTE-YOUR-TOKEN-HERE" \
  -H "Content-Type: application/json" \
  -d '{"question": "What is the refund policy?"}'
```

Tokens are signed with HMAC-SHA256 using `SECRET_KEY` and expire
after 7 days. Set a strong `SECRET_KEY` in `~/.docmind/.env` before
exposing the API beyond your own device, and only serve it publicly
behind HTTPS.

## Configuration

| Environment variable | Purpose                                   | Default            |
|----------------------|-------------------------------------------|--------------------|
| `GEMINI_API_KEY`     | Google Gemini API key                     | —                  |
| `GROQ_API_KEY`       | Groq API key (takes priority if both set) | —                  |
| `GEMINI_MODEL`       | Gemini model name                         | `gemini-3.8-flash` |
| `EMBEDDING_MODEL`    | Gemini embedding model (semantic search)  | `gemini-embedding-001` |
| `GROQ_MODEL`         | Groq model name                           | `openai/gpt-oss-20b` |
| `DOCMIND_DB`         | Path to the SQLite database file          | `~/.docmind/docmind.db` |
| `SECRET_KEY`         | Flask session secret (change in production) | dev default      |

The API key can also be saved in `~/.docmind/.env` (one `KEY=value` per
line), which `start.sh` does for you automatically.

## Project structure

```
DocMindAI/
├── app.py               # Flask app: auth, upload, hybrid search, AI answers
├── api.py               # FastAPI REST service (same DB, /docs included)
├── start.sh             # One-command start (saves key privately)
├── requirements.txt     # Web UI dependencies (Flask, pypdf)
├── requirements-api.txt # Extra API dependencies (FastAPI, uvicorn)
├── templates/           # HTML pages (login, register, dashboard)
├── static/              # CSS and JavaScript
└── tests/               # pytest test suite
```

The SQLite database is created automatically at `~/.docmind/docmind.db`
on first run. Inspect it any time:

```bash
sqlite3 ~/.docmind/docmind.db ".tables"
sqlite3 ~/.docmind/docmind.db "SELECT name, email, plan FROM users;"
```

## Run the tests

```bash
pip install pytest
python -m pytest -q
```

(The FastAPI endpoint tests also need `fastapi`, `httpx`, and
`python-multipart` installed; all network calls are mocked, so no
real API key is needed.)

## Security notes

- Passwords are hashed with Werkzeug; they cannot be read back, only reset
- API bearer tokens are HMAC-SHA256-signed with `SECRET_KEY` and
  expire after 7 days; treat a token like a password and never share
  it in chat, screenshots, or GitHub
- API keys are loaded from environment variables or `~/.docmind/.env`,
  never hard-coded — and `.env` / `*.db` are in `.gitignore`
- **Never commit your API key to GitHub, and never share it in chat or
  screenshots.** If a key is exposed, delete it and create a new one
- The development server binds to `127.0.0.1` (this device only).
  Before deploying publicly: set a strong `SECRET_KEY`, turn off debug
  mode, and use a production WSGI server behind HTTPS

## Troubleshooting

| Problem | Fix |
|---|---|
| `python: command not found` | `pkg install python` |
| `No module named flask` | `pip install flask pypdf` |
| `can't open file 'app.py'` | You are in the wrong folder — `cd` into the folder that contains `app.py`, or run it by full path |
| Browser can't open `127.0.0.1:5000` | Make sure the server is still running in Termux (don't close it), then refresh |
| `Address already in use` | An old server is still running — press Ctrl+C, then start again |
| "AI answers: OFF" | No API key found — run `bash start.sh` and enter your key, or `export GEMINI_API_KEY=...` before starting |
| Answer stuck on "Searching…" | Wait up to 60 seconds; check your internet; try `termux-wake-lock` so Android doesn't freeze Termux |
| `pkg` errors / very old packages | Your Termux is likely the old Play Store version — install the maintained one from F-Droid |

## Roadmap

- [x] Embeddings / vector search (v3: Gemini embeddings, hybrid ranking)
- [x] FastAPI REST API with OpenAPI docs (v3)
- [ ] Document summaries and chat history
- [ ] Workspaces with roles (admin/member) and per-plan usage limits
- [ ] Stripe payments for the Pro plan
- [ ] Email verification and password reset by email
- [ ] Docker + cloud deployment (Render / Railway / AWS)
- [ ] Screenshots and demo video

## License

MIT — free to use, learn from, and build on.
