from __future__ import annotations
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .paths import ROOT

DB = ROOT / "data" / "verity.sqlite3"


def connect():
    DB.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB, timeout=10)
    conn.execute("CREATE TABLE IF NOT EXISTS reports (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, mode TEXT NOT NULL, input TEXT NOT NULL, body TEXT NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS sources (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
    return conn


def save(report):
    with closing(connect()) as db, db:
        db.execute("INSERT OR REPLACE INTO reports VALUES (?,?,?,?,?)", (report["id"], report["created_at"], report["mode"], report["input"], json.dumps(report, ensure_ascii=False)))


def get(report_id):
    with closing(connect()) as db, db:
        row = db.execute("SELECT body FROM reports WHERE id=?", (report_id,)).fetchone()
    return json.loads(row[0]) if row else None


def history():
    with closing(connect()) as db, db:
        rows = db.execute("SELECT body FROM reports ORDER BY created_at DESC LIMIT 100").fetchall()
    return [{"id": r["id"], "created_at": r["created_at"], "mode": r["mode"], "input": r["input"], "summary": r["summary"]} for r in (json.loads(row[0]) for row in rows)]


def remove_report(report_id):
    with closing(connect()) as db, db:
        db.execute("DELETE FROM reports WHERE id=?", (report_id,))


def library():
    with closing(connect()) as db, db:
        return [dict(json.loads(body), library_id=key) for key,body in db.execute("SELECT id,body FROM sources ORDER BY rowid DESC")]


def store_sources(items):
    from .core import clean_sources
    from hashlib import sha256
    if not isinstance(items,list) or len(items)>20 or any(not isinstance(s,dict) for s in items):
        raise ValueError('一次最多保存 20 条资料。')
    with closing(connect()) as db, db:
        for item in items:
            cleaned=clean_sources([item])
            if not cleaned:
                raise ValueError('资料需要有效的网址和证据原文。')
            s=cleaned[0]
            key=sha256((s['url']+'\n'+s['excerpt']).encode()).hexdigest()
            db.execute("INSERT OR REPLACE INTO sources VALUES (?,?)",(key,json.dumps(s,ensure_ascii=False)))


def remove_source(key):
    with closing(connect()) as db, db:
        db.execute("DELETE FROM sources WHERE id=?",(key,))
