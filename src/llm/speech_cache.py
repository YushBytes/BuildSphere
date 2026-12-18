"""Short-lived, memory-only synthesis reuse; callers must reauthorize every hit."""

import time
from collections import OrderedDict
from threading import Lock

from .speech import SpokenAudio


class SpeechCache:
    def __init__(self, *, max_bytes: int = 8 * 1024 * 1024, max_entries: int = 16, ttl: float = 120):
        self.max_bytes = max_bytes
        self.max_entries = max_entries
        self.ttl = ttl
        self.lock = Lock()
        self.items: OrderedDict[tuple[str, ...], tuple[float, SpokenAudio]] = OrderedDict()

    def _expire(self) -> None:
        now = time.monotonic()
        for key, (deadline, _) in list(self.items.items()):
            if deadline <= now:
                del self.items[key]

    def get(self, key: tuple[str, ...]) -> SpokenAudio | None:
        with self.lock:
            self._expire()
            entry = self.items.get(key)
            if entry is None:
                return None
            self.items.move_to_end(key)
            return entry[1]

    def put(self, key: tuple[str, ...], audio: SpokenAudio) -> None:
        with self.lock:
            self._expire()
            if len(audio.wav) > self.max_bytes:
                return
            self.items[key] = (time.monotonic() + self.ttl, audio)
            self.items.move_to_end(key)
            while (
                len(self.items) > self.max_entries
                or sum(len(item.wav) for _, item in self.items.values()) > self.max_bytes
            ):
                self.items.popitem(last=False)


speech_cache = SpeechCache()
