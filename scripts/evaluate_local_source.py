"""Run the frozen local-only source interpretation corpus once, sequentially."""

import hashlib
import json
import time
from pathlib import Path

from src.llm.base import LLMRequest, LLMResponse
from src.llm.errors import LLMError
from src.llm.ollama_provider import OllamaClient
from src.project_intel.explanation import Draft, explain, requires_observation
from src.project_intel.foundation import SourceEvidence
from src.quality.secrets import redact


class RecordingOllama(OllamaClient):
    raw: LLMResponse | None = None

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.raw = super().complete(request)
        return self.raw


def main() -> None:
    path = Path("docs/buildsphere-v3/phases/phase-01/evaluation-corpus.json")
    contents = path.read_bytes()
    corpus = json.loads(contents)
    print(json.dumps({"corpus": corpus["revision"], "sha256": hashlib.sha256(contents).hexdigest()}), flush=True)
    client = RecordingOllama()
    client.installed_digest()
    for group in corpus["groups"]:
        source: str = group["source"]
        digest = hashlib.sha256(source.encode()).hexdigest()
        lines = source.splitlines()
        evidence = SourceEvidence(
            id=digest,
            project_id="controlled-corpus",
            version_id=corpus["revision"],
            analysis_id="isolated-model-evaluation",
            producer_version="frozen-excerpts-v1",
            symbol_id=group["path"],
            file_id=group["path"],
            path=group["path"],
            sha256=digest,
            start_line=1,
            end_line=len(lines),
            lines=lines,
        )
        for index, (expected, question) in enumerate(group["cases"], start=1):
            client.raw = None
            started = time.monotonic()
            row = {"case": f"{group['path']}:{index}", "expected": expected, "question": question}
            try:
                if requires_observation(question):
                    row["status"] = "observation_unavailable"
                else:
                    result = explain(client, question, [evidence])
                    row["result"] = result.model_dump(mode="json", exclude={"evidence"})
            except LLMError as error:
                row["error"] = str(error)
            raw = client.raw
            if raw is not None:
                row["raw_output"] = redact(raw.text)
                try:
                    Draft.model_validate_json(raw.text)
                    row["raw_schema_valid"] = True
                except ValueError:
                    row["raw_schema_valid"] = False
                row["provider_metadata"] = raw.metadata
                row["generation_ms"] = raw.latency_ms
            row["elapsed_ms"] = round((time.monotonic() - started) * 1000)
            print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
