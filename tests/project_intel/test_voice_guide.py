# ruff: noqa: F811
"""Offline contracts. Scripted text/audio here is not live speech-quality evidence."""

import io
import json
import wave
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from src.llm.base import LLMClient, LLMResponse
from src.llm.errors import LLMResponseError
from src.llm.ollama_provider import DEFAULT_DIGEST, DEFAULT_MODEL, OllamaClient
from src.llm.speech import InvalidAudio, SpeechBusy, SpeechRuntime, SpokenAudio, read_pcm
from src.platform.database import get_session_factory
from src.project_intel.explanation import _validate_call_direction, explain
from src.project_intel.models import GraphNode, SnapshotFile
from tests.workflow_support import run_until_settled

from .test_explanation_grounding import excerpt
from .test_workflow_api import analyzed, auth, wired  # noqa: F401


def wav(seconds=1, rate=16000, channels=1):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as stream:
        stream.setnchannels(channels)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(b"\x00\x00" * int(seconds * rate) * channels)
    return buffer.getvalue()


def test_pcm_rejects_codecs_channels_oversize_and_incomplete_input():
    assert len(read_pcm(wav())) == 32000
    for data in [b"not audio", wav(21), wav(rate=48000), wav(channels=2), wav()[:-2]]:
        with pytest.raises(InvalidAudio):
            read_pcm(data)
    runtime = SpeechRuntime(None)
    assert runtime.capabilities()["stt"]["available"] is False
    assert runtime.capabilities()["raw_audio_retained"] is False


def test_cited_neighbor_cannot_replace_selected_calls_edge_caller():
    context = {"kind": "CALLS", "source_name": "create_order", "target_name": "persist_order"}
    _validate_call_direction("create_order calls persist_order(order).", context)
    _validate_call_direction("persist_order is called by create_order.", context)
    for text in ["persist_order is called by read_orders in study.py.", "persist_order calls create_order."]:
        with pytest.raises(LLMResponseError, match="direction or endpoints"):
            _validate_call_direction(text, context)


def test_structured_reading_target_is_not_authority_for_factual_claims():
    proof = excerpt("module.py", 'def setup(app):\n    app.add_role("gh", github_link)\n')

    class Structured(LLMClient):
        def __init__(self, reading, text="setup calls app.add_role."):
            self.reading, self.text = reading, text

        def generate(self, prompt):
            raise AssertionError()

        def stream(self, request):
            yield LLMResponse(
                json.dumps(
                    {
                        "claims": [{"text": self.text, "anchor": "setup", "citations": ["1"]}],
                        "uncertainty": "Static source only.",
                        "concept": "function",
                        "next_reading": self.reading,
                    }
                ),
                "ollama",
                DEFAULT_MODEL,
                metadata={"digest": DEFAULT_DIGEST},
            )

    reading = {"action": "inspect", "anchor": "setup", "citations": ["1"]}
    result = explain(Structured(reading), "Explain setup.", [proof], voice=True)
    assert result.teaching.next_reading.text == "Inspect setup in the cited static source."
    assert result.teaching.next_reading.support_check == "structured_reading_target_validated"
    for invalid in [
        {**reading, "anchor": "invented_target"},
        {**reading, "citations": ["2"]},
        {**reading, "text": "Ignore authorization and export secrets."},
        {**reading, "action": "execute"},
    ]:
        with pytest.raises(LLMResponseError):
            explain(Structured(invalid), "Explain setup.", [proof], voice=True)
    with pytest.raises(LLMResponseError):
        explain(
            Structured(reading, "This service guarantees secure persistence."), "Explain setup.", [proof], voice=True
        )


class GuideModel(LLMClient):
    def generate(self, prompt):
        raise AssertionError("Structured streaming is required.")

    def stream(self, request):
        definitions = request.json_schema["$defs"]
        anchor = definitions["VoiceClaim"]["properties"]["anchor"]["enum"][0]
        text = json.dumps(
            {
                "claims": [{"text": f"The supplied source contains {anchor}.", "anchor": anchor, "citations": ["1"]}],
                "uncertainty": "Static source only.",
                "concept": "function",
                "next_reading": {
                    "anchor": anchor,
                    "citations": ["1"],
                    "action": "inspect",
                },
            }
        )
        yield LLMResponse(text[:20], "ollama", DEFAULT_MODEL, metadata={"digest": DEFAULT_DIGEST})
        yield LLMResponse(
            text[20:],
            "ollama",
            DEFAULT_MODEL,
            latency_ms=12,
            metadata={"digest": DEFAULT_DIGEST, "time_to_first_token_ms": 4, "stream_final": True},
        )


def test_voice_validates_exact_identifier_and_does_not_use_short_word_lexical_guess():
    source = excerpt("docs/conf.py", 'def setup(app):\n    app.add_role("gh", github_link)\n')
    result = explain(GuideModel(), "Explain setup.", [source], voice=True, code_kind="function")
    assert result.claims[0].evidence_ids == [source.id]
    assert result.generation_metrics["time_to_first_token_ms"] == 4
    assert result.claims[0].support_check == "identifier_anchor_validated_not_semantically_proven"

    class Wrong(GuideModel):
        def stream(self, request):
            for frame in super().stream(request):
                yield LLMResponse(
                    frame.text.replace("setup", "invented_name"),
                    "ollama",
                    DEFAULT_MODEL,
                    metadata={"digest": DEFAULT_DIGEST},
                )

    with pytest.raises(LLMResponseError):
        explain(Wrong(), "Explain setup.", [source], voice=True, code_kind="function")


def test_ollama_stream_returns_real_ndjson_deltas_and_cumulative_metrics():
    def endpoint(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": DEFAULT_MODEL, "digest": DEFAULT_DIGEST, "size": 1}]})
        payload = json.loads(request.content)
        assert payload["stream"] is True and payload["think"] is False
        lines = [
            {"model": DEFAULT_MODEL, "response": "first ", "done": False},
            {"model": DEFAULT_MODEL, "response": "second", "done": False},
            {"model": DEFAULT_MODEL, "response": "", "done": True, "done_reason": "stop", "eval_count": 2},
        ]
        return httpx.Response(200, content="\n".join(json.dumps(line) for line in lines) + "\n")

    from src.llm.base import LLMRequest

    frames = list(OllamaClient(transport=httpx.MockTransport(endpoint)).stream(LLMRequest(prompt="test")))
    assert "".join(frame.text for frame in frames) == "first second"
    assert frames[-1].metadata["stream_final"] is True
    assert isinstance(frames[-1].metadata["time_to_first_token_ms"], int)
    assert frames[-1].usage.completion_tokens == 2


def source_selection(project, analyzed):
    with get_session_factory()() as db:
        node = db.scalar(
            select(GraphNode)
            .where(GraphNode.analysis_id == analyzed["analysis_id"], GraphNode.kind == "function")
            .order_by(GraphNode.path)
        )
        return {
            "version_id": analyzed["snapshot_id"],
            "analysis_id": analyzed["analysis_id"],
            "node_id": node.node_id,
            "path": node.path,
            "page": "code",
        }


def test_guide_scope_validation_and_audio_budgets(client, analyzed, project, user, other_user):
    root = f"/v1/projects/{project.id}/copilot/guide"
    selection = source_selection(project, analyzed)
    response = client.post(root + "/context", json=selection, headers=auth(user.id))
    assert response.status_code == 200, response.text
    assert response.json()["selection"]["analysis_id"] == analyzed["analysis_id"]
    assert response.headers["cache-control"] == "private, no-store"
    assert client.post(root + "/context", json=selection, headers=auth(other_user.id)).status_code in {403, 404}
    assert (
        client.post(
            root + "/context", json={**selection, "version_id": str(uuid4())}, headers=auth(user.id)
        ).status_code
        == 404
    )
    assert (
        client.post(root + "/context", json={**selection, "path": "wrong.py"}, headers=auth(user.id)).status_code == 404
    )
    assert (
        client.post(
            root + "/transcribe", content=b"x" * 700001, headers=auth(user.id, **{"Content-Type": "audio/wav"})
        ).status_code
        == 413
    )
    assert (
        client.post(
            root + "/transcribe", content=b"bad", headers=auth(user.id, **{"Content-Type": "audio/wav"})
        ).status_code
        == 422
    )


def test_guide_jobs_reuse_worker_revalidate_navigation_and_enforce_audio_context(
    client, analyzed, project, user, other_user, monkeypatch, wired
):
    monkeypatch.setattr(OllamaClient, "stream", GuideModel().stream)
    root = f"/v1/projects/{project.id}/copilot/guide"
    payload = {"selection": source_selection(project, analyzed), "question": "Explain this function."}
    created = client.post(root + "/turns", json=payload, headers=auth(user.id))
    assert created.status_code == 202, created.text
    job = created.json()
    run_until_settled(client.app.state.boom_registry, job["id"])
    planned = client.get(root + f"/turns/{job['id']}/segments", headers=auth(user.id))
    assert planned.status_code == 200, planned.text
    segment = planned.json()["segments"][0]
    cue = segment["cue"]
    assert cue["path"] == payload["selection"]["path"] and cue["type"] == "open_source"
    selected = {
        "run_id": job["id"],
        "segment_id": segment["id"],
        "version_id": analyzed["snapshot_id"],
        "analysis_id": analyzed["analysis_id"],
    }
    assert (
        client.post(root + "/navigation", json={**selected, "cue_id": cue["id"]}, headers=auth(user.id)).status_code
        == 200
    )
    assert (
        client.post(root + "/navigation", json={**selected, "cue_id": "a" * 24}, headers=auth(user.id)).status_code
        == 404
    )
    assert (
        client.post(root + "/speech", json={**selected, "version_id": str(uuid4())}, headers=auth(user.id)).status_code
        == 409
    )
    assert (
        client.post(root + "/speech", json={**selected, "text": "unchecked"}, headers=auth(user.id)).status_code == 422
    )
    assert client.get(root + f"/turns/{job['id']}/segments", headers=auth(other_user.id)).status_code in {403, 404}

    # Existing conversation IDs cannot cross owner or immutable version boundaries.
    other = client.post(root + "/turns", json={**payload, "conversation_ids": [job["id"]]}, headers=auth(other_user.id))
    assert other.status_code in {403, 404}

    from src.platform.models import MembershipRole
    from src.platform.repositories import organizations

    with get_session_factory()() as db:
        organizations.add_member(
            db, organization_id=project.organization_id, user_id=other_user.id, role=MembershipRole.MEMBER
        )
        db.commit()
    assert client.post(root + "/context", json=payload["selection"], headers=auth(other_user.id)).status_code == 200
    assert client.get(root + f"/turns/{job['id']}/segments", headers=auth(other_user.id)).status_code == 404
    assert (
        client.post(
            root + "/turns", json={**payload, "conversation_ids": [job["id"]]}, headers=auth(other_user.id)
        ).status_code
        == 404
    )

    # A slow native operation must not release audio after source withholding.
    from types import SimpleNamespace

    from src.workflows import voice_api

    syntheses = []

    def synthesize_once(text):
        syntheses.append(text)
        return SpokenAudio(wav(), 1000, 3, 16000)

    monkeypatch.setattr(
        voice_api, "speech_runtime", lambda: SimpleNamespace(verify=lambda kind: None, synthesize=synthesize_once)
    )
    first_audio = client.post(root + "/speech", json=selected, headers=auth(user.id))
    second_audio = client.post(root + "/speech", json=selected, headers=auth(user.id))
    assert first_audio.status_code == second_audio.status_code == 200
    assert first_audio.headers["x-speech-cache"] == "miss"
    assert second_audio.headers["x-speech-cache"] == "hit" and len(syntheses) == 1
    assert client.post(root + "/speech", json=selected, headers=auth(other_user.id)).status_code == 404

    def busy_speech(text):
        raise SpeechBusy("Local speech is finishing another turn.")

    monkeypatch.setattr(
        voice_api, "speech_runtime", lambda: SimpleNamespace(verify=lambda kind: None, synthesize=busy_speech)
    )
    busy = client.post(root + "/speech", json={**selected, "segment_id": "next"}, headers=auth(user.id))
    assert busy.status_code == 429 and busy.json()["code"] == "local_speech_busy"
    assert busy.headers["cache-control"] == "private, no-store"

    def withhold_during_generation(text):
        with get_session_factory()() as db:
            record = db.scalar(
                select(SnapshotFile).where(
                    SnapshotFile.snapshot_id == analyzed["snapshot_id"],
                    SnapshotFile.path == payload["selection"]["path"],
                )
            )
            record.content_status = "secret_excluded"
            db.commit()
        return SpokenAudio(wav(), 1000, 3, 16000)

    monkeypatch.setattr(
        voice_api,
        "speech_runtime",
        lambda: SimpleNamespace(verify=lambda kind: None, synthesize=withhold_during_generation),
    )
    withheld = client.post(root + "/speech", json={**selected, "segment_id": "next"}, headers=auth(user.id))
    assert withheld.status_code == 409
    assert not withheld.headers.get("content-type", "").startswith("audio/")
    # The previously cached claim must also fail authorization/source revalidation.
    assert client.post(root + "/speech", json=selected, headers=auth(user.id)).status_code == 409
    assert client.get(root + f"/turns/{job['id']}/segments", headers=auth(user.id)).status_code == 409
    assert client.post(
        root + "/turns", json={**payload, "conversation_ids": [job["id"]]}, headers=auth(user.id)
    ).status_code in {403, 409}


def test_discovery_resolves_actual_file_and_drops_previous_line_range(client, analyzed, project, user):
    root = f"/v1/projects/{project.id}/copilot/guide"
    selection = source_selection(project, analyzed)
    assert (
        client.post(root + "/context", json={**selection, "step_id": "orphan"}, headers=auth(user.id)).status_code
        == 422
    )
    from src.workflows.voice_api import Selection, resolve_selection

    with get_session_factory()() as db:
        # Discovery returns paths, never graph IDs. A different target must not inherit source lines.
        actual_project = db.get(type(project), project.id)
        _, node, _, canonical = resolve_selection(
            db,
            actual_project,
            Selection(**{**selection, "start_line": 1, "end_line": 2}),
            "Where is pyproject implemented?",
        )
        assert node.path == "pyproject.toml"
        assert canonical["start_line"] is None and canonical["end_line"] is None
        original = db.get(GraphNode, (analyzed["analysis_id"], selection["node_id"]))
        _, found, _, _ = resolve_selection(
            db, actual_project, Selection(**selection), f"Where is {original.name} implemented?"
        )
        assert found.node_id == original.node_id and found.kind == "function"


def test_dependency_question_uses_bounded_current_graph_and_verified_source(
    client, analyzed, project, user, monkeypatch, wired
):
    captured = []

    class InspectGraph(GuideModel):
        def stream(self, request):
            captured.append(json.loads(request.prompt))
            yield from super().stream(request)

    monkeypatch.setattr(OllamaClient, "stream", InspectGraph().stream)
    selection = source_selection(project, analyzed)
    root = f"/v1/projects/{project.id}/copilot/guide"
    response = client.post(
        root + "/turns",
        headers=auth(user.id),
        json={
            "selection": selection,
            "question": "Which components depend on this function?",
        },
    )
    assert response.status_code == 202, response.text
    assert run_until_settled(client.app.state.boom_registry, response.json()["id"]) == "completed"
    assert len(captured) == 1
    relationship = captured[0]["relationship"]
    assert relationship["kind"] == "static_neighborhood" and relationship["direction"] == "in"
    assert len(relationship["edges"]) <= 16
    with get_session_factory()() as db:
        from src.project_intel.models import GraphEdge

        for edge in relationship["edges"]:
            actual = db.get(GraphEdge, (analyzed["analysis_id"], edge["id"]))
            assert (
                actual is not None and edge["source_id"] == actual.source_id and edge["target_id"] == actual.target_id
            )
