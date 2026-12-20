import os, sys, tempfile
os.environ["DOCMIND_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app as docmind

def test_load_private_env(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("# comment\nGEMINI_API_KEY=from-private-file\n")
    docmind.load_private_env(str(env))
    assert os.environ["GEMINI_API_KEY"] == "from-private-file"
    assert docmind.ai_enabled() is True

def test_missing_private_env_is_fine(tmp_path):
    docmind.load_private_env(str(tmp_path / "missing.env"))  # must not raise
