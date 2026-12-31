"""每次运行绑定一份证据快照。只持久化主动保存的受众偏好。"""
import json
import sqlite3
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
LIB = json.loads((ROOT / "data/library.json").read_text(encoding="utf-8"))
AUDIENCES = ("大学生", "高中生", "普通读者", "小学生")


class Store:
    def __init__(self, file=":memory:"):
        self.db = sqlite3.connect(file, check_same_thread=False)
        self.db.executescript("""
        PRAGMA temp_store=MEMORY;
        CREATE TABLE IF NOT EXISTS preferences(
          code TEXT PRIMARY KEY CHECK(code='reader'), value TEXT NOT NULL);
        CREATE TEMP TABLE runs(
          rid TEXT PRIMARY KEY, created REAL NOT NULL, payload TEXT NOT NULL);
        CREATE TEMP TABLE steps(
          rid TEXT, seq INTEGER, agent TEXT, action TEXT, outcome TEXT, PRIMARY KEY(rid,seq));
        """)

    def reader(self):
        r = self.db.execute("SELECT value FROM preferences WHERE code='reader'").fetchone()
        return r[0] if r and r[0] in AUDIENCES else ""

    def remember(self, value):
        if value not in (*AUDIENCES, ""):
            raise ValueError("请选择预设受众。")
        with self.db:
            self.db.execute("DELETE FROM preferences")
            if value:
                self.db.execute("INSERT INTO preferences VALUES('reader',?)", (value,))
        return self.reader()

    def save(self, result):
        rid = uuid4().hex
        body = {k:v for k,v in result.items() if k!="log"}
        with self.db:
            self.db.execute("INSERT INTO runs VALUES(?,?,?)",
                            (rid, time.time(), json.dumps(body,ensure_ascii=False)))
            self.db.executemany("INSERT INTO steps VALUES(?,?,?,?,?)",
                [(rid,i,*row) for i,row in enumerate(result["log"])])
            self.db.execute("DELETE FROM runs WHERE rid IN (SELECT rid FROM runs ORDER BY created DESC LIMIT -1 OFFSET 30)")
            self.db.execute("DELETE FROM steps WHERE rid NOT IN (SELECT rid FROM runs)")
        return rid

    def read(self, rid):
        row = self.db.execute("SELECT payload FROM runs WHERE rid=?", (rid,)).fetchone()
        if not row:
            raise ValueError("记录已失效，请重新运行。")
        log = self.db.execute("SELECT agent,action,outcome FROM steps WHERE rid=? ORDER BY seq",(rid,))
        return dict(json.loads(row[0]),rid=rid,log=[list(r) for r in log])
