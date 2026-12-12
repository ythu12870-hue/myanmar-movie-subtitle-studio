import json
import subprocess
from pathlib import Path
from .config import get_settings

class ProbeError(Exception):
    pass

def probe_video(path: Path) -> dict:
    settings = get_settings()
    command = [
        settings.ffprobe_path, "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,width,height",
        "-of", "json", str(path)
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    except FileNotFoundError as exc:
        raise ProbeError("FFprobe is not installed or FFPROBE_PATH is incorrect.") from exc
    except subprocess.TimeoutExpired as exc:
        raise ProbeError("Video inspection timed out.") from exc
    if result.returncode != 0:
        raise ProbeError("The uploaded file is not a readable video.")
    try:
        payload = json.loads(result.stdout)
        duration = float(payload.get("format", {}).get("duration", 0))
        stream = next(s for s in payload.get("streams", []) if s.get("codec_type") == "video")
        if duration <= 0:
            raise ValueError("Invalid duration")
        return {"duration": duration, "width": int(stream.get("width") or 0), "height": int(stream.get("height") or 0)}
    except (ValueError, TypeError, StopIteration, json.JSONDecodeError) as exc:
        raise ProbeError("Could not read valid video metadata.") from exc
