"""
Exports the published JSON Schemas of the Intelligence contracts to
packages/contracts/intelligence/. tests/intelligence/test_contracts.py fails
if the committed schema drifts from the Pydantic models, so contract changes
are always deliberate and reviewable.

Usage:  python scripts/export_contracts.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.intelligence.contracts.v1 import ProjectSpecification  # noqa: E402

OUT = ROOT / "packages" / "contracts" / "intelligence"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / "project-specification.v1.schema.json"
    target.write_text(
        json.dumps(ProjectSpecification.model_json_schema(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"wrote {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
