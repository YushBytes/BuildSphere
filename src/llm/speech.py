"""Optional, offline CPU speech. No network downloader or raw-audio store lives here."""

import hashlib
import importlib
import importlib.metadata
import io
import os
import time
import wave
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Any

from src.quality.secrets import redact

MAX_SECONDS = 20
MAX_AUDIO_BYTES = 700_000
SAMPLE_RATE = 16_000
VOICE = "af_heart"
TTS_THREADS = min(4, max(1, (os.cpu_count() or 1) // 2))
STT_REVISION = "3d3d5dee26484f91867d81cb899cfcf72b96be6c"
TTS_REVISION = "f3ff3571791e39611d31c381e3a41a3af07b4987"
MODEL_FILES = {
    "whisper/config.json": (2227, "f3bc3821e9fc76a27bae538e11ae5b677dcdd352b4600429ce7951d398569aeb"),
    "whisper/model.bin": (145216508, "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef"),
    "whisper/tokenizer.json": (2128466, "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
    "whisper/vocabulary.txt": (422309, "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
    "kokoro-v1.0.int8.onnx": (92361271, "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb"),
    "voices-v1.0.bin": (28214398, "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
}
PACKAGES = {"faster-whisper": "1.2.1", "kokoro-onnx": "0.6.1", "onnxruntime": "1.32.0"}


class SpeechUnavailable(RuntimeError):
    pass


class SpeechBusy(RuntimeError):
    pass


class InvalidAudio(ValueError):
    pass


@dataclass(frozen=True)
class Transcription:
    text: str
    audio_ms: int
    elapsed_ms: int
    model: str = "faster-whisper-base.en-int8"
    language: str = "en"


@dataclass(frozen=True)
class SpokenAudio:
    wav: bytes
    audio_ms: int
    elapsed_ms: int
    sample_rate: int
    model: str = "kokoro-82m-v1.0-int8"
    voice: str = VOICE


def read_pcm(data: bytes) -> bytes:
    """Only a bounded, uncompressed mono 16-bit/16 kHz WAV reaches a decoder."""
    if len(data) < 44 or len(data) > MAX_AUDIO_BYTES:
        raise InvalidAudio("Record between 0.25 and 20 seconds of mono PCM audio.")
    try:
        with wave.open(io.BytesIO(data), "rb") as stream:
            if (
                stream.getnchannels() != 1
                or stream.getsampwidth() != 2
                or stream.getframerate() != SAMPLE_RATE
                or stream.getcomptype() != "NONE"
                or not SAMPLE_RATE // 4 <= stream.getnframes() <= SAMPLE_RATE * MAX_SECONDS
            ):
                raise InvalidAudio("Use mono 16-bit 16 kHz WAV, at most 20 seconds.")
            count = stream.getnframes()
            pcm = stream.readframes(count)
            if len(pcm) != count * 2:
                raise InvalidAudio("The audio is incomplete.")
    except (wave.Error, EOFError, OSError):
        raise InvalidAudio("The recording is not a supported PCM WAV.") from None
    return pcm


class SpeechRuntime:
    def __init__(self, directory: Path | None, *, enabled: bool = False):
        self.directory = directory.resolve() if directory else None
        self.enabled = enabled
        self.slot = BoundedSemaphore(1)
        self.initialization = Lock()
        self.verified: dict[str, tuple[int, int]] = {}
        self.stt: Any = None
        self.tts: Any = None

    def path(self, name: str) -> Path:
        if self.directory is None:
            raise SpeechUnavailable("Local speech model storage is not configured.")
        target = (self.directory / name).resolve()
        try:
            target.relative_to(self.directory)
        except ValueError:
            raise SpeechUnavailable("Speech assets must stay inside the configured model directory.") from None
        return target

    def verify(self, kind: str) -> None:
        if not self.enabled or self.directory is None:
            raise SpeechUnavailable("Local speech is disabled. Text and source exploration remain available.")
        required = [name for name in MODEL_FILES if name.startswith("whisper/") == (kind == "stt")]
        try:
            package = "faster-whisper" if kind == "stt" else "kokoro-onnx"
            for dependency in [package, *(["onnxruntime"] if kind == "tts" else [])]:
                if importlib.metadata.version(dependency) != PACKAGES[dependency]:
                    raise SpeechUnavailable("Install the pinned optional speech requirements.")
            for name in required:
                target = (self.directory / name).resolve()
                target.relative_to(self.directory)
                stat = target.stat()
                identity = (stat.st_size, stat.st_mtime_ns)
                if identity != self.verified.get(name):
                    expected_size, expected_hash = MODEL_FILES[name]
                    if stat.st_size != expected_size:
                        raise SpeechUnavailable("Pinned local speech assets are missing or changed.")
                    with target.open("rb") as stream:
                        digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    if digest != expected_hash:
                        raise SpeechUnavailable("Pinned local speech asset verification failed.")
                    self.verified[name] = identity
        except (OSError, ValueError, importlib.metadata.PackageNotFoundError):
            raise SpeechUnavailable("Pinned local speech packages or model assets are unavailable.") from None

    def capabilities(self) -> dict:
        result: dict[str, Any] = {}
        for kind in ("stt", "tts"):
            try:
                self.verify(kind)
                result[kind] = {"available": True, "reason": None}
            except SpeechUnavailable as error:
                result[kind] = {"available": False, "reason": str(error)}
        return {
            **result,
            "language": "en",
            "voice": VOICE,
            "max_recording_seconds": MAX_SECONDS,
            "raw_audio_retained": False,
            "turn_boundary": "explicit-half-duplex",
            "native_speech_preemption": False,
        }

    @contextmanager
    def admission(self, kind: str):
        self.verify(kind)
        if not self.slot.acquire(blocking=False):
            raise SpeechBusy("Local speech is serving another turn. Try again shortly.")
        try:
            yield
        except (SpeechUnavailable, SpeechBusy, InvalidAudio):
            raise
        except (ImportError, OSError, RuntimeError):
            raise SpeechUnavailable(
                "Local speech could not run. Check the pinned speech installation; text remains available."
            ) from None
        finally:
            self.slot.release()

    def transcribe(self, data: bytes) -> Transcription:
        pcm = read_pcm(data)
        started = time.monotonic()
        with self.admission("stt"):
            np = importlib.import_module("numpy")
            signal = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
            if float(np.sqrt(np.mean(signal * signal))) < 0.003:
                raise InvalidAudio("No sufficiently audible recording was detected. Review your microphone input.")
            with self.initialization:
                if self.stt is None:
                    module = importlib.import_module("faster_whisper")
                    self.stt = module.WhisperModel(
                        str(self.path("whisper")),
                        device="cpu",
                        compute_type="int8",
                        cpu_threads=2,
                        num_workers=1,
                        local_files_only=True,
                    )
            segments, _ = self.stt.transcribe(
                signal,
                language="en",
                beam_size=1,
                best_of=1,
                temperature=0.0,
                condition_on_previous_text=False,
                vad_filter=False,
                max_new_tokens=160,
            )
            text = " ".join(segment.text.strip() for segment in segments if segment.no_speech_prob < 0.7).strip()
            if not text or len(text) > 500:
                raise InvalidAudio("No usable question was recognized. Type or record a shorter question.")
            if redact(text) != text:
                raise InvalidAudio("The transcript may contain credentials. Type a question without secrets.")
            return Transcription(
                text, round(len(pcm) / 2 / SAMPLE_RATE * 1000), round((time.monotonic() - started) * 1000)
            )

    def synthesize(self, text: str) -> SpokenAudio:
        if not text.strip() or len(text) > 380 or redact(text) != text:
            raise ValueError("Only a bounded, verified non-sensitive segment can be spoken.")
        started = time.monotonic()
        with self.admission("tts"):
            np = importlib.import_module("numpy")
            with self.initialization:
                if self.tts is None:
                    rt = importlib.import_module("onnxruntime")
                    rt.disable_telemetry_events()
                    options = rt.SessionOptions()
                    options.intra_op_num_threads = TTS_THREADS
                    options.inter_op_num_threads = 1
                    session = rt.InferenceSession(
                        str(self.path("kokoro-v1.0.int8.onnx")),
                        sess_options=options,
                        providers=["CPUExecutionProvider"],
                    )
                    module = importlib.import_module("kokoro_onnx")
                    self.tts = module.Kokoro.from_session(session, str(self.path("voices-v1.0.bin")))
            samples, rate = self.tts.create(text, voice=VOICE, lang="en-us", speed=1.0)
            if rate != 24000 or samples.ndim != 1 or not 0 < len(samples) <= rate * 45:
                raise SpeechUnavailable("Local speech generation exceeded its audio budget.")
            if not bool(np.isfinite(samples).all()):
                raise SpeechUnavailable("Local speech generation returned invalid samples.")
            output = io.BytesIO()
            with wave.open(output, "wb") as stream:
                stream.setnchannels(1)
                stream.setsampwidth(2)
                stream.setframerate(rate)
                stream.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
            return SpokenAudio(
                output.getvalue(), round(len(samples) / rate * 1000), round((time.monotonic() - started) * 1000), rate
            )


@lru_cache(maxsize=1)
def speech_runtime() -> SpeechRuntime:
    directory = os.environ.get("BUILDSPHERE_SPEECH_MODEL_DIR", "")
    return SpeechRuntime(
        Path(directory) if directory else None,
        enabled=os.environ.get("BUILDSPHERE_SPEECH_ENABLED", "").lower() == "true",
    )
