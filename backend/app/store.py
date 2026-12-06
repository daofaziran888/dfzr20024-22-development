"""Durable module records; a write transaction holds its snapshot through validation.

事务可重入：领域服务之间相互调用时，内层写操作在同一连接上建立 SAVEPOINT，
并共享外层的内存快照；只有最外层事务提交时才统一落库。
"""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import itertools
import json
import os
from pathlib import Path
import sqlite3

from app.seed import SEED_ROWS


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # 活动事务：{"db", "records": {模块: 行列表}, "depth": 嵌套深度}
        self.active = ContextVar("workbench_transaction", default=None)
        self._sp = itertools.count(1)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def edit_modules(self, *modules: str):
        """一次事务内同时写多个模块；嵌套调用复用外层连接并以 SAVEPOINT 隔离。"""
        tx = self.active.get()
        if tx is not None:
            # 内层事务：同一连接、同一内存快照，SAVEPOINT 保证异常可回滚到内层之前
            savepoint = f"sp_{next(self._sp)}"
            db = tx["db"]
            db.execute(f"SAVEPOINT {savepoint}")
            for module in modules:
                tx["records"].setdefault(module, self.read(db, module))
            tx["depth"] += 1
            token = self.active.set(tx)
            try:
                yield tx["records"]
                db.execute(f"RELEASE SAVEPOINT {savepoint}")
            except Exception:
                db.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                db.execute(f"RELEASE SAVEPOINT {savepoint}")
                raise
            finally:
                tx["depth"] -= 1
                self.active.reset(token)
            return

        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            records = {module: self.read(db, module) for module in modules}
            tx = {"db": db, "records": records, "depth": 1}
            token = self.active.set(tx)
            try:
                yield records
                for module, rows in records.items():
                    db.execute(
                        "UPDATE modules SET records=? WHERE name=?",
                        (json.dumps(rows, ensure_ascii=False), module),
                    )
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
            finally:
                self.active.reset(token)

    @contextmanager
    def edit(self, module):
        with self.edit_modules(module) as bucket:
            yield bucket[module]

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        tx = self.active.get()
        if tx is not None:
            records = tx["records"]
            if module not in records:  # 事务内首次读取其他模块，纳入同一快照
                records[module] = self.read(tx["db"], module)
            return records[module]
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
