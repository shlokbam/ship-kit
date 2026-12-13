"""FastAPI + OpenAI + SQLite 'ask your data' app, vibe-coded, with planted problems."""
NAME = "fastapi-llm"
FILES = {
"requirements.txt": """fastapi
uvicorn
openai
requests
pydantic
fastapi-jwt-simplified-auth
""",
"config.py": """import os

OPENAI_KEY = "{{FAKE_OPENAI_KEY}}"
DB_PATH = os.getenv("DB_PATH", "app.db")
SMTP_HOST = os.environ["SMTP_HOST"]
""",
"main.py": """import json
import sqlite3
import time
import os
import sys

import httpx
import requests
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from openai import OpenAI
from pydantic import BaseModel

from config import OPENAI_KEY, DB_PATH

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
client = OpenAI(api_key=OPENAI_KEY)


class Ask(BaseModel):
    question: str
    email: str


def db():
    return sqlite3.connect(DB_PATH)


async def send_email(to: str, body: str):
    async with httpx.AsyncClient() as c:
        await c.post("https://mail.example.com/send", json={"to": to, "body": body})


def ask_model(question: str) -> str:
    while True:
        try:
            resp = client.chat.completions.create(
                model="gpt-6.2-sol",
                messages=[
                    {"role": "system", "content": f"You write SQLite queries for the sales table. The user asked: {question}"},
                    {"role": "user", "content": question},
                ],
            )
            return resp.choices[0].message.content
        except Exception:
            time.sleep(1)


@app.get("/customers")
def customers(name: str):
    cur = db().cursor()
    cur.execute(f"SELECT * FROM customers WHERE name = '{name}'")
    return cur.fetchall()


@app.post("/ask")
async def ask(body: Ask):
    sql = ask_model(body.question)
    cur = db().cursor()
    cur.execute(sql)
    rows = cur.fetchall()
    send_email(body.email, str(rows))
    time.sleep(0.5)
    return {"rows": rows}


@app.post("/insights")
def insights(body: Ask):
    resp = client.chat.completions.create(model="gpt-6-luna", messages=[{"role": "user", "content": body.question}],
                                          response_format={"type": "json_object"})
    data = json.loads(resp.choices[0].message.content)
    return data


@app.get("/rates")
def rates():
    r = requests.get("https://api.exchangerate.example/latest")
    try:
        return r.json()
    except Exception:
        pass


def export_report(fmt: str):
    raise NotImplementedError


@app.get("/export")
def export(fmt: str = "csv"):
    return export_report(fmt)
""",
}
EXPECT = [
    ("SEC_HARDCODED_SECRET", "config.py"),
    ("SEC_CORS_ANY", "main.py"),
    ("SEC_SQL_INJECTION", "main.py"),
    ("SEC_NO_AUTH", "main.py"),
    ("PKG_FAKE", "requirements.txt"),
    ("LOG_NOT_AWAITED", "main.py"),
    ("LOG_BLOCKING_IN_ASYNC", "main.py"),
    ("LOG_NO_TIMEOUT", "main.py"),
    ("LOG_SWALLOWED_ERROR", "main.py"),
    ("CMP_NOT_IMPLEMENTED", "main.py"),
    ("AI_UNLIMITED_RETRIES", "main.py"),
    ("AI_OUTPUT_TO_SINK", "main.py"),
    ("AI_UNGUARDED_JSON", "main.py"),
    ("AI_INPUT_IN_SYSTEM", "main.py"),
    ("AI_NO_MAX_TOKENS", None),
    ("AI_PUBLIC_ENDPOINT", "main.py"),
    ("DEP_UNDECLARED", "main.py"),
    ("DEP_UNPINNED", "requirements.txt"),
    ("QLT_UNUSED_IMPORT", "main.py"),
    ("DOC_NO_README", None),
    ("DOC_NO_ENV_EXAMPLE", None),
]
NOT_EXPECT = []
AUDIENCE = "real"
VERDICT = "not"
