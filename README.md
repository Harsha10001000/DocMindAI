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
Upload document ──► extract text ──► split into chunks ──► save in SQLite
                                                                  │
Ask a question ──► search chunks for best matches ────────────────┘
                          │
                          ▼
              AI model answers from those
              passages only, with citations
```

This pattern is called **RAG (Retrieval-Augmented Generation)** — the
standard way production AI assistants answer questions about private
documents without hallucinating.

## Tech stack

| Layer    | Technology                                  |
|----------|---------------------------------------------|
| Frontend | HTML, CSS, JavaScript (mobile-first)        |
| Backend  | Python, Flask                               |
| Database | SQLite (built into Python, one file)        |
| AI       | Google Gemini API or Groq API (free tiers)  |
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

## Configuration

| Environment variable | Purpose                                   | Default            |
|----------------------|-------------------------------------------|--------------------|
| `GEMINI_API_KEY`     | Google Gemini API key                     | —                  |
| `GROQ_API_KEY`       | Groq API key (takes priority if both set) | —                  |
| `GEMINI_MODEL`       | Gemini model name                         | `gemini-3.8-flash` |
| `GROQ_MODEL`         | Groq model name                           | `openai/gpt-oss-20b` |
| `DOCMIND_DB`         | Path to the SQLite database file          | `~/.docmind/docmind.db` |
| `SECRET_KEY`         | Flask session secret (change in production) | dev default      |

The API key can also be saved in `~/.docmind/.env` (one `KEY=value` per
line), which `start.sh` does for you automatically.

## Project structure

```
DocMindAI/
├── app.py               # Flask app: auth, upload, search, AI answers
├── start.sh             # One-command start (saves key privately)
├── requirements.txt     # Python dependencies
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

## Security notes

- Passwords are hashed with Werkzeug; they cannot be read back, only reset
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

- [ ] Embeddings / vector search instead of keyword search
- [ ] Document summaries and chat history
- [ ] Workspaces with roles (admin/member) and per-plan usage limits
- [ ] Stripe payments for the Pro plan
- [ ] Email verification and password reset by email
- [ ] Docker + cloud deployment (Render / Railway / AWS)
- [ ] Screenshots and demo video

## License

MIT — free to use, learn from, and build on.
