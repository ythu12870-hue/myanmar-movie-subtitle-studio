# Phase 3 — Subtitle extraction and local AI adapters

## What works in this phase
- Finds embedded subtitle streams with FFprobe.
- Extracts text subtitle streams to SRT using FFmpeg and parses cue text/timing.
- `auto` uses the first extractable embedded subtitle track; if none exists it attempts speech recognition.
- Optional Faster-Whisper speech recognition (CPU/int8 `small` model; first run downloads model files).
- Optional Argos Translate adapter. It only translates when a compatible installed source-language → Burmese (`my`) package exists.
- Stores analysis JSON inside the temporary job folder; existing expiry cleanup removes it with the video.
- Protected endpoints use the job token.

## Install and run
Keep the Phase 2 backend terminal workflow. FFmpeg and FFprobe must be installed and available in PATH.

For speech recognition, in the activated backend virtual environment:
```powershell
pip install -r requirements-ai.txt
```
Restart Uvicorn after installing. The first transcription may take time because the Whisper model is downloaded locally. CPU processing can be slow.

Argos translation is optional and does not include a Burmese model package. Install a compatible language pair only if one is available from Argos package sources. The API reports `translation_status: unavailable` rather than inventing a translation. Review Burmese output before publishing.

## API workflow
1. `POST /api/jobs` — upload video (Phase 2).
2. `POST /api/jobs/{job_id}/analyze?source=auto` with `X-Job-Token` — queue analysis.
   - `source=auto`: embedded subtitle first, speech recognition if none found.
   - `source=embedded`: embedded subtitles only.
   - `source=speech`: speech recognition only.
   - Optional `language=en` etc. is a Faster-Whisper language hint.
3. Poll `GET /api/jobs/{job_id}` with `X-Job-Token`. Wait for status `analyzed` or `failed`.
4. `GET /api/jobs/{job_id}/subtitles` — retrieve cue text and timestamps.

## Current limits / not yet implemented
- OCR for hardcoded/burned-in subtitles is not implemented in Phase 3.
- Argos translation requires a compatible installed language package; this ZIP does not bundle large model weights or claim translation is available by default.
- No subtitle editor, subtitle styling, or final video rendering yet. Those are later phases.
- A single Uvicorn process is intended for local development. Do not start multiple worker processes sharing this temporary job queue.
