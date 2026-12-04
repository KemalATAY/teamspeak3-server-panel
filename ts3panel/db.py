"""Durable data lives outside release folders. Never reset a running database."""
import contextlib
import datetime as dt
import json
import sqlite3
from pathlib import Path

SCHEMA = 1


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA:
                raise RuntimeError("Veri sürümü bu programdan yeni. Önceki sürüme veri yedeğiyle dönün.")
            if version == 0:
                db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS modules(id TEXT PRIMARY KEY, enabled INTEGER NOT NULL,
                    config TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, at TEXT NOT NULL,
                    kind TEXT NOT NULL, message TEXT NOT NULL, detail TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, kind TEXT NOT NULL,
                    payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', result TEXT,
                    created TEXT NOT NULL);
                PRAGMA user_version=1;
                COMMIT;
                """)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute('CREATE TABLE IF NOT EXISTS voice_people(uid TEXT PRIMARY KEY, name TEXT NOT NULL)')

    @contextlib.contextmanager
    def connect(self):
        db = sqlite3.connect(str(self.path), timeout=15)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def modules(self):
        with self.connect() as db:
            return {r['id']: {'enabled': bool(r['enabled']), 'config': json.loads(r['config'])}
                    for r in db.execute('SELECT * FROM modules')}

    def seed(self, registry):
        with self.connect() as db:
            for name, module in registry.items():
                db.execute('INSERT OR IGNORE INTO modules VALUES(?,?,?)',
                           (name, int(module.enabled), json.dumps(module.defaults(), ensure_ascii=False)))

    def save_module(self, name, enabled, config):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO modules VALUES(?,?,?)',
                       (name, int(enabled), json.dumps(config, ensure_ascii=False)))

    def restore_modules(self, modules, general=None):
        with self.connect() as db:
            for name, value in modules.items():
                db.execute('INSERT OR REPLACE INTO modules VALUES(?,?,?)',
                           (name, int(value['enabled']), json.dumps(value['config'], ensure_ascii=False)))
            if general is not None:
                db.execute('INSERT OR REPLACE INTO state VALUES(?,?)',
                           ('general', json.dumps(general, ensure_ascii=False)))

    def get(self, key, default=None):
        with self.connect() as db:
            row = db.execute('SELECT value FROM state WHERE key=?', (key,)).fetchone()
            return json.loads(row[0]) if row else default

    def put(self, key, value):
        with self.connect() as db:
            db.execute('INSERT INTO state(key,value) VALUES(?,?) '
                       'ON CONFLICT(key) DO UPDATE SET value=excluded.value '
                       'WHERE state.value<>excluded.value',
                       (key, json.dumps(value, ensure_ascii=False)))

    def log(self, kind, message, **detail):
        with self.connect() as db:
            db.execute('INSERT INTO audit(at,kind,message,detail) VALUES(?,?,?,?)',
                       (dt.datetime.now(dt.timezone.utc).isoformat(), kind, message,
                        json.dumps(detail, ensure_ascii=False)))
            db.execute('DELETE FROM audit WHERE id < (SELECT COALESCE(MAX(id),0)-10000 FROM audit)')

    def logs(self, limit=70):
        with self.connect() as db:
            return [dict(row) for row in db.execute('SELECT * FROM audit ORDER BY id DESC LIMIT ?', (limit,))]

    def job(self, kind, payload):
        with self.connect() as db:
            cursor = db.execute('INSERT INTO jobs(kind,payload,created) VALUES(?,?,?)',
                                (kind, json.dumps(payload), dt.datetime.now(dt.timezone.utc).isoformat()))
            return cursor.lastrowid

    def pending(self, kinds=None, exclude=(), limit=5):
        with self.connect() as db:
            # A job interrupted by restart is never blindly replayed.
            where, params = "status='pending'", []
            if kinds:
                where += ' AND kind IN (' + ','.join('?' for _ in kinds) + ')'
                params.extend(kinds)
            if exclude:
                where += ' AND kind NOT IN (' + ','.join('?' for _ in exclude) + ')'
                params.extend(exclude)
            db.execute('BEGIN IMMEDIATE')
            rows = list(db.execute('SELECT * FROM jobs WHERE ' + where + ' ORDER BY id LIMIT ?', [*params, limit]))
            for row in rows:
                db.execute("UPDATE jobs SET status='running' WHERE id=?", (row['id'],))
            return [dict(row) for row in rows]

    def finish(self, job_id, result, ok=True):
        with self.connect() as db:
            db.execute('UPDATE jobs SET status=?,result=? WHERE id=?',
                       ('done' if ok else 'failed', result, job_id))

    def backup(self, target):
        with self.connect() as source:
            destination = sqlite3.connect(str(target))
            try:
                source.backup(destination)
            finally:
                destination.close()
