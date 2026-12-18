from src.llm.speech import SpokenAudio
from src.llm.speech_cache import SpeechCache


def test_synthesis_cache_expires_without_refreshing_retention_and_stays_bounded(monkeypatch):
    clock = [10.0]
    monkeypatch.setattr("src.llm.speech_cache.time.monotonic", lambda: clock[0])
    cache = SpeechCache(max_bytes=6, max_entries=2, ttl=2)
    audio = SpokenAudio(b"wav", 100, 20, 24000)
    owner = ("organization", "project", "owner", "snapshot", "run", "segment")
    peer = (*owner[:2], "peer", *owner[3:])
    cache.put(owner, audio)
    assert cache.get(peer) is None
    assert cache.get(owner) is audio
    clock[0] = 11.0
    assert cache.get(owner) is audio
    clock[0] = 12.0
    assert cache.get(owner) is None
    for i in range(5):
        cache.put((str(i),), audio)
    assert len(cache.items) == 2 and cache.get(("2",)) is None
    cache.put(("large",), SpokenAudio(b"too large", 100, 20, 24000))
    assert cache.get(("large",)) is None
