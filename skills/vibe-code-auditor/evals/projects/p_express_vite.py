"""Express API + Vite React front end (JavaScript), with a Groq agent."""
NAME = "express-vite"
FILES = {
"package.json": """{
  "name": "todo-agent",
  "private": true,
  "type": "module",
  "scripts": {"dev": "vite", "server": "node server/index.js", "build": "vite build"},
  "dependencies": {
    "express": "^4.21.2",
    "cors": "^2.8.5",
    "pg": "^8.13.1",
    "groq-sdk": "*",
    "axois": "^1.0.2",
    "react": "^18.3.1",
    "react-dom": "^18.3.1",
    "lodash": "^4.17.21"
  },
  "devDependencies": {"vite": "^6.0.5", "@vitejs/plugin-react": "^4.3.4"}
}
""",
"package-lock.json": "{}\n",
"README.md": """# Todo Agent

An AI todo list.

## Setup

```
npm install
npm run dev:all
```
""",
".gitignore": "node_modules\n.env\n",
".env.example": "GROQ_API_KEY={{FAKE_GROQ_KEY}}\nDATABASE_URL=\n",
"server/index.js": """import express from "express";
import cors from "cors";
import pg from "pg";
import { exec } from "child_process";
import Groq from "groq-sdk";

const app = express();
app.use(cors());
app.use(express.json());
const db = new pg.Pool({ connectionString: process.env.DATABASE_URL });
const groq = new Groq({ apiKey: process.env.GROQ_API_KEY });

app.get("/api/todos", async (req, res) => {
  const { rows } = await db.query("SELECT * FROM todos");
  res.json(rows);
});

app.get("/api/users/:id", async (req, res) => {
  const { rows } = await db.query(`SELECT * FROM users WHERE id = ${req.params.id}`);
  res.json(rows[0]);
});

app.post("/api/export", (req, res) => {
  exec(`pandoc ${req.body.file} -o out.pdf`, () => res.send("ok"));
});

app.post("/api/chat", async (req, res) => {
  const messages = [{ role: "user", content: req.body.message }];
  while (true) {
    const r = await groq.chat.completions.create({ model: "openai/gpt-oss-20b", messages });
    const msg = r.choices[0].message;
    if (!msg.tool_calls) return res.json({ reply: msg.content });
    for (const call of msg.tool_calls) {
      const result = eval(call.function.arguments);
      messages.push({ role: "tool", content: String(result), tool_call_id: call.id });
    }
  }
});

app.listen(3001);
""",
"src/main.jsx": """import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App.jsx";
ReactDOM.createRoot(document.getElementById("root")).render(<App />);
""",
"src/App.jsx": """import { useEffect, useState } from "react";
import axios from "axois";
import Groq from "groq-sdk";

const groq = new Groq({ apiKey: import.meta.env.VITE_GROQ_API_KEY, dangerouslyAllowBrowser: true });

async function saveTodo(t) {
  await fetch("/api/todos", { method: "POST", body: JSON.stringify(t) });
}

export default function App() {
  const [todos, setTodos] = useState([]);
  useEffect(() => {
    fetch("/api/todos").then((r) => r.json()).then(setTodos);
  }, []);

  function add(text) {
    const t = { text, done: false };
    setTodos([...todos, t]);
    saveTodo(t);
  }

  async function remove(id) {
    try {
      await fetch("/api/todo/delete", { method: "POST", body: JSON.stringify({ id }) });
    } catch (e) {}
  }

  function showReply(reply) {
    document.getElementById("reply").innerHTML = reply;
  }

  return (
    <div>
      {todos.map((t) => <div key={t.id} onClick={() => remove(t.id)}>{t.text}</div>)}
      <button onClick={() => add("new")}>Add</button>
      <div id="reply"></div>
    </div>
  );
}
""",
}
EXPECT = [
    ("SEC_CORS_ANY", "server/index.js"),
    ("SEC_SQL_INJECTION", "server/index.js"),
    ("SEC_SHELL", "server/index.js"),
    ("SEC_SECRET_PUBLIC_ENV", "src/App.jsx"),
    ("SEC_LLM_KEY_IN_BROWSER", "src/App.jsx"),
    ("SEC_KEY_IN_ENV_EXAMPLE", ".env.example"),
    ("SEC_XSS", "src/App.jsx"),
    ("PKG_TYPO", "package.json"),
    ("PKG_VERY_NEW", "package.json"),
    ("AI_PUBLIC_ENDPOINT", "server/index.js"),
    ("AI_UNBOUNDED_LOOP", "server/index.js"),
    ("AI_OUTPUT_TO_SINK", "server/index.js"),
    ("AI_NO_MAX_TOKENS", "server/index.js"),
    ("LOG_MISSING_ENDPOINT", "src/App.jsx"),
    ("LOG_NOT_AWAITED", "src/App.jsx"),
    ("LOG_SWALLOWED_ERROR", "src/App.jsx"),
    ("CMP_NO_LOADING_STATE", "src/App.jsx"),
    ("CMP_NO_ERROR_STATE", "src/App.jsx"),
    ("DEP_UNPINNED", "package.json"),
    ("DEP_UNUSED", "package.json"),
    ("DOC_WRONG_COMMAND", "README.md"),
]
NOT_EXPECT = [("DEP_NO_LOCKFILE", None), ("SEC_ENV_NOT_IGNORED", None), ("DOC_NO_ENV_EXAMPLE", None)]
AUDIENCE = "real"
VERDICT = "not"
