# Phase 2 API contract

All job-specific routes require the `X-Job-Token` header. The token is generated securely and only its SHA-256 hash is stored in SQLite.

- Upload: `POST /api/jobs`, multipart field `file`. Returns job ID, one-time token, metadata, queue status and expiry.
- Status: `GET /api/jobs/{job_id}`. Phase 2 jobs remain queued; no simulated percentage is reported.
- Cancel: `DELETE /api/jobs/{job_id}`. Marks the queued job cancelled and makes it eligible for immediate cleanup.
- Download: `GET /api/jobs/{job_id}/download`. Returns 409 until a completed output really exists.

Default expiry is 2 hours. The cleanup loop removes expired non-active jobs and their job folders. Active statuses are skipped.

## Known constraints
- The frontend is not yet connected to this API.
- No persistent queue recovery or multi-instance coordination.
- Rate limiting is in-memory and resets on restart.
- Reverse proxy request limits must match `MAX_UPLOAD_BYTES`.
- SQLite and local disk are single-instance development choices, not a scalable hosted queue.
- Starlette parses multipart uploads to a spooled temporary file; this app then copies it to the isolated job directory in bounded chunks.
- FFprobe must be installed for trustworthy video validation.
