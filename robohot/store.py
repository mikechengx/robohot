"""SQLite 存储：原始条目 raw + 事件聚类 clusters。"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS raw (
  id TEXT PRIMARY KEY, source TEXT, url TEXT, title TEXT, summary TEXT,
  published TEXT, lang TEXT, weight REAL, first_party INTEGER, fetched_at TEXT,
  triage TEXT, event_key TEXT, cluster_id INTEGER, lane TEXT DEFAULT 'robotics', engagement INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS raw_pub ON raw(published);
CREATE TABLE IF NOT EXISTS clusters (
  id INTEGER PRIMARY KEY AUTOINCREMENT, event_key TEXT, first_seen TEXT,
  cat TEXT, data TEXT, score INTEGER, dirty INTEGER DEFAULT 1, updated_at TEXT
);
CREATE INDEX IF NOT EXISTS cl_key ON clusters(event_key);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: str = "data/robohot.db"):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(raw)")}
        for col, ddl in (("lane", "TEXT DEFAULT 'robotics'"), ("engagement", "INTEGER DEFAULT 0"), ("image", "TEXT DEFAULT ''")):
            if col not in cols:  # 旧数据库自动升级
                self.db.execute(f"ALTER TABLE raw ADD COLUMN {col} {ddl}")

    def add_raw(self, items) -> int:
        n = 0
        for i in items:
            cur = self.db.execute(
                "INSERT OR IGNORE INTO raw(id,source,url,title,summary,published,lang,weight,first_party,fetched_at,lane,engagement,image)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (i.id, i.source, i.url, i.title, i.summary, i.published.isoformat(), i.lang,
                 i.weight, int(i.first_party), now(), i.lane, i.engagement, i.image))
            if not cur.rowcount:  # 已存在：刷新热度信号（点赞会随时间增长），补上之前没有的配图
                self.db.execute("UPDATE raw SET engagement=MAX(engagement,?), image=CASE WHEN COALESCE(image,'')='' THEN ? ELSE image END WHERE id=?",
                                (i.engagement, i.image, i.id))
            n += cur.rowcount
        self.db.commit()
        return n

    def untriaged(self, since: str, limit: int = 400, *, journal_since: str | None = None):
        return self.db.execute(
            "SELECT * FROM raw WHERE triage IS NULL AND "
            "(published >= ? OR (lane = 'journal' AND published >= ?)) ORDER BY published DESC LIMIT ?",
            (since, journal_since or since, limit)).fetchall()

    def set_triage(self, rid: str, triage: dict):
        self.db.execute("UPDATE raw SET triage=?, event_key=? WHERE id=?",
                        (json.dumps(triage, ensure_ascii=False), triage.get("event_key"), rid))

    def unclustered(self):
        return self.db.execute(
            "SELECT * FROM raw WHERE cluster_id IS NULL AND triage IS NOT NULL "
            "AND json_extract(triage,'$.relevant')=1 ORDER BY published").fetchall()

    def clusters_since(self, since: str):
        return self.db.execute("SELECT * FROM clusters WHERE first_seen >= ?", (since,)).fetchall()

    def new_cluster(self, event_key: str, first_seen: str, cat: str) -> int:
        cur = self.db.execute("INSERT INTO clusters(event_key,first_seen,cat,updated_at) VALUES(?,?,?,?)",
                              (event_key, first_seen, cat, now()))
        return cur.lastrowid

    def assign(self, rid: str, cid: int):
        self.db.execute("UPDATE raw SET cluster_id=? WHERE id=?", (cid, rid))
        self.db.execute("UPDATE clusters SET dirty=1 WHERE id=?", (cid,))

    def members(self, cid: int):
        return self.db.execute("SELECT * FROM raw WHERE cluster_id=? ORDER BY first_party DESC, weight DESC",
                               (cid,)).fetchall()

    def dirty_clusters(self):
        return self.db.execute("SELECT * FROM clusters WHERE dirty=1").fetchall()

    def save_cluster(self, cid: int, data: dict):
        self.db.execute("UPDATE clusters SET data=?, score=?, cat=?, dirty=0, updated_at=? WHERE id=?",
                        (json.dumps(data, ensure_ascii=False), data.get("score", 0), data.get("cat"), now(), cid))

    def set_image(self, rid: str, url: str):
        """url 为 '-' 表示补抓过但没找到，避免下一轮重复请求。"""
        self.db.execute("UPDATE raw SET image=? WHERE id=?", (url, rid))

    def commit(self):
        self.db.commit()
