import asyncio
import shutil
import time
from pathlib import Path
from .config import get_settings
from .database import connect

ACTIVE_STATUSES = ("uploading", "queued", "processing", "rendering")

def cleanup_expired_jobs() -> int:
    settings = get_settings()
    with connect() as db:
        rows = db.execute("SELECT id, file_path, status FROM jobs WHERE expires_at <= ?", (time.time(),)).fetchall()
        removed = 0
        for row in rows:
            if row["status"] in ACTIVE_STATUSES:
                continue
            job_dir = Path(row["file_path"]).parent
            try:
                job_dir.resolve().relative_to(settings.data_dir.resolve())
            except ValueError:
                continue
            shutil.rmtree(job_dir, ignore_errors=True)
            db.execute("DELETE FROM jobs WHERE id = ?", (row["id"],))
            removed += 1
        return removed

async def cleanup_loop():
    settings = get_settings()
    while True:
        await asyncio.to_thread(cleanup_expired_jobs)
        await asyncio.sleep(max(10, settings.cleanup_interval_seconds))
