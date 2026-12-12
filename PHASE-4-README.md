# Phase 4 — Subtitle Editor, Burmese Styling & Subtitle Export

This phase builds on the Phase 3 source supplied by the project owner.

## Added
- Editable subtitle cue list: edit original text and Burmese translation.
- Add and delete subtitle cues.
- Edit start/end timestamps in seconds.
- Video preview with a subtitle overlay preview.
- Style controls: font family, size, text color, outline color, background opacity, and position.
- Export subtitles as SRT, ASS, or VTT.
- Export language selector: Burmese or original English.
- Existing Phase 3 upload, extraction/transcription and translation workflow is retained.

## Important scope
- Edits are held in the browser while the page remains open; this phase does not persist edits to the backend/database.
- SRT and VTT carry text and timing only. ASS export also writes the chosen styling values.
- This phase downloads subtitle files. It does not burn subtitles into the video. Video rendering is a later phase.
- Burmese translation is not guaranteed to be automatic: Phase 3 still requires a compatible English-to-Burmese translation package. Users can manually enter or correct Burmese text in the editor.

## Run
Backend:
```powershell
cd backend
.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Frontend (second terminal):
```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

## Note about large files
The archive intentionally excludes `backend/temp/`, local video uploads, model caches, virtual environments and `node_modules`. These are local/generated files and should not be included in a source-code ZIP. Existing local model caches in the user's working folder should not be deleted by extracting this ZIP over the project.
