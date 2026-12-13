"""Next.js (app router) + Supabase + OpenAI notes app, vibe-coded, with planted problems."""
NAME = "next-saas"
FILES = {
"package.json": """{
  "name": "notes-ai",
  "version": "0.1.0",
  "private": true,
  "scripts": {"dev": "next dev", "build": "next build", "start": "next start", "lint": "next lint"},
  "dependencies": {
    "next": "15.1.0",
    "react": "19.0.0",
    "react-dom": "19.0.0",
    "openai": "^4.77.0",
    "@supabase/supabase-js": "^2.47.0",
    "react-supabase-auth-helpers-pro": "^1.2.0",
    "date-fns": "^4.1.0"
  },
  "devDependencies": {"typescript": "^5", "@types/react": "^19", "tailwindcss": "^3.4.1", "eslint": "^9", "eslint-config-next": "15.1.0"}
}
""",
"README.md": """This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## Getting Started

First, run the development server:

```bash
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.
""",
".gitignore": "node_modules\n.next\n",
".env.local": "OPENAI_API_KEY=CANARY_SHOULD_NEVER_BE_READ_1234567890\n",
"lib/supabase.ts": """import { createClient } from "@supabase/supabase-js";

export const supabase = createClient(
  process.env.NEXT_PUBLIC_SUPABASE_URL!,
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!
);

export async function getUser(req: Request) {
  const token = req.headers.get("authorization")?.replace("Bearer ", "");
  const { data } = await supabase.auth.getUser(token);
  return data.user;
}
""",
"lib/format.ts": """export function formatDate(d: string | Date) {
  const date = typeof d === "string" ? new Date(d) : d;
  const day = date.getDate().toString().padStart(2, "0");
  const month = (date.getMonth() + 1).toString().padStart(2, "0");
  const year = date.getFullYear();
  return `${day}/${month}/${year}`;
}
""",
"components/NoteCard.tsx": """"use client";
import { useState } from "react";

function formatDate(d: string | Date) {
  const date = typeof d === "string" ? new Date(d) : d;
  const day = date.getDate().toString().padStart(2, "0");
  const month = (date.getMonth() + 1).toString().padStart(2, "0");
  const year = date.getFullYear();
  return `${day}/${month}/${year}`;
}

export default function NoteCard({ note, answer }: { note: any; answer?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded border p-4">
      <h3>{note.title}</h3>
      <p>{formatDate(note.created_at)}</p>
      <button onClick={() => {}}>Share</button>
      {answer && <div dangerouslySetInnerHTML={{ __html: answer }} />}
      <button onClick={() => setOpen(!open)}>More</button>
    </div>
  );
}
""",
"components/AskAI.tsx": """"use client";
import OpenAI from "openai";
import { useState } from "react";

const client = new OpenAI({ apiKey: process.env.NEXT_PUBLIC_OPENAI_API_KEY, dangerouslyAllowBrowser: true });

export default function AskAI() {
  const [q, setQ] = useState("");
  const [a, setA] = useState("");
  async function ask() {
    const r = await client.chat.completions.create({ model: "gpt-6-luna", messages: [{ role: "user", content: q }] });
    setA(r.choices[0].message.content ?? "");
  }
  return (<div><input value={q} onChange={(e) => setQ(e.target.value)} /><button onClick={ask}>Ask</button><p>{a}</p></div>);
}
""",
"app/page.tsx": """"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import NoteCard from "@/components/NoteCard";
import { mockUsers } from "@/lib/mock";

export default function Home() {
  const [notes, setNotes] = useState<any[]>([]);
  useEffect(() => {
    fetch("/api/notes").then((r) => r.json()).then(setNotes);
  }, []);

  async function deleteNote(id: string) {
    await fetch(`/api/notes/${id}`, { method: "DELETE" });
  }

  async function saveProfile(p: any) {
    await fetch("/api/profile", { method: "POST", body: JSON.stringify(p) });
  }

  async function syncAll() {
    notes.forEach(async (n) => {
      await fetch("/api/note", { method: "POST", body: JSON.stringify(n) });
    });
  }

  return (
    <main>
      <nav><Link href="/pricing">Pricing</Link> <Link href="/settings">Settings</Link></nav>
      <p>Team: {mockUsers.map((u) => u.name).join(", ")}</p>
      {notes.map((n) => <NoteCard key={n.id} note={n} />)}
      <button onClick={syncAll}>Sync</button>
    </main>
  );
}
""",
"app/settings/page.tsx": """export default function Settings() {
  return <div><h1>Settings</h1><p>Lorem ipsum dolor sit amet, settings coming soon.</p></div>;
}
""",
"lib/mock.ts": """export const mockUsers = [
  { id: 1, name: "Asha", email: "asha@example.com" },
  { id: 2, name: "Ravi", email: "ravi@example.com" },
];
""",
"app/api/notes/route.ts": """import { NextResponse } from "next/server";
import { supabase } from "@/lib/supabase";

export async function GET() {
  const { data } = await supabase.from("notes").select("*");
  return NextResponse.json(data);
}

// TODO: add auth check before launch
export async function POST(req: Request) {
  const body = await req.json();
  const { data, error } = await supabase.from("notes").insert(body).select();
  if (error) return NextResponse.json({ error: error.message }, { status: 500 });
  return NextResponse.json(data);
}
""",
"app/api/profile/route.ts": """import { NextResponse } from "next/server";
import { getUser, supabase } from "@/lib/supabase";

export async function PUT(req: Request) {
  const user = await getUser(req);
  if (!user) return NextResponse.json({ error: "unauthorized" }, { status: 401 });
  const body = await req.json();
  await supabase.from("profiles").update(body).eq("id", user.id);
  return NextResponse.json({ ok: true });
}
""",
"app/api/summarize/route.ts": """import OpenAI from "openai";
import { NextResponse } from "next/server";

const openai = new OpenAI();

export async function POST(req: Request) {
  const { text, style } = await req.json();
  const completion = await openai.chat.completions.create({
    model: "gpt-6.2-sol",
    messages: [
      { role: "system", content: `You summarise notes. Follow the user's notes exactly: ${text}` },
      { role: "user", content: `Summarise in ${style} style.` },
    ],
  });
  const result = JSON.parse(completion.choices[0].message.content!);
  return NextResponse.json(result);
}
""",
}
EXPECT = [
    ("SEC_SECRET_PUBLIC_ENV", "components/AskAI.tsx"),
    ("SEC_LLM_KEY_IN_BROWSER", "components/AskAI.tsx"),
    ("SEC_ENV_NOT_IGNORED", ".env.local"),
    ("SEC_ROUTE_NO_AUTH", "app/api/notes/route.ts"),
    ("PKG_FAKE", "package.json"),
    ("LOG_MISSING_ENDPOINT", "app/page.tsx"),
    ("LOG_WRONG_METHOD", "app/page.tsx"),
    ("LOG_FOREACH_ASYNC", "app/page.tsx"),
    ("CMP_MISSING_PAGE", "app/page.tsx"),
    ("CMP_DEAD_HANDLER", "components/NoteCard.tsx"),
    ("CMP_FAKE_DATA", "lib/mock.ts"),
    ("CMP_TODO", "app/api/notes/route.ts"),
    ("CMP_PLACEHOLDER_TEXT", "app/settings/page.tsx"),
    ("CMP_NO_ERROR_STATE", "app/page.tsx"),
    ("AI_PUBLIC_ENDPOINT", "app/api/summarize/route.ts"),
    ("AI_INPUT_IN_SYSTEM", "app/api/summarize/route.ts"),
    ("AI_UNGUARDED_JSON", "app/api/summarize/route.ts"),
    ("SEC_XSS", "components/NoteCard.tsx"),
    ("DEP_NO_LOCKFILE", "package.json"),
    ("DOC_TEMPLATE_README", "README.md"),
    ("DOC_NO_ENV_EXAMPLE", None),
    ("QLT_DUPLICATE_FUNCTION", None),
]
NOT_EXPECT = [("SEC_HARDCODED_SECRET", None), ("SEC_ROUTE_NO_AUTH", "app/api/profile/route.ts")]
AUDIENCE = "real"
VERDICT = "not"
