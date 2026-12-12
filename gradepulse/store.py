import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from .models import Grade, SnapshotError, validate

SCHEMA = '''
CREATE TABLE IF NOT EXISTS grades (
 course_id TEXT NOT NULL, assessment_id TEXT NOT NULL,
 course_name TEXT NOT NULL, assessment_name TEXT NOT NULL, value TEXT,
 PRIMARY KEY(course_id, assessment_id));
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY, course_id TEXT NOT NULL, assessment_id TEXT NOT NULL,
 course_name TEXT NOT NULL, assessment_name TEXT NOT NULL,
 old_value TEXT, new_value TEXT, created_at REAL NOT NULL,
 delivered_at REAL, attempts INTEGER NOT NULL DEFAULT 0,
 next_attempt REAL NOT NULL DEFAULT 0, lease_until REAL NOT NULL DEFAULT 0,
 lease_token TEXT);
CREATE TABLE IF NOT EXISTS config (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS status (id INTEGER PRIMARY KEY CHECK(id=1),
 last_success REAL, last_failure REAL, error_type TEXT);
INSERT OR IGNORE INTO status(id) VALUES(1);
'''


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)

    @contextmanager
    def connection(self):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def set_delivery_mode(self, mode):
        with self.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT value FROM config WHERE key='delivery_mode'").fetchone()
            if row is not None and row['value'] != mode:
                raise ValueError('Use a separate database for demo and real notifications')
            c.execute("INSERT OR IGNORE INTO config VALUES('delivery_mode',?)", (mode,))

    def apply(self, rows: list[Grade]) -> int:
        validate(rows)
        with self.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            previous = {(r['course_id'], r['assessment_id']): r for r in c.execute("SELECT * FROM grades")}
            current = {r.key: r for r in rows}
            if previous.keys() - current.keys():
                raise SnapshotError("Missing previously tracked assessments")
            populated = [key for key, r in previous.items() if r['value'] is not None]
            if len(populated) >= 2 and all(current[k].value is None for k in populated):
                raise SnapshotError("Mass blanking rejected")
            count = 0
            now = time.time()
            for row in rows:
                old = previous.get(row.key)
                before = old['value'] if old is not None else None
                if previous and before != row.value:
                    c.execute('''INSERT INTO events(course_id,assessment_id,course_name,assessment_name,old_value,new_value,created_at)
                        VALUES(?,?,?,?,?,?,?)''', (*row.key, row.course_name, row.assessment_name, before, row.value, now))
                    count += 1
                c.execute('''INSERT INTO grades(course_id,assessment_id,course_name,assessment_name,value) VALUES(?,?,?,?,?)
                    ON CONFLICT(course_id,assessment_id) DO UPDATE SET course_name=excluded.course_name,
                    assessment_name=excluded.assessment_name,value=excluded.value''',
                    (*row.key, row.course_name, row.assessment_name, row.value))
            c.execute("UPDATE status SET last_success=?,error_type=NULL WHERE id=1", (now,))
            return count

    def failure(self, kind):
        with self.connection() as c:
            c.execute("UPDATE status SET last_failure=?,error_type=? WHERE id=1", (time.time(), kind))

    def grades(self):
        with self.connection() as c:
            return [dict(r) for r in c.execute("SELECT * FROM grades ORDER BY course_id,assessment_id")]

    def events(self, limit=100):
        with self.connection() as c:
            return [dict(r) for r in c.execute('''SELECT id,course_id,course_name,assessment_id,assessment_name,
                old_value,new_value,created_at,delivered_at,attempts FROM events ORDER BY id DESC LIMIT ?''', (limit,))]

    def status(self):
        with self.connection() as c:
            result = dict(c.execute("SELECT last_success,last_failure,error_type FROM status").fetchone())
            result['pending_notifications'] = c.execute("SELECT count(*) FROM events WHERE delivered_at IS NULL").fetchone()[0]
            return result

    def claim(self):
        import uuid
        with self.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            now = time.time()
            r = c.execute('''SELECT * FROM events WHERE delivered_at IS NULL AND next_attempt<=? AND lease_until<=?
                ORDER BY id LIMIT 1''', (now, now)).fetchone()
            if r is None:
                return None
            token = uuid.uuid4().hex
            c.execute("UPDATE events SET lease_until=?,lease_token=?,attempts=attempts+1 WHERE id=?", (now+120,token,r['id']))
            return {**dict(r), 'lease_token': token, 'attempts': r['attempts']+1}

    def finish(self, event, success):
        with self.connection() as c:
            now = time.time()
            c.execute('''UPDATE events SET delivered_at=?,next_attempt=?,lease_until=0,lease_token=NULL
                WHERE id=? AND lease_token=?''', (now if success else None,
                0 if success else now+min(3600, 30*2**min(event['attempts']-1,7)), event['id'], event['lease_token']))
