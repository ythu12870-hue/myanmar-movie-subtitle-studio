import sqlite3
from .config import get_settings

def connect():
    settings = get_settings()
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(settings.database_path, timeout=15)
    db.row_factory = sqlite3.Row
    return db

def initialize_database():
    with connect() as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS jobs ("
            "id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, original_name TEXT NOT NULL, "
            "file_path TEXT NOT NULL, file_size INTEGER NOT NULL, sha256 TEXT NOT NULL, "
            "duration REAL NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL, "
            "status TEXT NOT NULL, stage TEXT NOT NULL, error TEXT, "
            "created_at REAL NOT NULL, updated_at REAL NOT NULL, expires_at REAL NOT NULL)"
        )
        db.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_jobs_expiry ON jobs(expires_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_jobs_hash ON jobs(sha256)")
