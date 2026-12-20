const form = document.getElementById('ask-form');
if (form) {
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const box = document.getElementById('answer');
    box.textContent = 'Searching your documents…';
    const res = await fetch('/ask', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question: document.getElementById('question').value})
    });
    const data = await res.json();
    if (!res.ok) { box.textContent = data.error || 'Something went wrong.'; return; }
    box.innerHTML = '';
    if (data.mode) {
      const m = document.createElement('small'); m.textContent = data.mode; box.appendChild(m);
    }
    const p = document.createElement('p'); p.textContent = data.answer; box.appendChild(p);
    data.sources.forEach((s, i) => {
      const d = document.createElement('div'); d.className = 'source';
      const text = s.text.length > 300 ? s.text.slice(0, 300) + '…' : s.text;
      d.textContent = 'Source ' + (i + 1) + ': ' + s.source + ' — ' + text;
      box.appendChild(d);
    });
  });
}
