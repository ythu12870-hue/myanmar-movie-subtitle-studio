import asyncio
import hashlib
import shutil
import subprocess
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from collections import defaultdict, deque

from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
import re
import unicodedata
from fastapi import BackgroundTasks
import json
import traceback
from .subtitle_engine import ProcessingError, extract_embedded, transcribe, translate_argos

from .cleanup import cleanup_loop
from .config import get_settings
from .database import connect, initialize_database
from .security import hash_token, new_job_token, token_matches
from .video_probe import ProbeError, probe_video

settings = get_settings()
render_processes: dict[str, subprocess.Popen] = {}
render_tasks: dict[str, asyncio.Task] = {}
render_cancelled: set[str] = set()
analysis_cancelled: set[str] = set()
ALLOWED_EXTENSIONS = {".mp4", ".mkv", ".mov", ".avi", ".webm"}
CHUNK_SIZE = 1024 * 1024
upload_events = defaultdict(deque)

@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    initialize_database()
    task = asyncio.create_task(cleanup_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

app = FastAPI(title=settings.app_name, version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Job-Token"],
)

def enforce_rate_limit(ip: str):
    # LOCAL TESTING: Disable upload rate limit temporarily.
    # Re-enable before public deployment.
    return

def get_authorized_job(job_id: str, token: str | None):
    if not token:
        raise HTTPException(401, "A job access token is required.")
    with connect() as db:
        row = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None or not token_matches(token, row["token_hash"]):
        raise HTTPException(404, "Job not found.")
    return row


class RenderCue(BaseModel):
    start: float
    end: float
    text: str = ""
    translated_text: str = ""

class RenderRequest(BaseModel):
    cues: list[RenderCue] = Field(min_length=1, max_length=50000)
    subtitle_language: str = "my"
    font_family: str = "Myanmar Text"
    font_size: int = 42
    font_color: str = "#FFFFFF"
    outline_color: str = "#000000"
    background_opacity: int = 35
    position: str = "bottom"


def _ass_time(value: float) -> str:
    centiseconds = max(0, round(value * 100))
    return f"{centiseconds // 360000}:{(centiseconds % 360000) // 6000:02d}:{(centiseconds % 6000) // 100:02d}.{centiseconds % 100:02d}"


def _ass_color(value: str) -> str:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise HTTPException(422, "Subtitle colors must be valid six-digit hex colors.")
    red, green, blue = value[1:3], value[3:5], value[5:7]
    return f"&H00{blue}{green}{red}"


def _burmese_clusters_for_display(text: str):
    clusters = []
    join_next = False
    for char in text:
        category = unicodedata.category(char)
        if clusters and (category.startswith("M") or join_next or char == "\\u200d"):
            clusters[-1] += char
        else:
            clusters.append(char)
        join_next = char in {"\\u1039", "\\u200d"}
    return clusters



def _burmese_clusters_for_display(text: str):
    """Keep Myanmar combining marks and stacked characters together."""
    clusters = []
    join_next = False

    for char in text:
        category = unicodedata.category(char)

        if clusters and (
            category.startswith("M")
            or join_next
            or char == "\u200d"
        ):
            clusters[-1] += char
        else:
            clusters.append(char)

        join_next = char in {"\u1039", "\u200d"}

    return clusters


def _wrap_ass_text(value: str, max_chars: int = 26) -> str:
    """Wrap Burmese subtitles without reducing their font size."""
    value = (value or "").strip()

    if not value:
        return value

    words = value.split()

    if len(words) < 2:
        return value

    lines = []
    current = ""

    for word in words:
        candidate = f"{current} {word}".strip() if current else word

        count = sum(
            1 for cluster in _burmese_clusters_for_display(candidate)
            if not cluster.isspace()
        )

        if current and count > max_chars:
            lines.append(current)
            current = word
        else:
            current = candidate

    if current:
        lines.append(current)

    return "\n".join(lines)


def _ass_text(value: str) -> str:
    # Prevent user text from injecting ASS override tags while preserving line breaks.
    value = value.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")
    return value.replace("\r\n", "\n").replace("\r", "\n").replace("\n", r"\N")

def _build_ass(payload: RenderRequest, duration: float, video_width: int, video_height: int) -> str:
    if payload.subtitle_language not in ("my", "en"):
        raise HTTPException(422, "subtitle_language must be 'my' or 'en'.")
    fonts = {"Noto Sans Myanmar", "Myanmar Text", "Padauk", "Arial"}
    if payload.font_family not in fonts:
        raise HTTPException(422, "Unsupported subtitle font family.")
    if payload.font_size not in (28, 32, 36, 42, 48, 54):
        raise HTTPException(422, "Unsupported subtitle font size.")
    if not 0 <= payload.background_opacity <= 90:
        raise HTTPException(422, "Background opacity must be between 0 and 90.")
    if payload.position not in ("bottom", "middle", "top"):
        raise HTTPException(422, "Subtitle position must be bottom, middle, or top.")
    if video_width < 1 or video_height < 1:
        raise HTTPException(422, "Could not determine the video dimensions for subtitle layout.")

    primary = _ass_color(payload.font_color)
    outline = _ass_color(payload.outline_color)

    back_alpha = round((100 - payload.background_opacity) * 2.55)
    background = f"&H{back_alpha:02X}000000"

    alignment = {"bottom": 2, "middle": 5, "top": 8}[payload.position]

    render_font_size = payload.font_size
    margin_lr = max(16, round(video_width * 0.055))
    margin_v = max(16, round(video_height * 0.055))

    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {video_width}",
        f"PlayResY: {video_height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",

        # Background style: transparent text with a semi-transparent black box.
        f"Style: Background,{payload.font_family},{render_font_size},&HFF000000,&HFF000000,{background},&HFF000000,1,0,0,0,100,100,0,0,3,8,0,{alignment},{margin_lr},{margin_lr},{margin_v},1",

        # Foreground style: visible text with a separate coloured outline.
        f"Style: Default,{payload.font_family},{render_font_size},{primary},{primary},{outline},&HFF000000,1,0,0,0,100,100,0,0,1,2,0,{alignment},{margin_lr},{margin_lr},{margin_v},1",

        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
    ]

    rendered_cues = 0

    for cue in payload.cues:
        if cue.start < 0 or cue.end <= cue.start or cue.end > duration + 1:
            raise HTTPException(422, "Every subtitle cue must have valid timing within the video duration.")

        text = (cue.translated_text or cue.text) if payload.subtitle_language == "my" else cue.text

        if not text.strip():
            continue

        if len(text) > 10000:
            raise HTTPException(422, "A subtitle cue is too long.")

        start = _ass_time(cue.start)
        end = _ass_time(cue.end)
        display_text = (
            _wrap_ass_text(text)
            if payload.subtitle_language == "my"
            else text
        )
        ass_text = _ass_text(display_text)

        # Layer 0: background rectangle.
        lines.append(
            f"Dialogue: 0,{start},{end},Background,,0,0,0,,{ass_text}"
        )

        # Layer 1: actual subtitle text and outline.
        lines.append(
            f"Dialogue: 1,{start},{end},Default,,0,0,0,,{ass_text}"
        )

        rendered_cues += 1

    if rendered_cues == 0:
        raise HTTPException(422, "There are no non-empty subtitles to render.")

    return "\n".join(lines) + "\n"


async def _run_render(job_id: str, source_path: Path, job_dir: Path, duration: float, payload: RenderRequest):
    progress_path = job_dir / "render-progress.json"
    output_path = job_dir / "output.mp4"
    stderr_path = job_dir / "render-error.log"
    command = []
    return_code = None
    try:
        video_info = probe_video(source_path)
        ass_text = _build_ass(payload, duration, video_info["width"], video_info["height"])
        (job_dir / "burn-in.ass").write_text(ass_text, encoding="utf-8-sig")
        progress_path.write_text(json.dumps({"progress": 0, "stage": "Preparing video renderer"}), encoding="utf-8")
        # Run from the job directory so the subtitles filter uses a simple relative path
        # (important for Windows drive-letter and backslash escaping).
        if job_id in render_cancelled:
            render_cancelled.discard(job_id)
            return
        return_code = 1
        for audio_mode in ("copy", "aac"):
            audio_args = ["-c:a", "copy"] if audio_mode == "copy" else ["-c:a", "aac", "-b:a", "192k"]
            command = [
                settings.ffmpeg_path, "-hide_banner", "-nostdin", "-y", "-v", "error",
                "-i", str(source_path), "-map", "0:v:0", "-map", "0:a?",
                "-vf", "subtitles=filename=burn-in.ass", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "20", "-pix_fmt", "yuv420p", *audio_args,
                "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(output_path)
            ]
            if audio_mode == "aac":
                progress_path.write_text(json.dumps({"progress": 0, "stage": "Retrying with MP4-compatible AAC audio"}), encoding="utf-8")
                output_path.unlink(missing_ok=True)
            with stderr_path.open("wb") as err_file:
                # Use subprocess.Popen instead of asyncio.create_subprocess_exec.
                # Uvicorn may select WindowsSelectorEventLoopPolicy, whose event
                # loop does not implement asyncio subprocess transports on Windows.
                # Popen works with both Windows and POSIX; read progress off-thread
                # so the FastAPI event loop remains responsive to polling/cancel calls.
                process = subprocess.Popen(
                    command,
                    cwd=str(job_dir),
                    stdout=subprocess.PIPE,
                    stderr=err_file,
                    stdin=subprocess.DEVNULL,
                    bufsize=0,
                )
                render_processes[job_id] = process
                if job_id in render_cancelled and process.poll() is None:
                    process.terminate()
                while True:
                    line = await asyncio.to_thread(process.stdout.readline)
                    if not line:
                        break
                    decoded = line.decode("utf-8", errors="replace").strip()
                    if decoded.startswith("out_time_ms="):
                        try:
                            micros = int(decoded.split("=", 1)[1])
                            progress = max(0, min(99, int((micros / 1_000_000) / max(duration, 0.001) * 100)))
                            progress_path.write_text(json.dumps({"progress": progress, "stage": "Rendering subtitles into video"}), encoding="utf-8")
                        except ValueError:
                            pass
                return_code = await asyncio.to_thread(process.wait)
            render_processes.pop(job_id, None)
            if job_id in render_cancelled:
                render_cancelled.discard(job_id)
                output_path.unlink(missing_ok=True)
                return
            if return_code == 0 and output_path.is_file() and output_path.stat().st_size > 0:
                break
            if audio_mode == "copy":
                continue
        if return_code != 0 or not output_path.is_file() or output_path.stat().st_size == 0:
            detail = stderr_path.read_text(encoding="utf-8", errors="replace")[-1500:] if stderr_path.exists() else "FFmpeg rendering failed."
            raise ProcessingError(detail or "FFmpeg could not render this video.")
        with connect() as db:
            current = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not current or current["status"] == "cancelled":
            output_path.unlink(missing_ok=True)
            return
        progress_path.write_text(json.dumps({"progress": 100, "stage": "Video export complete"}), encoding="utf-8")
        with connect() as db:
            db.execute("UPDATE jobs SET status='completed', stage='render_complete', error=NULL, updated_at=? WHERE id=?", (time.time(), job_id))
    except Exception as exc:
        render_processes.pop(job_id, None)
        # Preserve the full exception and FFmpeg command; str(exc) can be empty
        # for some OS/asyncio exceptions, which previously hid the real cause.
        exception_detail = traceback.format_exc()
        command_detail = "\nFFmpeg command: " + repr(command) if command else "\nFFmpeg command: not started"
        stderr_detail = ""
        try:
            if stderr_path.exists():
                stderr_detail = stderr_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
        detail = (f"{type(exc).__name__}: {exc}\n{exception_detail}{command_detail}"
                  + ("\nFFmpeg stderr:\n" + stderr_detail if stderr_detail else "\nFFmpeg stderr: (empty)"))
        try:
            stderr_path.write_text(detail[-12000:], encoding="utf-8")
        except OSError:
            pass
        with connect() as db:
            current = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
            if current and current["status"] != "cancelled":
                db.execute("UPDATE jobs SET status='failed', stage='render_failed', error=?, updated_at=? WHERE id=?", (detail[-1000:], time.time(), job_id))
        progress_path.write_text(json.dumps({"progress": 0, "stage": "Rendering failed", "error": detail[-4000:]}, ensure_ascii=False), encoding="utf-8")
    finally:
        render_processes.pop(job_id, None)
        render_tasks.pop(job_id, None)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "subtitle-studio-api", "version": "0.2.0"}

@app.get("/api/config")
def public_config():
    return {
        "max_upload_bytes": settings.max_upload_bytes,
        "max_video_seconds": settings.max_video_seconds,
        "job_ttl_seconds": settings.job_ttl_seconds,
        "supported_extensions": sorted(ALLOWED_EXTENSIONS),
        "processing_available": True,
        "features": {
            "embedded_subtitle_extraction": True,
            "burn_in_mp4_rendering": True,
            "speech_recognition": __import__("importlib").util.find_spec("faster_whisper") is not None,
            "burmese_translation": __import__("importlib").util.find_spec("transformers") is not None and __import__("importlib").util.find_spec("sentencepiece") is not None,
        },
        "processing_note": "Embedded subtitle extraction and FFmpeg MP4 rendering are available. Speech recognition and Burmese translation require their optional local models."
    }

@app.post("/api/jobs", status_code=201)
async def create_job(request: Request, file: UploadFile = File(...)):
    enforce_rate_limit(request.client.host if request.client else "unknown")
    filename = Path(file.filename or "video").name[:180]
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        await file.close()
        raise HTTPException(415, "Unsupported video extension.")

    job_id = uuid.uuid4().hex
    temp_root = settings.data_dir.resolve()
    job_dir = (temp_root / job_id).resolve()
    try:
        job_dir.relative_to(temp_root)
    except ValueError:
        await file.close()
        raise HTTPException(500, "Temporary storage path is unsafe.")
    job_dir.mkdir(parents=True, exist_ok=False)
    video_path = job_dir / ("source" + extension)
    digest = hashlib.sha256()
    total = 0

    try:
        with video_path.open("xb") as output:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > settings.max_upload_bytes:
                    raise HTTPException(413, "Upload exceeds the configured file-size limit.")
                digest.update(chunk)
                output.write(chunk)
        if total == 0:
            raise HTTPException(400, "The uploaded file is empty.")

        file_hash = digest.hexdigest()
        with connect() as db:
            duplicate = db.execute(
                "SELECT id FROM jobs WHERE sha256 = ? AND status IN ('queued','processing') AND expires_at > ?",
                (file_hash, time.time())
            ).fetchone()
            if duplicate:
                raise HTTPException(409, "This video is already queued for processing.")
            queue_count = db.execute(
                "SELECT COUNT(*) AS count FROM jobs WHERE status = 'queued' AND expires_at > ?",
                (time.time(),)
            ).fetchone()["count"]
            if queue_count >= settings.max_queued_jobs:
                raise HTTPException(503, "The processing queue is full. Please try again later.")

        try:
            metadata = await asyncio.to_thread(probe_video, video_path)
        except ProbeError as exc:
            raise HTTPException(422, str(exc)) from exc

        if metadata["duration"] > settings.max_video_seconds:
            raise HTTPException(413, f"Video exceeds the {settings.max_video_seconds // 60}-minute limit.")

        token = new_job_token()
        now = time.time()
        expires = now + settings.job_ttl_seconds
        with connect() as db:
            db.execute(
                "INSERT INTO jobs (id, token_hash, original_name, file_path, file_size, sha256, "
                "duration, width, height, status, stage, error, created_at, updated_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', 'uploaded', NULL, ?, ?, ?)",
                (job_id, hash_token(token), filename, str(video_path), total, file_hash,
                 metadata["duration"], metadata["width"], metadata["height"], now, now, expires)
            )
        return {
            "job_id": job_id, "job_token": token, "status": "queued", "stage": "uploaded",
            "original_name": filename, "file_size": total,
            "duration_seconds": metadata["duration"], "width": metadata["width"],
            "height": metadata["height"], "expires_at": expires,
            "message": "Upload validated and stored temporarily. Start subtitle analysis when ready."
        }
    except Exception:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise
    finally:
        await file.close()

@app.get("/api/jobs/{job_id}")
def get_job(job_id: str, x_job_token: str | None = Header(default=None)):
    row = get_authorized_job(job_id, x_job_token)
    progress = {"progress": 0, "stage": row["stage"]}
    progress_file = Path(row["file_path"]).parent / "render-progress.json"
    if progress_file.is_file():
        try: progress = json.loads(progress_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError): pass
    return {
        "job_id": row["id"], "status": row["status"], "stage": row["stage"],
        "original_name": row["original_name"], "file_size": row["file_size"],
        "duration_seconds": row["duration"], "width": row["width"], "height": row["height"],
        "error": row["error"], "created_at": row["created_at"], "expires_at": row["expires_at"],
        "progress": progress.get("progress", 0), "progress_stage": progress.get("stage", row["stage"]),
        "processing_available": True
    }

def analysis_is_cancelled(job_id: str) -> bool:
    if job_id in analysis_cancelled:
        return True

    with connect() as db:
        row = db.execute(
            "SELECT status FROM jobs WHERE id=?",
            (job_id,)
        ).fetchone()

    return row is None or row["status"] == "cancelled"


async def run_analysis(job_id: str, source_mode: str, source_language: str | None):
    if analysis_is_cancelled(job_id):
        return

    with connect() as db:
        row = db.execute(
            "SELECT * FROM jobs WHERE id=?",
            (job_id,)
        ).fetchone()

        if not row or row["status"] == "cancelled":
            return

        db.execute(
            "UPDATE jobs SET status='processing', stage='detecting_subtitles', error=NULL, updated_at=? WHERE id=? AND status!='cancelled'",
            (time.time(), job_id)
        )

    video = Path(row["file_path"])
    workdir = video.parent

    try:
        streams, extracted = await asyncio.to_thread(
            extract_embedded, video, workdir
        )

        if analysis_is_cancelled(job_id):
            return

        cues = []
        detected_language = "unknown"
        method = "embedded_subtitles"

        if source_mode in ("auto", "embedded") and extracted:
            cues = extracted[0]["cues"]
            detected_language = extracted[0]["stream"].get(
                "language", "unknown"
            )
        elif source_mode == "embedded":
            raise ProcessingError(
                "No extractable embedded subtitle track was found in this video."
            )
        else:
            method = "speech_recognition"
            detected_language, cues = await asyncio.to_thread(
                transcribe, video, workdir, source_language
            )

        if analysis_is_cancelled(job_id):
            return

        if not cues:
            raise ProcessingError(
                "No subtitle cues or speech segments could be produced from this video."
            )

        with connect() as db:
            db.execute(
                "UPDATE jobs SET stage='translating', updated_at=? WHERE id=? AND status='processing'",
                (time.time(), job_id)
            )

        if analysis_is_cancelled(job_id):
            return

        cues, translation_status, translation_note = await asyncio.to_thread(
            translate_argos, cues, detected_language
        )

        if analysis_is_cancelled(job_id):
            return

        result = {
            "method": method,
            "detected_language": detected_language,
            "subtitle_streams": streams,
            "tracks": extracted if method == "embedded_subtitles" else [],
            "cue_count": len(cues),
            "cues": cues,
            "translation_status": translation_status,
            "translation_note": translation_note
        }

        if analysis_is_cancelled(job_id):
            return

        (workdir / "analysis.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        with connect() as db:
            db.execute(
                "UPDATE jobs SET status='analyzed', stage='analysis_complete', updated_at=?, error=NULL WHERE id=? AND status='processing'",
                (time.time(), job_id)
            )

    except Exception as exc:
        if analysis_is_cancelled(job_id):
            return

        with connect() as db:
            db.execute(
                "UPDATE jobs SET status='failed', stage='failed', error=?, updated_at=? WHERE id=? AND status!='cancelled'",
                (str(exc)[:1000], time.time(), job_id)
            )

@app.post("/api/jobs/{job_id}/analyze", status_code=202)
def analyze_job(background_tasks: BackgroundTasks, job_id: str, request: Request, x_job_token: str | None = Header(default=None)):
    row=get_authorized_job(job_id,x_job_token)
    body=request.query_params
    mode=body.get("source","auto")
    language=body.get("language")
    if mode not in ("auto","embedded","speech"):
        raise HTTPException(422,"source must be auto, embedded, or speech")
    if row["status"] == "processing": raise HTTPException(409,"This job is already processing.")
    if row["status"] in ("cancelled","expired"): raise HTTPException(409,"This job is no longer available.")
    background_tasks.add_task(run_analysis,job_id,mode,language)
    return {"job_id":job_id,"status":"queued","message":"Subtitle analysis has been queued."}

@app.get("/api/jobs/{job_id}/subtitles")
def get_subtitles(job_id: str, x_job_token: str | None = Header(default=None)):
    row=get_authorized_job(job_id,x_job_token)
    if row["status"] != "analyzed": raise HTTPException(409,"Subtitle analysis is not complete yet.")
    result_path=Path(row["file_path"]).parent/"analysis.json"
    if not result_path.is_file(): raise HTTPException(404,"Analysis result is unavailable.")
    return json.loads(result_path.read_text(encoding="utf-8"))


@app.post("/api/jobs/{job_id}/render", status_code=202)
async def render_job(job_id: str, payload: RenderRequest, x_job_token: str | None = Header(default=None)):
    row = get_authorized_job(job_id, x_job_token)
    if row["status"] == "rendering":
        raise HTTPException(409, "This video is already rendering.")
    if row["status"] not in ("analyzed", "completed", "failed"):
        raise HTTPException(409, "Complete subtitle analysis before rendering.")
    if not payload.cues:
        raise HTTPException(422, "At least one subtitle cue is required.")
    source_path = Path(row["file_path"]).resolve()
    job_dir = source_path.parent.resolve()
    try:
        job_dir.relative_to(settings.data_dir.resolve())
        source_path.relative_to(job_dir)
    except ValueError:
        raise HTTPException(400, "The source video path is invalid.")
    if not source_path.is_file():
        raise HTTPException(404, "The uploaded source video is unavailable.")
    # Validate styling and subtitle timing before queuing the background task.
    video_info = probe_video(source_path)
    _build_ass(payload, float(row["duration"]), video_info["width"], video_info["height"])
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        active_count = db.execute("SELECT COUNT(*) AS count FROM jobs WHERE status='rendering'").fetchone()["count"]
        if active_count:
            raise HTTPException(503, "The free rendering worker is busy. Please wait for the current export to finish.")
        updated = db.execute(
            "UPDATE jobs SET status='rendering', stage='render_queued', error=NULL, updated_at=? "
            "WHERE id=? AND status IN ('analyzed','completed','failed')",
            (time.time(), job_id)
        )
        if updated.rowcount != 1:
            raise HTTPException(409, "This job is no longer ready to render.")
    task = asyncio.create_task(_run_render(job_id, source_path, job_dir, float(row["duration"]), payload))
    render_tasks[job_id] = task
    return {"job_id": job_id, "status": "rendering", "progress": 0, "message": "Video rendering has started."}

@app.post("/api/jobs/{job_id}/render/cancel")
async def cancel_render(job_id: str, x_job_token: str | None = Header(default=None)):
    row = get_authorized_job(job_id, x_job_token)
    if row["status"] != "rendering":
        raise HTTPException(409, "This job is not currently rendering.")
    render_cancelled.add(job_id)
    process = render_processes.get(job_id)
    if process and process.poll() is None:
        try:
            process.terminate()
            await asyncio.wait_for(asyncio.to_thread(process.wait), timeout=5)
        except asyncio.TimeoutError:
            process.kill()
            await asyncio.to_thread(process.wait)
        except ProcessLookupError:
            pass
    task = render_tasks.get(job_id)
    if task and task is not asyncio.current_task() and not task.done():
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=10)
        except asyncio.TimeoutError:
            pass
    render_cancelled.discard(job_id)
    job_dir = Path(row["file_path"]).parent
    (job_dir / "output.mp4").unlink(missing_ok=True)
    (job_dir / "render-progress.json").write_text(json.dumps({"progress": 0, "stage": "Rendering cancelled"}), encoding="utf-8")
    with connect() as db:
        db.execute("UPDATE jobs SET status='analyzed', stage='render_cancelled', error=NULL, updated_at=? WHERE id=?", (time.time(), job_id))
    return {"job_id": job_id, "status": "analyzed", "message": "Rendering cancelled. You can change settings and render again."}


@app.delete("/api/jobs/{job_id}")
async def cancel_job(job_id: str, x_job_token: str | None = Header(default=None)):
    row = get_authorized_job(job_id, x_job_token)
    if row["status"] in ("completed", "cancelled", "expired"):
        raise HTTPException(409, f"Cannot cancel a job with status '{row['status']}'.")
    if row["status"] == "processing":
        analysis_cancelled.add(job_id)
    if row["status"] == "rendering":
        render_cancelled.add(job_id)
        process = render_processes.get(job_id)
        if process and process.poll() is None:
            try:
                process.terminate()
                await asyncio.wait_for(asyncio.to_thread(process.wait), timeout=5)
            except asyncio.TimeoutError:
                process.kill()
                await asyncio.to_thread(process.wait)
            except ProcessLookupError:
                pass
        task = render_tasks.get(job_id)
        if task and task is not asyncio.current_task() and not task.done():
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=10)
            except asyncio.TimeoutError:
                pass
        render_cancelled.discard(job_id)
    now = time.time()
    with connect() as db:
        db.execute(
            "UPDATE jobs SET status='cancelled', stage='cancelled', updated_at=?, expires_at=? WHERE id=?",
            (now, now, job_id)
        )
    return {"job_id": job_id, "status": "cancelled", "message": "Cancelled. Temporary files will be removed by cleanup."}

@app.get("/api/jobs/{job_id}/download")
def download_result(job_id: str, x_job_token: str | None = Header(default=None)):
    row = get_authorized_job(job_id, x_job_token)
    if row["status"] != "completed":
        raise HTTPException(409, "The rendered MP4 is not ready yet. Start rendering from the subtitle editor first.")
    output_path = Path(row["file_path"]).parent / "output.mp4"
    if not output_path.is_file():
        raise HTTPException(404, "Temporary output file is unavailable.")
    return FileResponse(output_path, filename="myanmar-subtitled-video.mp4", media_type="video/mp4")
