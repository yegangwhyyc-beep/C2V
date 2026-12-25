"""SQLite 持久化：任务记录 + 可回放的进度事件流。"""

import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from . import config

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    client_job_id TEXT NOT NULL,
    session_id TEXT,
    engine TEXT NOT NULL DEFAULT 'ark',
    title TEXT NOT NULL,
    domain TEXT,
    topic TEXT,
    audience TEXT,
    duration INTEGER,
    language TEXT,
    aspect TEXT,
    resolution TEXT,
    fps INTEGER,
    intro TEXT,
    usage_guide TEXT,
    tips TEXT,
    style TEXT,
    prompt TEXT,
    material_name TEXT,
    material_kind TEXT,
    material_path TEXT,
    screenshots TEXT,
    full_prompt TEXT,
    prompt_blocks TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    stage TEXT NOT NULL DEFAULT 'queued',
    stage_detail TEXT NOT NULL DEFAULT '',
    waiting INTEGER NOT NULL DEFAULT 0,
    video_url TEXT,
    video_name TEXT,
    video_path TEXT,
    error TEXT,
    finished_at TEXT,
    liked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS job_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    rev INTEGER NOT NULL,
    job_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    payload TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(job_id, event_id)
);
CREATE INDEX IF NOT EXISTS idx_events_job_rev ON job_events(job_id, rev);
"""

JOB_COLUMNS = (
    "id",
    "client_job_id",
    "session_id",
    "engine",
    "title",
    "domain",
    "topic",
    "audience",
    "duration",
    "language",
    "aspect",
    "resolution",
    "fps",
    "intro",
    "usage_guide",
    "tips",
    "style",
    "prompt",
    "material_name",
    "material_kind",
    "material_path",
    "screenshots",
    "full_prompt",
    "prompt_blocks",
    "status",
    "stage",
    "stage_detail",
    "waiting",
    "video_url",
    "video_name",
    "video_path",
    "error",
    "finished_at",
    "liked",
    "created_at",
    "updated_at",
)

TERMINAL_STATUSES = ("completed", "failed", "cancelled")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def init() -> None:
    global _conn
    config.ensure_dirs()
    with _lock:
        if _conn is not None:
            return
        _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.executescript(SCHEMA)
        columns = {
            row["name"] for row in _conn.execute("PRAGMA table_info(jobs)").fetchall()
        }
        if "waiting" not in columns:
            _conn.execute(
                "ALTER TABLE jobs ADD COLUMN waiting INTEGER NOT NULL DEFAULT 0"
            )
        if "engine" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN engine TEXT NOT NULL DEFAULT 'ark'")
        if "domain" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN domain TEXT DEFAULT 'sap'")
        if "topic" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN topic TEXT")
            if "module" in columns:
                _conn.execute("UPDATE jobs SET topic = module")
            _conn.execute("UPDATE jobs SET topic = 'GENERAL' WHERE topic IS NULL")
        if "aspect" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN aspect TEXT")
        if "resolution" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN resolution TEXT")
        if "fps" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN fps INTEGER")
        if "intro" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN intro TEXT")
        if "usage_guide" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN usage_guide TEXT")
        if "tips" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN tips TEXT")
        if "style" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN style TEXT")
        if "screenshots" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN screenshots TEXT")
        if "full_prompt" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN full_prompt TEXT")
        if "prompt_blocks" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN prompt_blocks TEXT")
        if "finished_at" not in columns:
            _conn.execute("ALTER TABLE jobs ADD COLUMN finished_at TEXT")
            placeholders = ", ".join("?" for _ in TERMINAL_STATUSES)
            _conn.execute(
                f"UPDATE jobs SET finished_at = updated_at "
                f"WHERE finished_at IS NULL AND status IN ({placeholders})",
                TERMINAL_STATUSES,
            )
        if "liked" not in columns:
            _conn.execute(
                "ALTER TABLE jobs ADD COLUMN liked INTEGER NOT NULL DEFAULT 0"
            )
        _conn.commit()


def _db() -> sqlite3.Connection:
    if _conn is None:
        init()
    assert _conn is not None
    return _conn


def _next_rev() -> int:
    row = _db().execute("SELECT COALESCE(MAX(rev), 0) AS r FROM job_events").fetchone()
    return int(row["r"]) + 1


def _job_row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    if item.get("screenshots"):
        try:
            item["screenshots"] = json.loads(item["screenshots"])
        except ValueError:
            item["screenshots"] = []
    else:
        item["screenshots"] = []
    return item


def create_job(**fields: Any) -> dict[str, Any]:
    now = now_iso()
    job_id = fields.get("id") or str(uuid.uuid4())
    record = {key: fields.get(key) for key in JOB_COLUMNS}
    if isinstance(record.get("screenshots"), (list, dict)):
        record["screenshots"] = json.dumps(record["screenshots"], ensure_ascii=False)
    record.update(
        id=job_id,
        status=fields.get("status") or "queued",
        stage=fields.get("stage") or "queued",
        stage_detail=fields.get("stage_detail") or "",
        waiting=fields.get("waiting") or 0,
        liked=fields.get("liked") or 0,
        created_at=now,
        updated_at=now,
    )
    columns = ", ".join(JOB_COLUMNS)
    placeholders = ", ".join("?" for _ in JOB_COLUMNS)
    with _lock:
        _db().execute(
            f"INSERT INTO jobs ({columns}) VALUES ({placeholders})",
            [record[key] for key in JOB_COLUMNS],
        )
        _db().commit()
    return get_job(job_id)  # type: ignore[return-value]


def get_job(job_id: str) -> dict[str, Any] | None:
    with _lock:
        row = _db().execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _job_row_to_dict(row)


def delete_job(job_id: str) -> bool:
    with _lock:
        _db().execute("DELETE FROM job_events WHERE job_id = ?", (job_id,))
        cursor = _db().execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        _db().commit()
        return cursor.rowcount > 0


def reset_job_for_retry(job_id: str, prompt: str | None = None) -> dict[str, Any] | None:
    """重置失败或已取消的任务，以便在原任务记录上重新执行。

    传入 prompt 时保留已上传的附件块并沿用指定 Prompt，否则清空后重新生成。
    """
    now = now_iso()
    with _lock:
        _db().execute("DELETE FROM job_events WHERE job_id = ?", (job_id,))
        if prompt:
            _db().execute(
                "UPDATE jobs SET session_id = NULL, status = 'queued', stage = 'queued', "
                "stage_detail = '', waiting = 0, video_url = NULL, video_name = NULL, "
                "video_path = NULL, error = NULL, finished_at = NULL, full_prompt = ?, updated_at = ? "
                "WHERE id = ?",
                (prompt, now, job_id),
            )
        else:
            _db().execute(
                "UPDATE jobs SET session_id = NULL, status = 'queued', stage = 'queued', "
                "stage_detail = '', waiting = 0, video_url = NULL, video_name = NULL, "
                "video_path = NULL, error = NULL, finished_at = NULL, full_prompt = NULL, prompt_blocks = NULL, updated_at = ? "
                "WHERE id = ?",
                (now, job_id),
            )
        _db().commit()
    return get_job(job_id)


def list_jobs_without_prompt() -> list[dict[str, Any]]:
    with _lock:
        rows = _db().execute(
            "SELECT * FROM jobs WHERE full_prompt IS NULL OR full_prompt = '' ORDER BY created_at ASC"
        ).fetchall()
    return [item for item in (_job_row_to_dict(row) for row in rows) if item]


def list_jobs(limit: int = 30) -> list[dict[str, Any]]:
    with _lock:
        rows = _db().execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [item for item in (_job_row_to_dict(row) for row in rows) if item]


def update_job(job_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = set(JOB_COLUMNS) - {"id", "created_at"}
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return get_job(job_id)
    now = now_iso()
    if updates.get("status") in TERMINAL_STATUSES:
        current = get_job(job_id)
        if current and not current.get("finished_at"):
            updates.setdefault("finished_at", now)
    elif "status" in updates:
        updates.setdefault("finished_at", None)
    updates["updated_at"] = now
    assignments = ", ".join(f"{key} = ?" for key in updates)
    with _lock:
        _db().execute(
            f"UPDATE jobs SET {assignments} WHERE id = ?",
            [*updates.values(), job_id],
        )
        _db().commit()
    return get_job(job_id)


_URL_RE = re.compile(r"https://[^\s<>\"'`)]+")


def _stable_text(text: str) -> str:
    """忽略签名 URL 查询参数的变化。

    上游消息里的 TOS 图片/视频链接会在每次轮询时重新签名，导致同一条消息
    的内容看起来一直在变。这里只保留 URL 的主体部分用于比较。
    """
    return _URL_RE.sub(lambda match: match.group(0).split("?", 1)[0], text)


def upsert_event(
    job_id: str,
    event_id: str,
    kind: str,
    text: str,
    payload: dict[str, Any] | None = None,
) -> int | None:
    """写入或更新一条进度事件。返回新 rev；内容无变化时返回 None。

    上游结果事件的 ID 可能不变但内容更新（例如成片链接稍后才出现），
    因此重复 ID 且内容变化时也推进 rev，让前端重新收到该事件。
    若仅签名链接变化，则静默刷新内容与时间戳，不推进 rev，避免时间轴抖动。
    """
    payload_json = json.dumps(payload, ensure_ascii=False) if payload is not None else None
    now = now_iso()
    with _lock:
        row = _db().execute(
            "SELECT seq, kind, text FROM job_events WHERE job_id = ? AND event_id = ?",
            (job_id, event_id),
        ).fetchone()
        if row is not None:
            if row["kind"] == kind and row["text"] == text:
                return None
            if row["kind"] == kind and _stable_text(row["text"]) == _stable_text(text):
                _db().execute(
                    "UPDATE job_events SET text = ?, payload = ?, updated_at = ? "
                    "WHERE job_id = ? AND event_id = ?",
                    (text, payload_json, now, job_id, event_id),
                )
                _db().commit()
                return None
            rev = _next_rev()
            _db().execute(
                "UPDATE job_events SET kind = ?, text = ?, payload = ?, rev = ?, updated_at = ? "
                "WHERE job_id = ? AND event_id = ?",
                (kind, text, payload_json, rev, now, job_id, event_id),
            )
        else:
            rev = _next_rev()
            _db().execute(
                "INSERT INTO job_events (rev, job_id, event_id, kind, text, payload, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (rev, job_id, event_id, kind, text, payload_json, now, now),
            )
        _db().commit()
    return rev


def get_events(job_id: str, after_rev: int = 0, limit: int = 500) -> list[dict[str, Any]]:
    with _lock:
        rows = _db().execute(
            "SELECT seq, rev, job_id, event_id, kind, text, payload, created_at, updated_at "
            "FROM job_events WHERE job_id = ? AND rev > ? ORDER BY seq ASC LIMIT ?",
            (job_id, after_rev, limit),
        ).fetchall()
    events = []
    for row in rows:
        item = dict(row)
        item["payload"] = json.loads(item["payload"]) if item["payload"] else None
        events.append(item)
    return events


def message_texts(job_id: str) -> list[str]:
    with _lock:
        rows = _db().execute(
            "SELECT text FROM job_events WHERE job_id = ? AND kind = 'message' ORDER BY seq ASC",
            (job_id,),
        ).fetchall()
    return [row["text"] for row in rows]
