# Backend — Phase 5

## Implemented
- FastAPI upload and temporary job management with token-based access.
- Embedded subtitle extraction, optional Faster-Whisper transcription, and the configured local Burmese translation adapter.
- Editable subtitle cue payload accepted for rendering.
- Styled ASS subtitle generation and FFmpeg burn-in to H.264 MP4.
- Actual FFmpeg `-progress` updates exposed through the job status endpoint.
- Render cancellation without deleting the source job; a cancelled render can be restarted.
- Authorized MP4 download and temporary-file cleanup.

## Requirements
- Python 3.11 (recommended for the current AI dependency set).
- FFmpeg and FFprobe installed and available on PATH. The FFmpeg build must include `libass`, `libx264`, FreeType and HarfBuzz.
- Install the packages in `requirements.txt`; install `requirements-ai.txt` for speech recognition. The local translation model also requires the model packages and a previously downloaded compatible model snapshot described in the project setup notes.
- For Burmese rendering, install a Myanmar Unicode font such as Noto Sans Myanmar or Padauk on the machine running FFmpeg. The renderer uses the selected font family name; font fallback depends on the host's fontconfig/FreeType setup.

## Windows 11 run
From this folder in PowerShell:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -r requirements-ai.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Check `ffmpeg -version` and `ffprobe -version` in the same terminal before starting the backend.

## Rendering API
- `POST /api/jobs/{job_id}/render` — accepts subtitle cues and styling settings; requires `X-Job-Token`.
- `POST /api/jobs/{job_id}/render/cancel` — stops the current render and keeps the analyzed job available for another attempt.
- `GET /api/jobs/{job_id}` — includes `progress` and `progress_stage` while rendering.
- `GET /api/jobs/{job_id}/download` — returns the finished MP4 only after rendering completes.

The API renders one video at a time per backend worker. Rendering re-encodes video to H.264. It first attempts to copy the original audio stream without changing it; if that codec is not compatible with MP4, it retries using AAC. Output and source files are temporary and subject to job expiry cleanup.
