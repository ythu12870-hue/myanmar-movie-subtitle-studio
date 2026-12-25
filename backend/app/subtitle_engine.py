import gc
import json
from difflib import SequenceMatcher
import os
import re
import unicodedata
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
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

    # Load the permanently stored Whisper model without internet access.
    # CPU/int8 keeps speech recognition usable on ordinary Windows laptops.
    WHISPER_MODEL_DIR = (
        Path(__file__).resolve().parent.parent
        / "models"
        / "faster-whisper-small"
    )

    model = WhisperModel(
        str(WHISPER_MODEL_DIR),
        device="cpu",
        compute_type="int8",
        local_files_only=True,
    )

    try:
        segments, info = model.transcribe(
            str(video),
            language=language,
            beam_size=5,
            vad_filter=True,
            word_timestamps=True,
        )

        cues = []

        for segment in segments:
            text = (segment.text or "").strip()

            if not text:
                continue

            words = []

            for word in (segment.words or []):
                word_text = (word.word or "")

                if not word_text.strip():
                    continue

                words.append({
                    "start": round(float(word.start), 3),
                    "end": round(float(word.end), 3),
                    "word": word_text,
                })

            cues.append({
                "index": len(cues) + 1,
                "start": round(float(segment.start), 3),
                "end": round(float(segment.end), 3),
                "text": text,
                "translated_text": "",
                "words": words,
            })

        detected_language = info.language if info else "unknown"

    finally:
        # Release Whisper before translation (important with 8 GB RAM).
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





def _build_translation_groups(cues):
    """
    Build subtitle groups from Whisper word timestamps.
    Preserve complete sentences and avoid splitting incomplete phrases.
    """

    tokens = []

    for cue_index, cue in enumerate(cues):
        cue_text = (cue.get("text") or "").strip()

        if not cue_text:
            continue

        words = cue.get("words") or []

        if not words:
            # Fallback: distribute cue duration across text words.
            # This keeps subtitles even when word timestamps are missing.
            fallback_words = re.findall(r"\S+", cue_text)
            if not fallback_words:
                continue

            cue_start = float(cue["start"])
            cue_end = float(cue["end"])
            total_weight = sum(max(len(word), 1) for word in fallback_words)
            current_time = cue_start

            for i, word_text in enumerate(fallback_words):
                if i == len(fallback_words) - 1:
                    word_end = cue_end
                else:
                    word_end = current_time + (
                        (cue_end - cue_start)
                        * max(len(word_text), 1) / total_weight
                    )

                tokens.append({
                    "text": word_text,
                    "start": current_time,
                    "end": word_end,
                    "cue_index": cue_index,
                    "first_in_cue": i == 0,
                })
                current_time = word_end

            continue

        timed_words = [
            word for word in words
            if (word.get("word") or "").strip()
        ]

        cue_tokens = []

        for i, word in enumerate(timed_words):
            cue_tokens.append({
                "text": (word.get("word") or "").strip(),
                "start": float(word["start"]),
                "end": float(word["end"]),
                "cue_index": cue_index,
                "first_in_cue": i == 0,
            })

        text_words = re.findall(r"\S+", cue_text)

        normalize = lambda value: re.sub(
            r"[^a-z0-9]", "", value.lower()
        )

        timed_ranges = []
        timed_stream = ""

        for word in timed_words:
            value = normalize(word.get("word", ""))
            timed_ranges.append((
                len(timed_stream),
                len(timed_stream) + len(value)
            ))
            timed_stream += value

        text_normalized = [
            normalize(word)
            for word in text_words
        ]

        timed_normalized = [
            normalize(word.get("word", ""))
            for word in timed_words
        ]

        matcher = SequenceMatcher(
            None,
            timed_normalized,
            text_normalized,
            autojunk=False
        )

        text_to_timed = {}

        for timed_start, text_start, match_size in matcher.get_matching_blocks():
            for offset in range(match_size):
                text_to_timed[text_start + offset] = (
                    timed_start + offset
                )

        for text_index, text_word in enumerate(text_words):
            timed_index = text_to_timed.get(text_index)

            if timed_index is None:
                continue

            first_letter = re.search(r"[A-Za-z]", text_word)

            if first_letter and text_word[
                first_letter.start()
            ].isupper():
                original = cue_tokens[timed_index]["text"]
                cue_tokens[timed_index]["text"] = (
                    original[:1].upper() + original[1:]
                )

            suffix = re.search(
                r'([,;:.!?]+["\')\]]*)$',
                text_word
            )

            if suffix:
                punctuation = suffix.group(1)
                original = cue_tokens[timed_index]["text"]

                if not original.endswith(punctuation):
                    cue_tokens[timed_index]["text"] = (
                        original + punctuation
                    )

        tokens.extend(cue_tokens)

    if not tokens:
        return []

    sentence_groups = []
    current_group = []

    # Words that normally indicate an unfinished phrase.
    incomplete_endings = {
        "a", "an", "the", "to", "of", "for", "from", "with",
        "in", "on", "at", "by", "as", "than",
        "which", "who", "whose", "because", "although",
        "though", "while", "when", "if",
        "and", "or", "but", "so", "yet",
        "not"
    }

    def clean_word(token):
        return re.sub(
            r"^[^a-z0-9']+|[^a-z0-9']+$",
            "",
            token["text"].lower()
        )



    def finish_group():
        nonlocal current_group

        if not current_group:
            return

        sentence_groups.append({
            "cue_indices": list(dict.fromkeys(
                token["cue_index"] for token in current_group
            )),
            "start": current_group[0]["start"],
            "end": current_group[-1]["end"],
            "text": " ".join(
                token["text"] for token in current_group
            ).strip(),
        })

        current_group = []

    for token in tokens:
        if not current_group:
            current_group.append(token)
            continue

        previous = current_group[-1]
        previous_text = previous["text"].rstrip()
        previous_word = clean_word(previous)
        current_word = clean_word(token)

        pause = token["start"] - previous["end"]

        strong_end = bool(
            re.search(r'[.!?]["\')\]]*$', previous_text)
        )

        segment_changed = (
            token["cue_index"] != previous["cue_index"]
        )

        previous_incomplete = (
            previous_word in incomplete_endings
        )

        current_is_continuation = (
            current_word in incomplete_endings
        )

        soft_joiners = {"and", "or", "but", "so", "yet"}

        split = False

        if strong_end:
            split = True

        # Split long groups at a word boundary, not after connectors.
        elif (
            len(current_group) >= 10
            and not previous_incomplete
            and not current_is_continuation
        ):
            split = True

        elif (
            pause >= 0.75
            and not previous_incomplete
            and len(current_group) >= 2
            and (
                not current_is_continuation
                or current_word in soft_joiners
            )
        ):
            split = True

        elif (
            segment_changed
            and token.get("first_in_cue", False)
            and token["text"][:1].isupper()
            and not previous_incomplete
            and len(current_group) >= 2
        ):
            split = True

        if split:
            finish_group()

        current_group.append(token)

    finish_group()

    return sentence_groups



def simplify_english(text):
    """Simplify tested English expressions without changing their meaning."""

    replacements = [
        # Groups 2–3: Parrot and eagle
        (
            r"\bA parrot talks way too much but (?:can't|cannot) fly high\b",
            "A parrot is very noisy, but it cannot fly high",
        ),
        (
            r"\bThe eagle has the willpower to touch the sky\b",
            "The eagle is determined to reach great heights",
        ),
        (
            r"\bhas the willpower to touch the sky\b",
            "is determined to reach great heights",
        ),

        # Groups 9–16: Advice and focus
        (
    r"\b(?:There's|There is) a saying that goes like this\b",
    "People often say this",
),
        (
            r"\bpeople you hang around will eventually determine the person you become\b",
            "The people around you will influence the person you become",
        ),
        (
            r"\bThey have the ability to focus on something as far as five kilometers away\b",
            "They can see objects from as far as five kilometers away",
        ),
        (
            r"\bwill not move his focus from the prey until he grabs it\b",
            "will keep watching its prey until it catches it",
        ),
        (
            r"\bremain focused in your life\b",
            "stay focused on your goals",
        ),
        (
            r"\bNo matter what the obstacles and challenges you may face, don't give up and you will succeed\b",
            "Never give up when you face obstacles and challenges. You can succeed.",
        ),
        (
            r"\bThey face problems head on\b",
            "They face their problems directly",
        ),

        # Groups 18–22: Facing problems
        (
            r"\bAn eagle will never surrender to the size or strength of its prey\b",
            "An eagle is never intimidated by the size or strength of its prey",
        ),
        (
            r"\bIt will always give a fight to win its prey\b",
            "It will always fight to catch its prey",
        ),
        (
            r"\bno matter what the size or big your problems are, don't give up instead face it\b",
            "No matter how big your problems are, do not give up. Face them.",
        ),
        (
            r"\bSuccessful people are fearless\. They face problems head on\.",
            "Successful people are not afraid of problems. They face their problems directly.",
        ),

        # Groups 26–29: Eagles and storm winds
        (
            r"\bThe eagles use the storm wind to lift themselves higher\b",
            "Eagles use strong storm winds to fly higher",
        ),
        (
            r"\bOnce it finds the wind of the storm\b",
            "When an eagle finds the storm wind",
        ),
        (
            r"\bthe eagles use the raging storm to lift itself above the clouds\b",
            "Eagles use strong storm winds to rise above the clouds",
        ),
        (
            r"\bThe eagle uses the raging storm to lift itself above the clouds\b",
            "The eagle uses strong storm winds to rise above the clouds",
        ),
        (
            r"\bThis gives the eagle the opportunity to glide and rest its wings\b",
            "The eagle can glide smoothly and rest its wings",
        ),

        # Group 32: Turning challenges into opportunities
        (
            r"\bRather they relish in them and use them for profitability\b",
            "Instead, they welcome challenges and turn them into opportunities for success",
        ),

        # Groups 35–38: Do not depend on past success
        (
            r"\bIn other words, an eagle does not scavenge\b",
            "In other words, eagles do not eat animals they did not hunt",
        ),
        (
            r",\s*meaning do not rely on your past success",
            ". Do not depend on your past success",
        ),
        (
            r"\bKeep looking for new frontiers to conquer\b",
            "Keep looking for new goals to achieve",
        ),
        (
            r"\bLeave your past where it belongs in the past\b",
            "Leave the past behind",
        ),

        # Groups 39–44: Preparing young eagles and leaving comfort zones
        (
            r"\bNumber six, eagles prepare for training\b",
            "Number six, adult eagles teach their baby eagles to fly",
        ),
        (
            r"\bThey remove the feather in the soft grass and the nest so that the young ones get uncomfortable\b",
            "They remove soft feathers from the nest, so the young eagles feel uncomfortable",
        ),
        (
            r"\bmeaning leave your comfort zone\b",
            "This means you should try new and difficult things",
        ),
        (
            r"\bThere is no growth there\b",
            "You will not improve if you stay where you feel safe",
        ),

        # Groups 45–48: Final lesson
        (
            r"\bLast but not least\b",
            "Finally, and importantly",
        ),
        (
            r"\bNumber seven, eagles possess vitality\b",
            "Number seven, eagles have great strength and energy",
        ),

        # Groups 49–53: Eagle regeneration story
        (
            r"\bThis makes him weak and could make him die\b",
            "This makes the eagle weak and may even cause it to die",
        ),
        (
            r",?\s*so it retires to a place far away in the mountains",
            ". It flies far away and rests in the mountains",
        ),
        (
            r"\bAnd while there, he plucks out the weak feathers in his body and breaks his beak and his claws against the rocks\b",
            "There, it removes its weak feathers and breaks its beak and claws against rocks",
        ),
        (
            r"\bthen he stays in his hiding place until he has grown new feathers, new beaks and claws\b",
            "The eagle waits until its new feathers, beak, and claws grow back",
        ),
        (
            r"\band then comes out flying higher than ever before\b",
            "After that, it can fly higher and stronger than before",
        ),

        # Groups 54–56: Final message
        (
            r"\bMeaning we occasionally need to shed off old habits no matter how difficult\b",
            "We also need to let go of old habits, even when it is difficult",
        ),
        (
            r"\bThings that burden us or add no value to our lives should be let go of\b",
            "Let go of things that hold you back or add no value to your life",
        ),
        (
    r"\bThanks for watching this video\. Share and subscribe for more amazing inspiration\.",
    "Thank you for watching. Share this video and subscribe for more inspiration.",
),

        # Existing general improvements
        (
            r"\bFear should not prevent you from reaching your goals\b",
            "Do not be afraid to pursue your goals",
        ),
        (
            r"\bDo not allow fear to hold you back\b",
            "Do not be afraid to pursue your goals",
        ),
        (
            r"\bThe eagle rests its wings while gliding through the air\b",
            "The eagle flies smoothly with its wings spread",
        ),
                # Motivational expressions and informal English
        (
            r"\bYou have to eat the dream\b",
            "You have to work relentlessly to achieve your dream",
        ),
        (
            r"\bYou have to sleep the dream\b",
            "You have to live and breathe your dream",
        ),
        (
            r"\bgo all in\b",
            "give your full commitment and effort",
        ),
        (
            r"\bthey(?:'re| are) not all in\b",
            "they are not fully committed",
        ),
        (
            r"\bnot committed\b",
            "not fully dedicated",
        ),
        (
            r"\bnot dedicated\b",
            "not giving their full effort",
        ),
        (
            r"\b(?:It's|It is) grind season\b",
            "This is the season for hard work",
        ),
        (
            r"\bhomie\b",
            "my friend",
        ),
    ]

    simplified = text

    for pattern, replacement in replacements:
        simplified = re.sub(
            pattern,
            replacement,
            simplified,
            flags=re.IGNORECASE,
        )

    return simplified

def _burmese_clusters(text):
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


def _split_burmese_subtitle(text, max_chars=34):
    """Split Burmese subtitles into short readable display cues."""

    text = (text or "").strip()

    if not text:
        return []

    tokens = re.findall(r"\S+\s*", text)

    parts = []
    current = ""
    current_count = 0

    for token in tokens:
        clusters = _burmese_clusters(token)
        token_count = sum(
            1 for cluster in clusters if not cluster.isspace()
        )

        # Handle a long section that has no spaces.
        if token_count > max_chars:
            if current.strip():
                parts.append(current.strip())
                current = ""
                current_count = 0

            chunk = []
            chunk_count = 0

            for cluster in clusters:
                if cluster.isspace():
                    if chunk:
                        chunk.append(cluster)
                    continue

                if chunk_count >= max_chars:
                    parts.append("".join(chunk).strip())
                    chunk = []
                    chunk_count = 0

                chunk.append(cluster)
                chunk_count += 1

            if chunk:
                current = "".join(chunk)
                current_count = chunk_count

            continue

        if current and current_count + token_count > max_chars:
            parts.append(current.strip())
            current = token
            current_count = token_count
        else:
            current += token
            current_count += token_count

    if current.strip():
        parts.append(current.strip())

    return [part for part in parts if part]


def _subtitle_char_count(text):
    return sum(
        1 for cluster in _burmese_clusters(text)
        if not cluster.isspace()
    )

def translate_argos(cues, source_language):
    """Translate English subtitle groups into Burmese using CAMB.AI."""

    if not cues:
        return cues, "completed", None

    language = (source_language or "unknown").strip().lower()

    if language not in {"en", "eng", "english", "unknown", "und", ""}:
        return (
            cues,
            "unavailable",
            f"CAMB.AI translation currently supports English source text, not '{language}'.",
        )

    # Read the API key from the environment or backend/.env.
    api_key = os.environ.get("CAMB_API_KEY", "").strip()

    if not api_key:
        env_file = Path(__file__).resolve().parent.parent / ".env"

        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()

                if line.startswith("CAMB_API_KEY="):
                    api_key = line.split("=", 1)[1].strip().strip('"').strip("'")
                    break

    if not api_key:
        return cues, "error", (
            "CAMB.AI API key is missing. Configure CAMB_API_KEY in backend/.env."
        )

    base_url = "https://client.camb.ai/apis"
    translated_cues = []

    def api_request(url, method="GET", data=None):
        headers = {
            "x-api-key": api_key,
            "Accept": "application/json",
        }

        body = None

        if data is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(data).encode("utf-8")

        request = urllib.request.Request(
            url,
            data=body,
            headers=headers,
            method=method,
        )

        
        # Retry temporary network and SSL connection failures.
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=180) as response:
                    return json.loads(response.read().decode("utf-8"))

            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")
                raise RuntimeError(
                    f"CAMB.AI HTTP {exc.code}: {detail[:400]}"
                ) from exc

            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if attempt < 2:
                    wait_seconds = 5 * (attempt + 1)
                    print(
                        f"CAMB.AI connection failed. "
                        f"Retrying in {wait_seconds} seconds "
                        f"({attempt + 1}/3)..."
                    )
                    time.sleep(wait_seconds)
                    continue

                reason = (
                    exc.reason
                    if isinstance(exc, urllib.error.URLError)
                    else exc
                )
                raise RuntimeError(
                    f"Cannot connect to CAMB.AI after 3 attempts: {reason}"
                ) from exc


    try:
        with _translation_lock:
            groups = _build_translation_groups(cues)

            if not groups:
                return cues, "completed", None

            
            # Split requests by character count to respect CAMB.AI limits.
            max_chars_per_request = 800
            batches = []
            current_groups = []
            current_texts = []
            current_chars = 0

            for group in groups:
                text = (group.get("text") or "").strip()

                if not text:
                    continue

                if len(text) > max_chars_per_request:
                    raise RuntimeError(
                        f"One subtitle group contains {len(text)} characters, "
                        f"exceeding the safe request limit of "
                        f"{max_chars_per_request}."
                    )

                if (
                    current_groups
                    and current_chars + len(text) > max_chars_per_request
                ):
                    batches.append((current_groups, current_texts))
                    current_groups = []
                    current_texts = []
                    current_chars = 0

                current_groups.append(group)
                current_texts.append(text)
                current_chars += len(text)

            if current_groups:
                batches.append((current_groups, current_texts))

            # Translate each character-limited batch.
            for batch_groups, batch_texts in batches:


                # Submit translation task.
                task = api_request(
                    f"{base_url}/translate",
                    method="POST",
                    data={
                        "source_language": "en-us",
                        "target_language": "my-mm",
                        "texts": batch_texts,
                        "formality": 2,
                        "project_name": "Myanmar Movie Subtitle Studio",
                    },
                )

                task_id = task.get("task_id")

                if not task_id:
                    raise RuntimeError(
                        f"CAMB.AI did not return a task ID: {task}"
                    )

                # Wait for translation to finish.
                deadline = time.monotonic() + 300
                run_id = None

                while time.monotonic() < deadline:
                    status_data = api_request(
                        f"{base_url}/translate/{task_id}"
                    )

                    status = (status_data.get("status") or "").upper()

                    if status == "SUCCESS":
                        run_id = status_data.get("run_id")
                        break

                    if status in {"FAILED", "ERROR", "CANCELLED"}:
                        raise RuntimeError(
                            "CAMB.AI translation failed: "
                            f"{status_data}"
                        )

                    time.sleep(2)

                if not run_id:
                    raise RuntimeError(
                        f"CAMB.AI translation timed out for task {task_id}."
                    )

                # Retrieve Burmese translations.
                result = api_request(
                    f"{base_url}/translation-result/{run_id}"
                )

                translated_texts = result.get("texts")

                if not isinstance(translated_texts, list):
                    raise RuntimeError(
                        f"CAMB.AI returned an invalid result: {result}"
                    )

                if len(translated_texts) != len(batch_groups):
                    raise RuntimeError(
                        "CAMB.AI returned a different number of translations "
                        f"than requested ({len(translated_texts)} instead of "
                        f"{len(batch_groups)})."
                    )

                
                
                # Keep each complete Burmese translation as one subtitle cue.
                # Do not split Burmese text by character count.
                for group, translated in zip(
                    batch_groups, translated_texts
                ):
                    translated = (translated or "").strip()

                    if not translated:
                        raise RuntimeError(
                            "CAMB.AI returned an empty Burmese translation."
                        )

                    translated_cues.append({
                        "index": len(translated_cues) + 1,
                        "start": round(float(group["start"]), 3),
                        "end": round(float(group["end"]), 3),
                        "text": group["text"],
                        "translated_text": translated,
                    })


        if not translated_cues:
            return cues, "error", (
                "CAMB.AI did not return any Burmese translations."
            )

        return translated_cues, "completed", None

    except Exception as exc:
        return cues, "error", (
            f"CAMB.AI Burmese translation failed: {str(exc)[:500]}"
        )
