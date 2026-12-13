"""Second traps app (Flask + vanilla JS + a React page): patterns found as false alarms in real projects.
Every NOT_EXPECT rule must stay silent; the one real problem placed after a tricky regex must still be found."""
NAME = "traps2"
FILES = {
"backend/requirements.txt": "flask==3.1.0\ngunicorn==23.0.0\nfpdf2==2.8.2\npasslib[bcrypt]==1.7.4\npsycopg2-binary==2.9.10\n",
"Procfile": "web: gunicorn backend.app:app\n",
"README.md": """# Traps 2

Reports with PDF export.

## Run

```bash
cd backend
pip install -r requirements.txt
python app.py
```
""",
"LICENSE": "MIT\n",
".gitignore": ".env\n",
".env.example": "DATABASE_URL=\n",
"backend/app.py": """import os

import bcrypt
import psycopg2
from flask import Flask, jsonify, request
from fpdf import FPDF

app = Flask(__name__)
DATABASE_URL = os.getenv("DATABASE_URL")


def db():
    return psycopg2.connect(DATABASE_URL)


@app.post("/api/subscribe")
def subscribe():
    email = request.get_json()["email"]
    placeholder = "%s" if DATABASE_URL else "?"
    cur = db().cursor()
    cur.execute(f"INSERT INTO subscribers (email) VALUES ({placeholder})", (email,))
    return jsonify(ok=True)


@app.get("/api/report.pdf")
def report():
    pdf = FPDF()
    pdf.add_page()
    return pdf.output()


def first_readme(urls):
    for url in urls:
        try:
            return open(url).read()
        except Exception:
            continue
    return ""


def hash_pw(pw: str) -> bytes:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt())


if __name__ == "__main__":
    app.run(debug=True, port=5000)
""",
"backend/static/app.js": """function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function renderChats(list, chats) {
  list.innerHTML =
    '<div class="label">Your chats</div>' +
    '<div class="hint">Loading…</div>';
  for (const chat of chats) {
    const item = document.createElement("div");
    item.innerHTML = `
      <button class="chat-btn" onclick="openChat(${chat.id})">
        <span>${escapeHtml(chat.name)}</span>
      </button>`;
    list.appendChild(item);
  }
}

function track(name) {
  try { window.gtag && window.gtag("event", name); } catch (e) {}
}
""",
"frontend/package.json": """{"name": "traps2-web", "private": true, "scripts": {"dev": "vite"},
 "dependencies": {"react": "18.3.1", "react-dom": "18.3.1", "@fontsource/inter": "5.1.0"},
 "devDependencies": {"vite": "6.0.5"}}
""",
"frontend/package-lock.json": "{}\n",
"frontend/src/index.css": "@import '@fontsource/inter/400.css';\nbody { font-family: Inter, sans-serif; }\n",
"frontend/src/main.jsx": """import "./index.css";
import { createRoot } from "react-dom/client";
import KeyForm from "./KeyForm.jsx";
createRoot(document.getElementById("root")).render(<KeyForm />);
""",
"frontend/src/KeyForm.jsx": """import { useState } from "react";

function bold(text) {
  return String(text).split(/(\\*\\*[^*]+\\*\\*|`[^`]+`)/g).map((p, i) => <span key={i}>{p}</span>);
}

export default function KeyForm() {
  const [key, setKey] = useState("");
  const [note, setNote] = useState("");
  return (
    <form onSubmit={(e) => { e.preventDefault(); setNote(bold("**saved**")); }}>
      <input type="password" placeholder="{{FAKE_GROQ_EXAMPLE}}" value={key} onChange={(e) => setKey(e.target.value)} />
      <button type="submit">Save</button>
      <button
        type="button"
        ref={(n) => { if (n) n.dataset.ready = "1"; }}
        onClick={() => setNote("")}
      >Clear</button>
      <p>{note}</p>
      <div dangerouslySetInnerHTML={{ __html: key }} />
    </form>
  );
}
""",
}
EXPECT = [("SEC_XSS", "frontend/src/KeyForm.jsx")]   # after the tricky regex: still seen
NOT_EXPECT = [
    ("SEC_SQL_INJECTION", None), ("SEC_HARDCODED_SECRET", None), ("SEC_XSS", "backend/static/app.js"),
    ("CMP_DEAD_HANDLER", None), ("DOC_WRONG_COMMAND", None), ("DEP_UNDECLARED", None), ("DEP_UNUSED", None),
    ("QLT_UNUSED_IMPORT", "frontend/src/KeyForm.jsx"),
]
MAX_SEVERITY = {"SEC_DEBUG_ON": "polish", "LOG_SWALLOWED_ERROR": "polish"}   # may appear, but only as polish
AUDIENCE = "real"
VERDICT = None
