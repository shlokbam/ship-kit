"""Code that LOOKS risky but is fine. Every rule listed in NOT_EXPECT must stay silent."""
NAME = "traps"
FILES = {
"package.json": """{
  "name": "traps",
  "private": true,
  "scripts": {"dev": "vite", "server": "node server.js"},
  "dependencies": {"express": "4.21.2", "cors": "2.8.5", "pg": "8.13.1", "firebase": "11.1.0", "dompurify": "3.2.3",
                   "react": "18.3.1", "react-dom": "18.3.1", "@supabase/supabase-js": "2.47.10", "openai": "4.77.0"},
  "devDependencies": {"vite": "6.0.5", "@vitejs/plugin-react": "4.3.4"}
}
""",
"package-lock.json": "{}\n",
"README.md": "# Traps\n\nLooks scary, is fine.\n\n```\nnpm install\nnpm run dev\n```\n",
"LICENSE": "MIT\n",
".gitignore": ".env\nnode_modules\n",
".env.example": "OPENAI_API_KEY=your-openai-key-here\nDATABASE_URL=postgres://user:password@localhost:5432/app\nVITE_FIREBASE_API_KEY=\nVITE_SUPABASE_URL=\nVITE_SUPABASE_ANON_KEY=\nFRONTEND_URL=\nWEBHOOK_SECRET=\n",
"src/firebase.js": """import { initializeApp } from "firebase/app";

const firebaseConfig = {
  apiKey: "{{FAKE_FIREBASE_KEY}}",
  authDomain: "traps-demo.firebaseapp.com",
  projectId: "traps-demo",
};
export const fb = initializeApp(firebaseConfig);
""",
"src/supabase.js": """import { createClient } from "@supabase/supabase-js";
export const supabase = createClient(import.meta.env.VITE_SUPABASE_URL, import.meta.env.VITE_SUPABASE_ANON_KEY);
""",
"src/Profile.jsx": """import { useEffect, useState } from "react";
import DOMPurify from "dompurify";

export default function Profile({ bio }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const res = await fetch("/api/me");
        if (!res.ok) throw new Error("failed");
        const data = await res.json();
        if (!cancelled) setUser(data);
      } catch (e) {
        setError("Could not load your profile");
      } finally {
        setLoading(false);
      }
    }
    load();
    return () => { cancelled = true; };
  }, []);
  // placeholder text below is an input hint, not page content
  return (
    <form onSubmit={(e) => { e.preventDefault(); save(); }}>
      {loading && <p>Loading</p>}
      {error && <p>{error}</p>}
      <input placeholder="Your name" />
      <div dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(bio) }} />
      <button type="submit">Save</button>
      <button>Also submits (inside the form)</button>
    </form>
  );
  function save() { return fetch("/api/me", { method: "PUT" }); }
}
""",
"server.js": """import express from "express";
import cors from "cors";
import pg from "pg";
import crypto from "node:crypto";
import OpenAI from "openai";

const app = express();
app.use(cors({ origin: process.env.FRONTEND_URL }));
app.use(express.json());
const db = new pg.Pool({ connectionString: process.env.DATABASE_URL });
const openai = new OpenAI({ timeout: 20000 });

function requireAuth(req, res, next) {
  if (!req.headers.authorization) return res.status(401).end();
  next();
}

app.post("/api/login", async (req, res) => {
  const { rows } = await db.query("SELECT id, password_hash FROM users WHERE email = $1", [req.body.email]);
  res.json({ ok: rows.length === 1 });
});

app.post("/api/webhook", (req, res) => {
  const sig = crypto.createHmac("sha256", process.env.WEBHOOK_SECRET).update(JSON.stringify(req.body)).digest("hex");
  res.json({ ok: sig === req.headers["x-signature"] });
});

app.get("/api/me", requireAuth, async (req, res) => {
  const { rows } = await db.query("SELECT * FROM users WHERE id = $1", [req.headers["x-user"]]);
  res.json(rows[0]);
});

app.put("/api/me", requireAuth, async (req, res) => {
  await db.query("UPDATE users SET name = $1 WHERE id = $2", [req.body.name, req.headers["x-user"]]);
  res.json({ ok: true });
});

app.post("/api/tag", requireAuth, async (req, res) => {
  const r = await openai.chat.completions.create({
    model: "gpt-6-luna", max_completion_tokens: 50,
    messages: [{ role: "system", content: "Return one tag for the text." }, { role: "user", content: req.body.text }],
  });
  let tag = "other";
  try {
    tag = JSON.parse(r.choices[0].message.content).tag;
  } catch (e) {
    tag = "other";
  }
  res.json({ tag });
});

const message = "TODO lists are a feature name here, not a note";
app.listen(3000);
""",
"ml/train.py": """import torch
import yaml


def evaluate(model, loader):
    model.eval()
    with torch.no_grad():
        return sum(model(x).sum().item() for x in loader)


def load_cfg(path):
    with open(path) as f:
        return yaml.safe_load(f)


def run_query(conn, user_id):
    cur = conn.cursor()
    cur.execute("SELECT * FROM runs WHERE user_id = %s", (user_id,))
    return cur.fetchall()
""",
"ml/requirements.txt": "torch==2.5.1\npyyaml==6.0.2\n",
}
NOT_EXPECT = [
    ("SEC_HARDCODED_SECRET", None), ("SEC_SECRET_PUBLIC_ENV", None), ("SEC_KEY_IN_ENV_EXAMPLE", None),
    ("SEC_SQL_INJECTION", None), ("SEC_EVAL", None), ("SEC_XSS", None), ("SEC_CORS_ANY", None),
    ("SEC_ROUTE_NO_AUTH", None), ("SEC_NO_AUTH", None), ("SEC_UNSAFE_DESERIALIZE", None), ("SEC_LLM_KEY_IN_BROWSER", None),
    ("CMP_TODO", None), ("CMP_PLACEHOLDER_TEXT", None), ("CMP_DEAD_HANDLER", None), ("CMP_NO_LOADING_STATE", None),
    ("CMP_NO_ERROR_STATE", None), ("AI_UNGUARDED_JSON", None), ("AI_PUBLIC_ENDPOINT", None), ("AI_NO_MAX_TOKENS", None),
    ("LOG_NOT_AWAITED", None), ("LOG_MISSING_ENDPOINT", None), ("DOC_ENV_UNDOCUMENTED", None), ("DOC_NO_ENV_EXAMPLE", None),
    ("PKG_FAKE", None), ("DEP_UNDECLARED", None),
]
EXPECT = []
AUDIENCE = "real"
VERDICT = None
