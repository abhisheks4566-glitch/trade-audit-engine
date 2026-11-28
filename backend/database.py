import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

# Store runtime SQLite DB in user home directory outside OneDrive sync locks
DB_PATH = Path.home() / ".trade_audit_runtime" / "trade_audit.db"


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 15000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db():
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS Bundle (
                bundle_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                lc_terms_json TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS Document (
                doc_id TEXT PRIMARY KEY,
                bundle_id TEXT NOT NULL,
                doc_type TEXT NOT NULL,
                file_path TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                FOREIGN KEY (bundle_id) REFERENCES Bundle(bundle_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS ExtractedField (
                field_id TEXT PRIMARY KEY,
                doc_id TEXT NOT NULL,
                name TEXT NOT NULL,
                raw_value TEXT,
                normalised_value TEXT,
                confidence REAL DEFAULT 0.95,
                FOREIGN KEY (doc_id) REFERENCES Document(doc_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS Finding (
                finding_id TEXT PRIMARY KEY,
                bundle_id TEXT NOT NULL,
                rule_id TEXT NOT NULL,
                severity TEXT NOT NULL,
                source TEXT NOT NULL,
                field_name TEXT NOT NULL,
                values_json TEXT NOT NULL,
                explanation TEXT NOT NULL,
                FOREIGN KEY (bundle_id) REFERENCES Bundle(bundle_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS Review (
                review_id TEXT PRIMARY KEY,
                finding_id TEXT NOT NULL,
                decision TEXT NOT NULL,
                remark TEXT,
                reviewer TEXT NOT NULL,
                reviewed_at TEXT NOT NULL,
                FOREIGN KEY (finding_id) REFERENCES Finding(finding_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS Report (
                report_id TEXT PRIMARY KEY,
                bundle_id TEXT NOT NULL,
                file_path TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (bundle_id) REFERENCES Bundle(bundle_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS AuditLog (
                log_id TEXT PRIMARY KEY,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                target_id TEXT,
                timestamp TEXT NOT NULL
            );
            """
        )
        conn.commit()
    finally:
        conn.close()


def log_event(actor: str, action: str, target_id: str = ""):
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO AuditLog (log_id, actor, action, target_id, timestamp) VALUES (?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), actor, action, target_id, datetime.utcnow().isoformat()),
        )
        conn.commit()
    finally:
        conn.close()