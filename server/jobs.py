"""Bounded single-instance SQLite job store for the development gateway."""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

TERMINAL = ("succeeded", "failed", "cancelled")
MAX_JOBS = 128
MAX_ACTIVE = 16
TTL_SECONDS = 3600


class JobError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


class Store:
    def __init__(self, path, clock=time.time):
        self.path = str(path)
        self.clock = clock
        self.audio_dir = Path(self.path).parent / "audio"
        self.audio_dir.mkdir(mode=0o700, exist_ok=True)
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, idem TEXT UNIQUE, digest TEXT NOT NULL,
                state TEXT NOT NULL, model TEXT NOT NULL, payload TEXT, result TEXT,
                error TEXT, created REAL NOT NULL, updated REAL NOT NULL,
                kind TEXT NOT NULL DEFAULT 'llm')""")
            if "kind" not in {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}:
                db.execute("ALTER TABLE jobs ADD COLUMN kind TEXT NOT NULL DEFAULT 'llm'")
            if "owner" not in {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}:
                db.execute("ALTER TABLE jobs ADD COLUMN owner TEXT NOT NULL DEFAULT 'local'")
            if "progress" not in {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}:
                db.execute("ALTER TABLE jobs ADD COLUMN progress TEXT")
            db.execute("CREATE INDEX IF NOT EXISTS jobs_owner_state ON jobs(owner,state)")
            # One gateway holds the instance lock. Never silently rerun uncertain work.
            db.execute("""UPDATE jobs SET state=CASE WHEN state='cancelling'
                THEN 'cancelled' ELSE 'failed' END, error=CASE WHEN state='cancelling'
                THEN NULL ELSE 'worker_interrupted' END, payload=NULL, updated=?
                WHERE state IN ('running','cancelling')""", (self.clock(),))
            self._purge(db)
        self.cleanup_audio(startup=True)

    def audio_path(self, job):
        if not re.fullmatch(r"[a-f0-9]{32}", job):
            raise JobError(400, "invalid_job_id")
        return self.audio_dir / (job + ".wav")

    def cleanup_audio(self, startup=False):
        # Finalized files become visible only within the submit transaction.
        with self.transaction() as db:
            keep = {row["id"] + ".wav" for row in db.execute(
                "SELECT id FROM jobs WHERE kind='asr' AND state IN ('queued','running','cancelling')")}
            for path in self.audio_dir.iterdir():
                if startup and path.name.startswith(("asr-", "live-")) and path.is_dir() and not path.is_symlink():
                    shutil.rmtree(path)
                elif (path.name.endswith(".wav") and path.name not in keep) or (startup and path.name.endswith(".upload")):
                    path.unlink(missing_ok=True)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _purge(self, db):
        db.execute("""DELETE FROM jobs WHERE state IN ('succeeded','failed','cancelled')
            AND updated <= ?""", (self.clock() - TTL_SECONDS,))

    def purge(self):
        with self.transaction() as db:
            self._purge(db)

    @staticmethod
    def public(row):
        return {"id": row["id"], "type": row["kind"], "state": row["state"],
                "model": row["model"], "created_at": row["created"],
                "updated_at": row["updated"], "error": row["error"],
                "progress": json.loads(row["progress"]) if row["progress"] else None}

    def _get(self, db, job, owner=None):
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
        if row is None or (owner is not None and row["owner"] != owner):
            raise JobError(404, "job_not_found")
        return row

    def submit(self, payload, idem, audio=None, owner="local"):
        # Keep legacy keys compatible; namespace new credentials by stable owner.
        if owner != "local":
            idem = owner + ":" + idem
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        digest = hashlib.sha256(raw.encode()).hexdigest()
        with self.transaction() as db:
            self._purge(db)
            row = db.execute("SELECT * FROM jobs WHERE idem=?", (idem,)).fetchone()
            if row:
                if row["digest"] != digest:
                    raise JobError(409, "idempotency_conflict")
                return self.public(row), False
            total = db.execute("SELECT count(*) FROM jobs").fetchone()[0]
            active = db.execute("SELECT count(*) FROM jobs WHERE state NOT IN ('succeeded','failed','cancelled')").fetchone()[0]
            own_active = db.execute("SELECT count(*) FROM jobs WHERE owner=? AND state NOT IN ('succeeded','failed','cancelled')", (owner,)).fetchone()[0]
            if total >= MAX_JOBS or active >= MAX_ACTIVE or (owner != "local" and own_active >= 4):
                raise JobError(429, "queue_full")
            job = uuid.uuid4().hex
            now = self.clock()
            if (payload["type"] == "asr") != (audio is not None):
                raise JobError(400, "audio_required")
            db.execute("""INSERT INTO jobs(id,idem,digest,state,model,payload,created,updated,kind,owner)
                VALUES(?,?,?,'queued',?,?,?,?,?,?)""",
                       (job, idem, digest, payload["model"], raw, now, now, payload["type"], owner))
            if audio is not None:
                os.replace(audio, self.audio_path(job))
            return self.public(self._get(db, job)), True

    def status(self, job, owner=None):
        with self.transaction() as db:
            self._purge(db)
            return self.public(self._get(db, job, owner))

    def result(self, job, owner=None):
        with self.transaction() as db:
            self._purge(db)
            row = self._get(db, job, owner)
            if row["state"] != "succeeded":
                raise JobError(409, "result_not_available")
            return json.loads(row["result"])

    def claim(self):
        with self.transaction() as db:
            self._purge(db)
            # Even an accidental second worker cannot take another job.
            if db.execute("SELECT 1 FROM jobs WHERE state IN ('running','cancelling') LIMIT 1").fetchone():
                return None
            row = db.execute("SELECT * FROM jobs WHERE state='queued' ORDER BY created,id LIMIT 1").fetchone()
            if not row:
                return None
            db.execute("UPDATE jobs SET state='running',updated=? WHERE id=?", (self.clock(), row["id"]))
            return row["id"], json.loads(row["payload"])

    def progress(self, job, value):
        with self.transaction() as db:
            db.execute("UPDATE jobs SET progress=?,updated=? WHERE id=? AND state='running'",
                       (json.dumps(value), self.clock(), job))

    def finish(self, job, result=None, error=None):
        with self.transaction() as db:
            row = self._get(db, job)
            if row["state"] not in ("running", "cancelling"):
                return
            state = "cancelled" if row["state"] == "cancelling" else ("failed" if error else "succeeded")
            db.execute("""UPDATE jobs SET state=?,payload=NULL,result=?,error=?,updated=? WHERE id=?""",
                (state, json.dumps(result, ensure_ascii=False) if state == "succeeded" else None,
                 error if state == "failed" else None, self.clock(), job))

    def cancel(self, job, owner=None):
        with self.transaction() as db:
            self._purge(db)
            row = self._get(db, job, owner)
            if row["state"] == "queued":
                db.execute("UPDATE jobs SET state='cancelled',payload=NULL,updated=? WHERE id=?", (self.clock(), job))
            elif row["state"] == "running":
                db.execute("UPDATE jobs SET state='cancelling',payload=NULL,updated=? WHERE id=?", (self.clock(), job))
            return self.public(self._get(db, job, owner))

    def delete(self, job, owner=None):
        with self.transaction() as db:
            self._purge(db)
            row = self._get(db, job, owner)
            if row["state"] not in TERMINAL:
                raise JobError(409, "job_active")
            db.execute("DELETE FROM jobs WHERE id=?", (job,))
