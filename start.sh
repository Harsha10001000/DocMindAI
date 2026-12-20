#!/data/data/com.termux/files/usr/bin/bash
# DocMind AI one-command start. First run saves your NEW key privately
# in ~/.docmind/.env (Termux home, chmod 600) - never in shared storage.
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.docmind"
if [ ! -s "$HOME/.docmind/.env" ]; then
  echo "First run: paste your NEW Gemini API key (typing is hidden), then press Enter."
  echo "Use the replacement key only - never the old exposed one, and never paste it in chat."
  read -r -s -p "GEMINI_API_KEY: " KEY; echo
  if [ -z "$KEY" ]; then echo "No key entered - starting in smart-search mode."; else
    umask 077
    printf 'GEMINI_API_KEY=%s\n' "$KEY" > "$HOME/.docmind/.env"
    chmod 600 "$HOME/.docmind/.env"
    echo "Key saved privately. Next time, this same command starts AI automatically."
  fi
fi
echo "Starting DocMind AI at http://127.0.0.1:5000  (Ctrl+C stops it)"
exec python "$DIR/app.py"
