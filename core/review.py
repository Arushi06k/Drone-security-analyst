"""Operator disposition is separate from the underlying rule and its evidence."""
import sqlite3
from contextlib import closing


def review(db_path, decision_id, disposition=None):
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS reviews (decision_id TEXT PRIMARY KEY, result TEXT NOT NULL)")
        if disposition is not None:
            if disposition not in ("Unreviewed","Confirmed","Dismissed"):
                raise ValueError("Unknown review disposition")
            db.execute("INSERT INTO reviews VALUES (?,?) ON CONFLICT(decision_id) DO UPDATE SET result=excluded.result",
                       (decision_id,disposition))
        row=db.execute("SELECT result FROM reviews WHERE decision_id=?",(decision_id,)).fetchone()
        return row[0] if row else "Unreviewed"
