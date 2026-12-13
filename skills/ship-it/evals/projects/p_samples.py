"""Sample projects for Ship It. Each: FILES, EXPECT (what detect must find), PLAN (what the recommendation must satisfy)."""

SAMPLES = []


def sample(name, files, expect, answers, plan_expect):
    SAMPLES.append({"name": name, "files": files, "expect": expect, "answers": answers, "plan": plan_expect})


# 1. Static Next.js export (marketing site) ------------------------------------------------------------
sample("next-static", {
    "package.json": '{"name":"site","scripts":{"dev":"next dev","build":"next build"},"dependencies":{"next":"15.1.0","react":"19.0.0","react-dom":"19.0.0"}}',
    "package-lock.json": "{}",
    "next.config.mjs": "export default { output: 'export', images: { unoptimized: true } };\n",
    "app/page.tsx": "export default function Home() { return <main><h1>Hello</h1></main>; }\n",
    "app/about/page.tsx": "export default function About() { return <p>About</p>; }\n",
}, expect={"services": [(".", "static", "Next.js")], "blockers": [], "no_blockers": ["NO_BUILD_SCRIPT", "NEXT_EXPORT_API", "LOCALHOST_URL"],
           "output_dir": {".": "out"}},
   answers={"budget": "free", "traffic": "some"},
   plan_expect={"chosen_in": {".": ["vercel", "netlify", "cloudflare"]}, "total_usd": 0})

# 2. FastAPI + Postgres (clean API) ------------------------------------------------------------------------
sample("fastapi-postgres", {
    "requirements.txt": "fastapi==0.115.6\nuvicorn==0.34.0\nsqlalchemy==2.0.36\npsycopg2-binary==2.9.10\n",
    ".python-version": "3.12\n",
    "app/__init__.py": "",
    "app/main.py": """import os
from fastapi import FastAPI
from sqlalchemy import create_engine, text

engine = create_engine(os.environ["DATABASE_URL"])
app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/items")
def items():
    with engine.connect() as c:
        return [dict(r._mapping) for r in c.execute(text("SELECT * FROM items"))]
""",
}, expect={"services": [(".", "python-api", "FastAPI")], "start": {".": "uvicorn app.main:app --host 0.0.0.0 --port $PORT"},
           "databases": {".": ["postgres"]}, "env_required": {".": ["DATABASE_URL"]}, "blockers": ["ENV_REQUIRED"],
           "no_blockers": ["BIND_LOCALHOST", "PORT_HARDCODED", "NO_REQUIREMENTS", "NO_RUNTIME_VERSION"], "health": {".": "/health"}},
   answers={"budget": "small", "traffic": "some"},
   plan_expect={"chosen_in": {".": ["render", "railway", "fly", "cloudrun"]}, "db_in": ["Neon (Postgres)", "Railway database (Postgres)"],
                "max_total_usd": 25, "always_on": True})

# 3. Express + MongoDB with a fixed port --------------------------------------------------------------------
sample("express-mongo", {
    "package.json": '{"name":"api","main":"server.js","scripts":{"start":"node server.js","dev":"nodemon server.js"},"dependencies":{"express":"4.21.2","mongoose":"8.9.0","cors":"2.8.5"}}',
    "package-lock.json": "{}",
    "server.js": """const express = require("express");
const mongoose = require("mongoose");
const app = express();
mongoose.connect(process.env.MONGODB_URI);
app.get("/api/notes", async (req, res) => res.json([]));
app.listen(3000, () => console.log("up"));
""",
}, expect={"services": [(".", "node-api", "Express")], "start": {".": "npm start"}, "databases": {".": ["mongodb"]},
           "blockers": ["PORT_HARDCODED"], "no_blockers": ["NO_START_SCRIPT", "DEV_START"]},
   answers={"budget": "free", "traffic": "demo"},
   plan_expect={"chosen_in": {".": ["render", "railway", "fly", "cloudrun", "vercel"]}, "db_in": ["MongoDB Atlas"], "total_usd": 0})

# 4. Streamlit AI app ---------------------------------------------------------------------------------------
sample("streamlit-ai", {
    "requirements.txt": "streamlit==1.41.1\nopenai==1.58.1\n",
    "streamlit_app.py": """import streamlit as st
from openai import OpenAI

st.set_page_config(page_title="Ask")
client = OpenAI()
q = st.text_input("Question")
if q:
    r = client.chat.completions.create(model="gpt-6-luna", messages=[{"role": "user", "content": q}], max_completion_tokens=300)
    st.write(r.choices[0].message.content)
""",
}, expect={"services": [(".", "python-ui", "Streamlit")], "start": {".": "streamlit run streamlit_app.py --server.port $PORT --server.address 0.0.0.0"},
           "llm": {".": True}, "env": {".": ["OPENAI_API_KEY"]}},
   answers={"budget": "free", "traffic": "demo"},
   plan_expect={"chosen_in": {".": ["streamlit_cloud", "hf_spaces", "render"]}, "total_usd": 0})

# 5. Flask + SQLite (planted trap) --------------------------------------------------------------------------
sample("flask-sqlite", {
    "requirements.txt": "flask==3.1.0\n",
    "app.py": """import os
import sqlite3
from flask import Flask, request, jsonify

app = Flask(__name__)
UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)


def db():
    return sqlite3.connect("notes.db")


@app.route("/notes", methods=["POST"])
def add():
    db().execute("INSERT INTO notes(text) VALUES (?)", (request.json["text"],))
    return jsonify(ok=True)


@app.route("/upload", methods=["POST"])
def upload():
    f = request.files["file"]
    f.save(os.path.join(UPLOAD_DIR, f.filename))
    return "ok"


if __name__ == "__main__":
    app.run(debug=True)
""",
}, expect={"services": [(".", "python-web", "Flask")], "databases": {".": ["sqlite"]}, "local_files": {".": True},
           "blockers": ["BIND_LOCALHOST", "NO_PROD_SERVER", "NO_RUNTIME_VERSION"]},
   answers={"budget": "free", "traffic": "some"},
   plan_expect={"host_critical": ["SQLite", "uploaded files"], "db_in": ["Neon (Postgres)", "Railway database (Postgres)"],
                "storage": True, "total_usd": 0})

# 6. Vite SPA + FastAPI, localhost URL, router without rewrite, CORS only localhost ------------------------
sample("vite-spa-api", {
    "web/package.json": '{"name":"web","scripts":{"dev":"vite","build":"vite build"},"dependencies":{"react":"18.3.1","react-dom":"18.3.1","react-router-dom":"6.28.0"},"devDependencies":{"vite":"6.0.5"}}',
    "web/package-lock.json": "{}",
    "web/index.html": "<div id=root></div>",
    "web/src/main.jsx": """import { createRoot } from "react-dom/client";
import { BrowserRouter, Routes, Route } from "react-router-dom";
function App() {
  async function load() { const r = await fetch("http://localhost:8000/api/tasks"); return r.json(); }
  return <Routes><Route path="/" element={<p onClick={load}>Home</p>} /><Route path="/tasks" element={<p>Tasks</p>} /></Routes>;
}
createRoot(document.getElementById("root")).render(<BrowserRouter><App /></BrowserRouter>);
""",
    "api/requirements.txt": "fastapi==0.115.6\nuvicorn==0.34.0\n",
    "api/main.py": """from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"])


@app.get("/api/tasks")
def tasks():
    return []
""",
}, expect={"services": [("api", "python-api", "FastAPI"), ("web", "static", "Vite")],
           "blockers": ["LOCALHOST_URL", "SPA_REFRESH_404", "CORS_LOCAL_ONLY"], "output_dir": {"web": "dist"}},
   answers={"budget": "small", "traffic": "some"},
   plan_expect={"chosen_in": {"web": ["vercel", "netlify", "cloudflare"], "api": ["render", "railway", "fly", "cloudrun", "vercel"]},
                "configs_include": ["web/vercel.json", "web/netlify.toml"], "connect_step": True})

# 7. FastAPI with websockets, uploads, an in-app scheduler and PyTorch --------------------------------------
sample("fastapi-heavy", {
    "requirements.txt": "fastapi==0.115.6\nuvicorn==0.34.0\napscheduler==3.11.0\ntorch==2.5.1\npython-multipart==0.0.20\n",
    "main.py": """import shutil
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, UploadFile, WebSocket

app = FastAPI()
sched = BackgroundScheduler()
sched.add_job(lambda: None, "interval", hours=1)
sched.start()


@app.post("/upload")
async def upload(file: UploadFile):
    with open(f"data/{file.filename}", "wb") as out:
        shutil.copyfileobj(file.file, out)
    return {"ok": True}


@app.websocket("/ws")
async def ws(socket: WebSocket):
    await socket.accept()
""",
}, expect={"services": [(".", "python-api", "FastAPI")], "websockets": {".": True}, "scheduler": {".": True},
           "local_files": {".": True}, "heavy": {".": ["PyTorch"]}},
   answers={"budget": "small", "traffic": "some"},
   plan_expect={"not_chosen": {".": ["vercel", "netlify", "cloudflare"]}, "rejected_reason": {".": {"vercel": "websockets"}},
                "host_critical": ["uploaded files"], "always_on": True})

# 8. Next.js static export that also has API routes ---------------------------------------------------------
sample("next-export-api", {
    "package.json": '{"name":"x","scripts":{"build":"next build","start":"next start"},"dependencies":{"next":"15.1.0","react":"19.0.0","react-dom":"19.0.0"}}',
    "package-lock.json": "{}",
    "next.config.js": "module.exports = { output: 'export' };\n",
    "app/page.tsx": "export default function P() { return <p>x</p>; }\n",
    "app/api/hello/route.ts": "export async function GET() { return Response.json({ hi: 1 }); }\n",
}, expect={"services": [(".", "static", "Next.js")], "blockers": ["NEXT_EXPORT_API"]},
   answers={"budget": "free", "traffic": "demo"}, plan_expect={})

# 9. Django with empty ALLOWED_HOSTS and no static setup ----------------------------------------------------
sample("django-site", {
    "requirements.txt": "django==5.1.4\ngunicorn==23.0.0\n",
    "manage.py": "import os, sys\nif __name__ == '__main__':\n    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'site_cfg.settings')\n    from django.core.management import execute_from_command_line\n    execute_from_command_line(sys.argv)\n",
    "site_cfg/__init__.py": "",
    "site_cfg/settings.py": "DEBUG = False\nALLOWED_HOSTS = []\nDATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': 'db.sqlite3'}}\n",
    "site_cfg/wsgi.py": "from django.core.wsgi import get_wsgi_application\napplication = get_wsgi_application()\n",
}, expect={"services": [(".", "python-web", "Django")], "start": {".": "gunicorn site_cfg.wsgi --bind 0.0.0.0:$PORT"},
           "blockers": ["DJANGO_ALLOWED_HOSTS", "DJANGO_STATIC"], "no_blockers": ["NO_PROD_SERVER"], "databases": {".": ["sqlite"]}},
   answers={"budget": "small", "traffic": "some"},
   plan_expect={"host_critical": ["SQLite"], "chosen_in": {".": ["render", "railway", "fly", "cloudrun"]}})

# 11. SQLite only as a fallback when DATABASE_URL is missing ------------------------------------------------
sample("sqlite-fallback", {
    "requirements.txt": "fastapi==0.115.6\nuvicorn==0.34.0\npsycopg2-binary==2.9.10\n",
    "main.py": """import os
import sqlite3
from fastapi import FastAPI

DATABASE_URL = os.getenv("DATABASE_URL")
app = FastAPI()


def conn():
    if DATABASE_URL:
        import psycopg2
        return psycopg2.connect(DATABASE_URL)
    return sqlite3.connect("local.db")
""",
}, expect={"services": [(".", "python-api", "FastAPI")]},
   answers={"budget": "small", "traffic": "some"},
   plan_expect={"host_warn": ["DATABASE_URL"], "no_host_critical": ["SQLite"]})

# 10. Already deployed: render.yaml + vercel.json present, app on Render -------------------------------------
sample("already-deployed", {
    "backend/requirements.txt": "fastapi==0.115.6\nuvicorn==0.34.0\n",
    "backend/main.py": "from fastapi import FastAPI\napp = FastAPI()\n\n\n@app.get('/status')\ndef s():\n    return {}\n",
    "render.yaml": "services:\n  - type: web\n    name: api\n    runtime: python\n    rootDir: backend\n",
    "frontend/package.json": '{"name":"fe","scripts":{"build":"vite build"},"dependencies":{"react":"18.3.1","react-dom":"18.3.1"},"devDependencies":{"vite":"6.0.5"}}',
    "frontend/package-lock.json": "{}",
    "frontend/vercel.json": '{"rewrites":[{"source":"/(.*)","destination":"/index.html"}]}',
    "frontend/index.html": "<div id=root></div>",
    "frontend/src/main.jsx": "const API = import.meta.env.VITE_API_URL || 'https://api-x1y2.onrender.com';\nfetch(`${API}/status`);\n",
}, expect={"services": [("backend", "python-api", "FastAPI"), ("frontend", "static", "Vite")], "no_blockers": ["LOCALHOST_URL", "SPA_REFRESH_404"]},
   answers={"budget": "small", "traffic": "some"},
   plan_expect={"chosen_in": {"backend": ["render"], "frontend": ["vercel"]}, "configs_exclude": ["render.yaml", "frontend/vercel.json"]})
