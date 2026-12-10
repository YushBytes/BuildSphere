"""Run the frozen local-only source interpretation corpus once, sequentially."""

import hashlib
import json
import time
from pathlib import Path

from src.llm.errors import LLMError
from src.llm.ollama_provider import OllamaClient
from src.project_intel.explanation import explain, requires_observation
from src.project_intel.foundation import SourceEvidence


def main() -> None:
    path = Path("docs/buildsphere-v3/phases/phase-01/evaluation-corpus.json")
    contents = path.read_bytes()
    corpus = json.loads(contents)
    print(json.dumps({"corpus": corpus["revision"], "sha256": hashlib.sha256(contents).hexdigest()}), flush=True)
    client = OllamaClient()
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
            row["elapsed_ms"] = round((time.monotonic() - started) * 1000)
            print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
