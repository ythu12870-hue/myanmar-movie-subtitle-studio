# Phase 3 API

All job endpoints except health/config require `X-Job-Token` returned by upload.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/jobs` | Upload video |
| POST | `/api/jobs/{job_id}/analyze?source=auto` | Start subtitle analysis |
| GET | `/api/jobs/{job_id}` | Poll status and error |
| GET | `/api/jobs/{job_id}/subtitles` | Fetch extracted/transcribed cues after `analyzed` |
| DELETE | `/api/jobs/{job_id}` | Cancel job |

`source` may be `auto`, `embedded`, or `speech`. `language` is an optional Faster-Whisper language hint, for example `en`.
