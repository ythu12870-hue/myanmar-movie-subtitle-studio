# Myanmar Movie Subtitle Studio — Phase 3

Phase 3 builds on Phase 2 and connects the upload screen to the backend subtitle-analysis API.

## Run on Windows 11

### Backend (Terminal 1)
```powershell
cd backend
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
Install FFmpeg and confirm `ffmpeg -version` and `ffprobe -version` work in a new terminal.

Optional speech recognition (large download):
```powershell
pip install -r requirements-ai.txt
```
Restart Uvicorn after installation. The first speech-recognition run downloads the Whisper model.

### Frontend (Terminal 2)
```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```
Open http://localhost:5173. Keep both terminals open.

## Phase 3 capability notes
- Embedded text subtitle extraction is implemented.
- Speech recognition is optional and requires Faster-Whisper.
- Burmese translation is not guaranteed out of the box: Argos Translate requires an installed compatible source-to-Burmese language package. The API clearly reports when translation is unavailable.
- Hardcoded subtitle OCR, editing, styling, and final video rendering are not yet implemented.
- Local testing only; no public hosting or Myanmar ISP accessibility claim is made.


## Current phase
Phase 4 adds the editable subtitle workbench and SRT/ASS/VTT export. See `PHASE-4-README.md`.
