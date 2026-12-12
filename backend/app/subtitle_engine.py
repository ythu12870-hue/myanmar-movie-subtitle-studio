import gc
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

from .config import get_settings


class ProcessingError(RuntimeError):
    pass


def run(cmd, timeout=600):
    try:
        p = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError as exc:
        raise ProcessingError(
            f"Required program not found: {cmd[0]}. Install FFmpeg and add it to PATH."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise ProcessingError(
            "Media analysis timed out. Try a shorter or smaller video."
        ) from exc
    if p.returncode != 0:
        detail = (p.stderr or p.stdout or "Unknown FFmpeg error")[-1200:]
        raise ProcessingError(detail)
    return p.stdout


def probe_subtitle_streams(video: Path):
    settings = get_settings()
    raw = run(
        [settings.ffprobe_path, "-v", "error", "-show_streams", "-of", "json", str(video)],
        timeout=90,
    )
    try:
        streams = json.loads(raw).get("streams", [])
    except json.JSONDecodeError as exc:
        raise ProcessingError("Could not read video stream information.") from exc

    result = []
    for stream in streams:
        if stream.get("codec_type") == "subtitle":
            tags = stream.get("tags") or {}
            result.append(
                {
                    "index": stream.get("index"),
                    "codec": stream.get("codec_name", "unknown"),
                    "language": tags.get("language", "und"),
                    "title": tags.get("title", ""),
                }
            )
    return result


def parse_srt(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    blocks = re.split(r"\n\s*\n", text)
    items = []

    for block in blocks:
        lines = [line.strip("\ufeff") for line in block.split("\n") if line.strip()]
        timing = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing is None:
            continue
        times = lines[timing].split("-->", 1)
        if len(times) != 2:
            continue

        def seconds(value):
            value = value.strip().replace(",", ".").split()[0]
            hours, minutes, seconds_value = value.split(":")
            return int(hours) * 3600 + int(minutes) * 60 + float(seconds_value)

        try:
            start, end = seconds(times[0]), seconds(times[1])
        except (ValueError, IndexError):
            continue

        body = "\n".join(lines[timing + 1 :]).strip()
        if body and end >= start:
            items.append(
                {
                    "index": len(items) + 1,
                    "start": round(start, 3),
                    "end": round(end, 3),
                    "text": body,
                    "translated_text": "",
                }
            )
    return items


def extract_embedded(video: Path, workdir: Path):
    streams = probe_subtitle_streams(video)
    extracted = []

    for ordinal, stream in enumerate(streams):
        out = workdir / f"embedded-{ordinal + 1}.srt"
        settings = get_settings()
        run(
            [
                "ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(video),
                "-map", f"0:{stream['index']}", "-c:s", "srt", str(out),
            ],
            timeout=180,
        )
        text = out.read_text(encoding="utf-8-sig", errors="replace") if out.exists() else ""
        cues = parse_srt(text)
        if cues:
            extracted.append(
                {"stream": stream, "cue_count": len(cues), "cues": cues}
            )
    return streams, extracted


def transcribe(video: Path, workdir: Path, language=None):
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise ProcessingError(
            "No embedded subtitles were found. Speech recognition is optional: "
            "install backend/requirements-ai.txt, then restart the backend."
        ) from exc

    # CPU/int8 keeps speech recognition usable on ordinary Windows laptops.
    model = WhisperModel(
        "small", device="cpu", compute_type="int8", download_root=str(workdir / "models")
    )
    try:
        segments, info = model.transcribe(
            str(video), language=language, beam_size=5, vad_filter=True
        )
        cues = []
        for segment in segments:
            text = (segment.text or "").strip()
            if text:
                cues.append(
                    {
                        "index": len(cues) + 1,
                        "start": round(float(segment.start), 3),
                        "end": round(float(segment.end), 3),
                        "text": text,
                        "translated_text": "",
                    }
                )
        detected_language = info.language if info else "unknown"
    finally:
        # Release Whisper before loading the translation model (important with 8 GB RAM).
        del model
        gc.collect()

    return detected_language, cues


# The translation model is loaded only when translation is first requested.
# Keep one copy in memory so it does not download/reload for every subtitle cue.
_TRANSLATION_REPO = "freococo/MyTranslation_300M_Base"
_translation_model = None
_translation_tokenizer = None
_translation_lock = threading.Lock()


def _load_myanmar_translation_model():
    global _translation_model, _translation_tokenizer

    if _translation_model is not None and _translation_tokenizer is not None:
        return _translation_model, _translation_tokenizer

    try:
        import sentencepiece as spm
        from huggingface_hub import snapshot_download
        from transformers import AutoModelForSeq2SeqLM
    except ImportError as exc:
        raise ProcessingError(
            "Burmese translation dependencies are missing. Install the translation packages "
            "listed in the project instructions, then restart the backend."
        ) from exc

    try:
        # Use only the already-downloaded Hugging Face snapshot.
        # This prevents another Hub/SSL request during translation.
        snapshot_path = Path(
            snapshot_download(
                repo_id=_TRANSLATION_REPO,
                local_files_only=True,
            )
        )

        # CPU float32 is the conservative choice for an 8 GB Windows laptop.
        # trust_remote_code is required by this model's custom Transformers architecture.
        model = AutoModelForSeq2SeqLM.from_pretrained(
            str(snapshot_path),
            local_files_only=True,
            trust_remote_code=True,
            torch_dtype=__import__("torch").float32,
            low_cpu_mem_usage=True,
        )
        model.to("cpu")
        model.eval()

        tokenizer_path = snapshot_path / "tokenizer.model"
        if not tokenizer_path.is_file():
            raise ProcessingError(
                "The cached model snapshot is missing tokenizer.model. "
                "Reconnect to the internet once to complete the model download."
            )
        tokenizer = spm.SentencePieceProcessor()
        if not tokenizer.load(str(tokenizer_path)):
            raise ProcessingError("Could not load the Burmese translation tokenizer.")

        _translation_model = model
        _translation_tokenizer = tokenizer
        return _translation_model, _translation_tokenizer
    except ProcessingError:
        raise
    except Exception as exc:
        raise ProcessingError(
            f"Could not load the Burmese translation model: {str(exc)[:500]}"
        ) from exc


def translate_argos(cues, source_language):
    """Translate English subtitle cues into natural spoken Burmese.

    The function name is retained so backend/main.py does not need to change.
    """
    if not cues:
        return cues, "completed", None

    language = (source_language or "unknown").strip().lower()
    if language not in {"en", "eng", "english", "unknown", "und", ""}:
        return (
            cues,
            "unavailable",
            f"The local Burmese translation model currently supports English source text, not '{language}'.",
        )

    try:
        with _translation_lock:
            model, tokenizer = _load_myanmar_translation_model()
            translated_count = 0

            for cue in cues:
                original = (cue.get("text") or "").strip()
                if not original:
                    cue["translated_text"] = ""
                    continue

                translated = model.translate(
                    original,
                    tokenizer,
                    direction="en2my",
                    style="spoken",
                    # Greedy decoding is lighter and more suitable for 8 GB RAM.
                    num_beams=1,
                    max_new_tokens=96,
                )
                translated = (translated or "").strip()
                cue["translated_text"] = translated
                if translated:
                    translated_count += 1

        if translated_count == 0:
            return cues, "error", "The translation model returned no Burmese text."
        return cues, "completed", None

    except Exception as exc:
        return cues, "error", f"Burmese translation failed: {str(exc)[:500]}"
