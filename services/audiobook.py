"""Audiobook service adapted from the team's Edge-TTS backend.

No shared store, server, credentials, or external JavaScript player is required.
"""
import asyncio
import io
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import wave

MAX_AUDIOBOOK_CHARS = 6_000
MAX_OFFLINE_CHARS = 6_000
VOICES = {
    "Indian English — Neerja (female)": "en-IN-NeerjaNeural",
    "Indian English — Prabhat (male)": "en-IN-PrabhatNeural",
    "Hindi — Swara (female)": "hi-IN-SwaraNeural",
    "Hindi — Madhur (male)": "hi-IN-MadhurNeural",
    "Marathi — Aarohi (female)": "mr-IN-AarohiNeural",
    "Marathi — Manohar (male)": "mr-IN-ManoharNeural",
    "US English — Aria (female)": "en-US-AriaNeural",
    "US English — Guy (male)": "en-US-GuyNeural",
    "UK English — Sonia (female)": "en-GB-SoniaNeural",
}
RATES = {"-25%", "-10%", "+0%", "+15%", "+30%", "+50%"}


class AudiobookError(Exception):
    """A user-facing synthesis or validation error."""


def split_into_parts(text, limit=MAX_AUDIOBOOK_CHARS):
    """Keep all text in order, splitting at a nearby line or word boundary."""
    if limit < 1:
        raise ValueError("Invalid part limit.")
    text = str(text).strip()
    parts = []
    while text:
        if len(text) <= limit:
            parts.append(text)
            break
        boundary = max(text.rfind("\n", limit // 2, limit + 1),
                       text.rfind(" ", limit // 2, limit + 1))
        if boundary <= 0:
            boundary = limit
        part = text[:boundary].strip()
        if part:
            parts.append(part)
        text = text[boundary:].lstrip()
    return parts


def repair_english_spacing(text):
    """Conservatively segment suspiciously fused English text.

    Normal lines, URLs, code-like tokens, numbers and non-English text are
    left alone. The editor lets the student verify any suggested splits.
    """
    import wordninja

    def repair_line(line):
        tokens = re.findall(r"[A-Za-z]+", line)
        letters = sum(len(t) for t in tokens)
        # Only activate on lines with a very long run or unusually dense runs.
        if not any(len(t) >= 24 for t in tokens):
            return line
        if letters and sum(len(t) for t in tokens if len(t) >= 16) / letters < 0.55:
            return line
        if re.search(r"https?://|www\.|[{}=]|[\u0900-\u097f]", line):
            return line

        def split_token(match):
            token = match.group()
            if len(token) < 7 or token.isupper():
                return token
            # Keep case and letters. Split CamelCase before dictionary guessing.
            camel = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", token)
            pieces = []
            for run in camel.split():
                if run.isupper() or len(run) < 7:
                    pieces.append(run)
                    continue
                guess = wordninja.split(run)
                # Reject dropped characters and excessively fragmented guesses.
                if len(guess) > 1 and "".join(guess).casefold() == run.casefold() and sum(len(x) <= 1 for x in guess) <= 1:
                    offset = 0
                    for item in guess:
                        pieces.append(run[offset:offset + len(item)])
                        offset += len(item)
                else:
                    pieces.append(run)
            return " ".join(pieces)

        line = re.sub(r"[A-Za-z]+", split_token, line)
        # Prevent punctuation-delimited words running into the next word.
        line = re.sub(r"(?<=[.!?;:)])(?=[A-Za-z])", " ", line)
        line = re.sub(r"(?<=[a-z])(?=\()", " ", line)
        return line

    return "\n".join(repair_line(line) for line in str(text).split("\n"))


def prepare_text(text):
    # Remove extraction metadata, but preserve words/punctuation in the notes.
    text = re.sub(r"^\[Document:\s*[^\n]*\]\s*$", "", str(text), flags=re.M)
    text = re.sub(r"^\[Page \d+\]\s*$", "", text, flags=re.M)
    text = re.sub(r"^--- NEXT DOCUMENT ---\s*$", "\n", text, flags=re.M)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return text.strip()


async def _edge_audio(text, voice, rate):
    try:
        import edge_tts
    except ImportError as exc:
        raise AudiobookError("Install edge-tts in the active virtual environment.") from exc

    async def collect():
        result = io.BytesIO()
        # Edge-TTS handles its internal service-sized chunks in the correct order.
        job = edge_tts.Communicate(
            text, voice=voice, rate=rate, connect_timeout=15, receive_timeout=45
        )
        async for part in job.stream():
            if part.get("type") == "audio" and part.get("data"):
                result.write(part["data"])
        return result.getvalue()

    try:
        data = await asyncio.wait_for(collect(), timeout=min(100, 35 + len(text) / 120))
    except Exception as exc:
        # Show only the exception category/status, not credentials or passage text.
        status = getattr(exc, "status", None)
        diagnostic = type(exc).__name__ + (f" (HTTP {status})" if isinstance(status, int) else "")
        raise AudiobookError(
            f"Online narration failed: {diagnostic}. "
            "Try the Windows offline voice or test the online service with a short sentence."
        ) from exc
    if not data:
        raise AudiobookError("Speech service returned no audio. Try another voice.")
    return data


def _windows_audio(text, rate):
    if os.name != "nt":
        raise AudiobookError("Windows offline voice is only available on Windows.")
    if len(text) > MAX_OFFLINE_CHARS:
        raise AudiobookError("Windows offline mode supports 6,000 characters per part.")

    # Static script only. Text and file paths are data, not interpolated commands.
    script = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $s.Rate = [int]$env:EDUMIND_TTS_RATE
    $s.SetOutputToWaveFile($env:EDUMIND_TTS_WAV)
    $text = [System.IO.File]::ReadAllText($env:EDUMIND_TTS_TEXT, [System.Text.Encoding]::UTF8)
    $s.Speak($text)
} finally {
    $s.Dispose()
}
"""
    with TemporaryDirectory(prefix="edumind-audio-") as folder:
        text_path = Path(folder) / "notes.txt"
        wav_path = Path(folder) / "notes.wav"
        text_path.write_text(text, encoding="utf-8")
        env = os.environ.copy()
        env.update(EDUMIND_TTS_TEXT=str(text_path),
                   EDUMIND_TTS_WAV=str(wav_path),
                   EDUMIND_TTS_RATE=str(max(-10, min(10, round(int(rate[:-1]) / 10)))))
        try:
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                check=True, env=env, timeout=180, capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            data = wav_path.read_bytes()
            with wave.open(io.BytesIO(data), "rb") as wav:
                if wav.getnframes() < 1:
                    raise ValueError("Empty audio file")
        except (OSError, subprocess.SubprocessError, ValueError, wave.Error) as exc:
            raise AudiobookError(
                "Windows could not synthesize speech. Check installed Windows speech voices."
            ) from exc
    return data


def generate_audiobook(text, voice, rate="+0%", engine="edge"):
    """Return (audio bytes, MIME type, extension), without silently truncating."""
    spoken = prepare_text(text)
    if not spoken:
        raise AudiobookError("Enter readable text first.")
    if rate not in RATES:
        raise AudiobookError("Invalid narration speed.")
    if len(spoken) > MAX_AUDIOBOOK_CHARS:
        raise AudiobookError("Choose a shorter audiobook part (6,000 characters max).")
    if engine == "windows":
        return _windows_audio(spoken, rate), "audio/wav", "wav"
    if engine != "edge" or voice not in VOICES.values():
        raise AudiobookError("Invalid narration engine or voice.")
    # Streamlit invokes this synchronous service in its script thread.
    return asyncio.run(_edge_audio(spoken, voice, rate)), "audio/mpeg", "mp3"
