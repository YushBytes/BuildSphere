"""Explicit installer/verifier for the approved optional local speech assets.

Run from the repository root with python -m scripts.setup_local_speech.
The application never calls this downloader or fetches models at runtime.
"""

import argparse
import hashlib
import tempfile
from pathlib import Path

import httpx

from src.llm.speech import MODEL_FILES, STT_REVISION, SpeechRuntime


def model_url(name: str) -> str:
    if name.startswith("whisper/"):
        return f"https://huggingface.co/Systran/faster-whisper-base.en/resolve/{STT_REVISION}/{name.split('/', 1)[1]}"
    return f"https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/{name}"


def install(directory: Path, *, download: bool) -> dict:
    root = directory.resolve()
    root.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=httpx.Timeout(45, connect=10), follow_redirects=True, trust_env=False) as client:
        for name, (size, digest) in MODEL_FILES.items():
            target = (root / name).resolve()
            target.relative_to(root)
            if target.exists():
                with target.open("rb") as stream:
                    if target.stat().st_size != size or hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                        raise ValueError("An existing speech asset differs from its pin; refusing to overwrite it.")
                continue
            if not download:
                raise ValueError("Approved speech assets are missing. Use --download to install them explicitly.")
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(
                    dir=target.parent, prefix=".speech-", suffix=".part", delete=False
                ) as stream:
                    temporary = Path(stream.name).resolve()
                    temporary.relative_to(root)
                    hasher = hashlib.sha256()
                    count = 0
                    with client.stream("GET", model_url(name)) as response:
                        response.raise_for_status()
                        for block in response.iter_bytes(1024 * 1024):
                            count += len(block)
                            if count > size:
                                raise ValueError("The model download exceeded its approved size.")
                            hasher.update(block)
                            stream.write(block)
                if count != size or hasher.hexdigest() != digest:
                    raise ValueError("The downloaded model did not match its approved hash.")
                if target.exists():
                    raise ValueError("A speech asset appeared during installation; refusing to replace it.")
                temporary.replace(target)
            finally:
                if temporary is not None and temporary.exists():
                    temporary.relative_to(root)
                    temporary.unlink()
    return SpeechRuntime(root, enabled=True).capabilities()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--directory", type=Path, required=True, help="Dedicated local model directory; not source data."
    )
    parser.add_argument("--download", action="store_true", help="Explicitly download the six approved model files.")
    args = parser.parse_args()
    result = install(args.directory, download=args.download)
    print(result)
    if not all(result[kind]["available"] for kind in ("stt", "tts")):
        raise SystemExit("Install requirements-speech.txt and re-run verification.")


if __name__ == "__main__":
    main()
