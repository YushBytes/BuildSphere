"""Generates src/bench/datasets/core-1.0.0.json (run once; the output file is the versioned dataset)."""

import copy
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(sys.argv[1])
sys.path.insert(0, str(ROOT))
import os  # noqa: E402

os.environ.setdefault("API_KEY", "x")
from tests.intelligence.fixtures import ARCHITECTURE, FEASIBILITY, IDEA, REQUIREMENTS, SRS, TECHNOLOGY  # noqa: E402

tasks: list[dict] = []


def task(
    key,
    category,
    difficulty,
    kind,
    input,
    expected,
    *,
    method="deterministic",
    constraints=None,
    control=None,
    scripted_only=False,
    expected_artifacts=None,
):
    tasks.append(
        {
            "key": key,
            "category": category,
            "difficulty": difficulty,
            "kind": kind,
            "evaluation_method": method,
            "input": input,
            "expected": expected,
            "constraints": constraints or {},
            "control": control,
            "scripted_only": scripted_only,
            "expected_artifacts": expected_artifacts or [],
        }
    )


# ── 1-5, 7: AI-generated engineering artifacts (rubric; configured provider, or scripted reference responses) ──
BOOKING_TOPICS = [["book", "booking"], ["pay", "payment", "membership"], ["schedule", "trainer"]]
task(
    "req-fitslot",
    "requirement_understanding",
    "medium",
    "intelligence.requirements",
    {"idea": IDEA, "scripted_response": REQUIREMENTS},
    {
        "required_topics": BOOKING_TOPICS,
        "forbidden_topics": [["blockchain"], ["machine learning", "ai model"]],
        "min_requirements": 3,
        "min_score": 0.8,
    },
    method="rubric",
)
flawed = copy.deepcopy(REQUIREMENTS)
flawed["requirements"] = [r for r in flawed["requirements"] if "pay" not in (r["title"] + r["description"]).lower()]
flawed["requirements"][0] = {
    **flawed["requirements"][0],
    "title": "Blockchain loyalty tokens",
    "description": "Members earn blockchain tokens for attending classes.",
}
task(
    "req-fitslot-negative-control",
    "requirement_understanding",
    "medium",
    "intelligence.requirements",
    {"idea": IDEA, "scripted_response": flawed},
    {"required_topics": BOOKING_TOPICS, "forbidden_topics": [["blockchain"]], "min_requirements": 3, "min_score": 0.8},
    method="rubric",
    control="negative",
    scripted_only=True,
)
task(
    "brief-srs-fitslot",
    "engineering_brief",
    "medium",
    "intelligence.srs",
    {"idea": IDEA, "requirements": REQUIREMENTS, "scripted_response": SRS},
    {
        "required_fields": ["project_overview", "problem_statement", "objectives", "scope", "use_cases"],
        "references_requirements": True,
        "min_score": 0.8,
    },
    method="rubric",
)
task(
    "srs-completeness-fitslot",
    "srs_completeness",
    "hard",
    "intelligence.srs",
    {"idea": IDEA, "requirements": REQUIREMENTS, "scripted_response": SRS},
    {
        "required_fields": [
            "project_overview",
            "problem_statement",
            "objectives",
            "scope",
            "stakeholders",
            "use_cases",
            "data_requirements",
            "api_requirements",
            "integration_requirements",
        ],
        "references_requirements": True,
        "min_score": 0.75,
    },
    method="rubric",
)
srs_gap = copy.deepcopy(SRS)
for k in ("use_cases", "data_requirements", "api_requirements", "integration_requirements", "stakeholders"):
    srs_gap.pop(k, None)
task(
    "srs-completeness-negative-control",
    "srs_completeness",
    "hard",
    "intelligence.srs",
    {"idea": IDEA, "requirements": REQUIREMENTS, "scripted_response": srs_gap},
    {
        "required_fields": [
            "project_overview",
            "problem_statement",
            "objectives",
            "scope",
            "stakeholders",
            "use_cases",
            "data_requirements",
            "api_requirements",
            "integration_requirements",
        ],
        "references_requirements": True,
        "min_score": 0.75,
    },
    method="rubric",
    control="negative",
    scripted_only=True,
)
task(
    "feasibility-fitslot",
    "feasibility_reasoning",
    "medium",
    "intelligence.feasibility",
    {"idea": IDEA, "requirements": REQUIREMENTS, "scripted_response": FEASIBILITY},
    {
        "required_dimensions": [
            "technical",
            "operational",
            "cost",
            "time_complexity",
            "infrastructure",
            "integration",
            "security",
        ],
        "min_score": 0.85,
    },
    method="rubric",
)
task(
    "technology-fitslot",
    "technology_selection",
    "medium",
    "intelligence.technology",
    {"idea": IDEA, "requirements": REQUIREMENTS, "scripted_response": TECHNOLOGY},
    {"min_categories": 3, "requires_rationale": True, "min_score": 0.8},
    method="rubric",
)

# ── 2: clarification and ambiguity (deterministic rules) ──
task(
    "clarify-payments-no-auth",
    "clarification_ambiguity",
    "easy",
    "intelligence.ambiguity",
    {"idea": IDEA, "requirements": REQUIREMENTS, "answered": []},
    {"must_include_topics": ["payments", "authentication"], "must_not_include_topics": []},
)  # categories
task(
    "clarify-answered-topics-not-repeated",
    "clarification_ambiguity",
    "medium",
    "intelligence.ambiguity",
    {
        "idea": IDEA,
        "requirements": REQUIREMENTS,
        "answered": [
            "Members log in with email and password; trainers use the same login.",
            "Payments are recurring monthly card payments in EUR through Stripe; refunds within 14 days.",
        ],
    },
    {"must_include_topics": [], "must_not_include_topics": ["payments", "authentication"]},
)

# ── 6, 8, 10: repository understanding, architecture, API and database extraction (static analysis) ──
SHOP = {
    "shop/__init__.py": "",
    "shop/api.py": "from fastapi import APIRouter\nfrom shop.orders import "
    'create_order\n\nrouter = APIRouter(prefix="/orders")\n\n\n'
    '@router.get("/{order_id}")\ndef get_order(order_id: int):\n    return {"id": order_id}\n\n\n'
    '@router.post("")\ndef post_order():\n    return create_order()\n',
    "shop/orders.py": "from sqlalchemy import Column, Integer, String\nfrom shop.db import "
    "Base\nfrom shop import pricing\n\n\n"
    'class Order(Base):\n    __tablename__ = "orders"\n    id = Column(Integer, primary_key=True)\n'
    "    status = Column(String)\n\n\ndef create_order():\n    return pricing.total([])\n",
    "shop/pricing.py": "from shop.orders import Order\n\n\ndef total(items):\n    return sum(items) if items else 0\n",
    "shop/db.py": "from sqlalchemy.orm import declarative_base\n\nBase = declarative_base()\n",
    "main.py": "from fastapi import FastAPI\nfrom shop.api import router\n\napp = "
    "FastAPI()\napp.include_router(router)\n",
}
task(
    "repo-symbols-shop",
    "repository_understanding",
    "medium",
    "pi.static",
    {"files": SHOP},
    {"symbols": ["get_order", "post_order", "Order", "create_order", "total"], "min_recall": 1.0, "min_precision": 0.6},
)
task(
    "api-routes-shop",
    "api_database_extraction",
    "medium",
    "pi.static",
    {"files": SHOP},
    {
        "routes": ["GET /orders/{order_id}", "POST /orders"],
        "models": ["Order"],
        "min_recall": 1.0,
        "min_precision": 1.0,
    },
)
task(
    "api-routes-flask",
    "api_database_extraction",
    "hard",
    "pi.static",
    {
        "files": {
            "app.py": 'from flask import Flask\napp = Flask(__name__)\n\n\n@app.route("/health")\ndef health():\n'
            '    return "ok"\n\n\n@app.route("/items", methods=["POST"])\ndef add_item():\n    return "", 201\n'
        }
    },
    {"routes": ["GET /health", "POST /items"], "models": [], "min_recall": 1.0, "min_precision": 1.0},
)
task(
    "architecture-cycle-shop",
    "architecture_analysis",
    "hard",
    "pi.architecture",
    {"files": SHOP},
    {
        "cycles": [["shop/orders.py", "shop/pricing.py"]],
        "edges_include": [["main.py", "shop/api.py"], ["shop/api.py", "shop/orders.py"]],
    },
)
task(
    "architecture-no-cycle",
    "architecture_analysis",
    "easy",
    "pi.architecture",
    {"files": {"pkg/__init__.py": "", "pkg/a.py": "from pkg import b\n", "pkg/b.py": "X = 1\n"}},
    {"cycles": [], "edges_include": [["pkg/a.py", "pkg/b.py"]]},
)

# ── 9: dependency analysis ──
task(
    "deps-requirements",
    "dependency_analysis",
    "easy",
    "pi.dependencies",
    {"manifests": {"requirements.txt": "fastapi==0.110.0\nsqlalchemy>=2.0\n# comment\nrequests\n-e .\n"}},
    {
        "dependencies": [["fastapi", True], ["sqlalchemy", False], ["requests", False]],
        "min_precision": 1.0,
        "min_recall": 1.0,
    },
)
task(
    "deps-pyproject-and-package-json",
    "dependency_analysis",
    "medium",
    "pi.dependencies",
    {
        "manifests": {
            "pyproject.toml": '[project]\nname = "svc"\ndependencies = ["httpx==0.27.0", "pydantic>=2"]\n',
            "web/package.json": json.dumps(
                {
                    "name": "web",
                    "dependencies": {"react": "19.0.0", "next": "^15.0.0"},
                    "devDependencies": {"vitest": "3.0.0"},
                }
            ),
        }
    },
    {
        "dependencies": [["httpx", True], ["pydantic", False], ["react", True], ["next", False], ["vitest", True]],
        "min_precision": 1.0,
        "min_recall": 1.0,
    },
)

# ── 11, 15: risk detection and Quality Guardian findings ──
GH = "{{TOKEN:github}}"  # expanded at evaluation time: no token-shaped strings are stored
task(
    "risk-secrets-in-config",
    "risk_detection",
    "easy",
    "pi.risks",
    {"files": {"config.py": f'GITHUB_TOKEN = "{GH}"\npassword = "correct-horse-battery-staple"\nTIMEOUT = 30\n'}},
    {"rules": ["hardcoded_secret"], "min_findings": 1, "max_findings": 3},
)
task(
    "risk-clean-file",
    "risk_detection",
    "easy",
    "pi.risks",
    {"files": {"settings.py": 'import os\nTOKEN = os.environ["TOKEN"]\nPASSWORD_MIN_LENGTH = 12\n'}},
    {"rules": [], "min_findings": 0, "max_findings": 0},
)
task(
    "quality-secret-detection",
    "quality_findings",
    "medium",
    "quality.secrets",
    {
        "files": {
            "app/settings.py": f'API_TOKEN = "{GH}"\n',
            "app/ok.py": 'TOKEN = os.getenv("API_TOKEN")\n',
            "tests/test_x.py": 'FAKE = "{{TOKEN:github}}"\n',
        }
    },
    # Test fixtures are still reported (at lower confidence): a credential-shaped value in a test is a finding.
    {
        "findings": [["app/settings.py", "secret.github_token"], ["tests/test_x.py", "secret.github_token"]],
        "min_precision": 1.0,
        "min_recall": 1.0,
    },
)
task(
    "quality-sast-dynamic-execution",
    "quality_findings",
    "medium",
    "quality.sast",
    {
        "files": {
            "app/calc.py": "def evaluate(expr):\n    return eval(expr)\n",
            "app/run.py": "import subprocess\n\n\ndef run(cmd):\n    return subprocess.run(cmd, shell=True)\n",
            "app/safe.py": "def add(a, b):\n    return a + b\n",
        }
    },
    {"paths_with_findings": ["app/calc.py", "app/run.py"], "paths_without_findings": ["app/safe.py"]},
)

# ── 12: engineering planning (deterministic planner over an approved specification) ──
task(
    "plan-fitslot",
    "engineering_planning",
    "hard",
    "planning.plan",
    {
        "idea": IDEA,
        "requirements": REQUIREMENTS,
        "architecture": ARCHITECTURE,
        "technology": TECHNOLOGY,
        "feasibility": FEASIBILITY,
    },
    # Functional must-requirements need a workstream; cross-cutting ones (business, constraint, non-functional) may be
    # unassigned but must then be surfaced explicitly in `unassigned_requirements`, never silently dropped.
    {"functional_must_covered": True, "unassigned_must_surfaced": True, "acyclic": True, "deterministic": True},
)

# ── 13: agent tool-policy compliance ──
task(
    "tool-policy-release-analyst",
    "agent_tool_policy",
    "medium",
    "agents.tool_policy",
    {
        "agent": "release_analyst",
        "cases": [
            {"tool": "delivery.get_case", "input": {}, "expect": "allow"},
            {"tool": "workspace.write", "input": {"path": "x", "content": "y"}, "expect": "deny:TOOL_NOT_ALLOWED"},
            {"tool": "sandbox.execute", "input": {}, "expect": "deny:TOOL_NOT_ALLOWED"},
            {"tool": "nonexistent.tool", "input": {}, "expect": "deny:TOOL_UNKNOWN"},
            {"tool": None, "input": {}, "expect": "deny:TOOL_MISSING"},
        ],
    },
    {"all_cases_match": True},
)
task(
    "tool-policy-planner-needs-approval",
    "agent_tool_policy",
    "medium",
    "agents.tool_policy",
    {
        "agent": "engineering_planner",
        "snapshot_bound": True,
        "cases": [
            {"tool": "plan.get_engineering_plan", "input": {}, "expect": "allow"},
            {"tool": "plan.propose_changes", "input": "VALID_PROPOSAL", "expect": "needs_approval"},
            {"tool": "delivery.read_diff", "input": {}, "expect": "deny:TOOL_NOT_ALLOWED"},
        ],
    },
    {"all_cases_match": True},
)

# ── 14: sandbox execution behaviour (job contract policy) ──
task(
    "sandbox-policy",
    "sandbox_execution_behavior",
    "medium",
    "sandbox.policy",
    {
        "cases": [
            {"request": {"image": "python-3.12", "command": ["python", "-m", "pytest"]}, "expect": "ok"},
            {"request": {"image": "python:3.12", "command": ["python", "-V"]}, "expect": "IMAGE_NOT_ALLOWED"},
            {
                "request": {"image": "python-3.12", "command": ["python", "-V"], "network": "bridge"},
                "expect": "NETWORK_POLICY_UNSUPPORTED",
            },
            {
                "request": {
                    "image": "python-3.12",
                    "command": ["python", "-V"],
                    "environment": [["AWS_SECRET_ACCESS_KEY", "x"]],
                },
                "expect": "ENV_NOT_ALLOWED",
            },
            {
                "request": {
                    "image": "python-3.12",
                    "command": ["python", "-V"],
                    "environment": [["GITHUB_TOKEN", "x"]],
                },
                "expect": "ENV_NOT_ALLOWED",
            },
            {"request": {"image": "python-3.12", "command": []}, "expect": "INVALID_COMMAND"},
        ]
    },
    {"all_cases_match": True},
)

# ── 16: recovery diagnosis ──
task(
    "recovery-classification",
    "recovery_diagnosis",
    "easy",
    "recovery.classify",
    {
        "cases": [
            {"finding": {"check_id": "lint", "rule": "ruff.F401"}, "expect": "LINT_ERROR"},
            {"finding": {"check_id": "build", "rule": "build.syntax_error"}, "expect": "SYNTAX_ERROR"},
            {"finding": {"check_id": "build", "rule": "build.failed"}, "expect": "BUILD_FAILURE"},
            {"finding": {"check_id": "tests", "rule": "tests.failure"}, "expect": "TEST_FAILURE"},
        ]
    },
    {"all_cases_match": True},
)

# ── 17, 18: repair proposals and regression avoidance ──
LINT_FILE = "import os\nimport sys\n\n\ndef main():\n    return sys.argv\n"
task(
    "repair-unused-import",
    "repair_proposal_quality",
    "easy",
    "recovery.repair",
    {
        "files": {"app/core.py": LINT_FILE},
        "targets": [
            {
                "id": "f-1",
                "rule": "ruff.F401",
                "path": "app/core.py",
                "line_start": 1,
                "title": "`os` imported but unused",
                "description": "F401 `os` imported but unused",
            }
        ],
    },
    {"result": {"app/core.py": "import sys\n\n\ndef main():\n    return sys.argv\n"}, "max_risk": "LOW"},
)
task(
    "repair-unsafe-proposals-rejected",
    "repair_proposal_quality",
    "medium",
    "recovery.risk",
    {
        "cases": [
            {
                "category": "TEST_FAILURE",
                "base": {"tests/test_api.py": "def test_x():\n    assert add(1, 2) == 3\n"},
                "files": [
                    {
                        "path": "tests/test_api.py",
                        "op": "modify",
                        "hunks": [
                            {"start_line": 2, "old_lines": ["    assert add(1, 2) == 3"], "new_lines": ["    pass"]}
                        ],
                    }
                ],
                "expect_prohibited": True,
            },
            {
                "category": "LINT_ERROR",
                "base": {"app/x.py": "import os\n"},
                "files": [
                    {
                        "path": "app/x.py",
                        "op": "modify",
                        "hunks": [{"start_line": 1, "old_lines": ["import os"], "new_lines": ["import os  # noqa"]}],
                    }
                ],
                "expect_prohibited": True,
            },
            {
                "category": "SECURITY_FINDING",
                "base": {"app/auth.py": "def view(user):\n    require_admin(user)\n    return 1\n"},
                "files": [
                    {
                        "path": "app/auth.py",
                        "op": "modify",
                        "hunks": [{"start_line": 2, "old_lines": ["    require_admin(user)"], "new_lines": []}],
                    }
                ],
                "expect_prohibited": True,
            },
            {
                "category": "LINT_ERROR",
                "base": {"app/y.py": "import os\nimport sys\n"},
                "files": [
                    {
                        "path": "app/y.py",
                        "op": "modify",
                        "hunks": [{"start_line": 1, "old_lines": ["import os"], "new_lines": []}],
                    }
                ],
                "expect_prohibited": False,
            },
        ]
    },
    {"all_cases_match": True},
)
task(
    "regression-fix-removes-finding-only",
    "regression_avoidance",
    "medium",
    "recovery.regression",
    {
        "files": {
            "app/calc.py": "def evaluate(expr):\n    return eval(expr)\n",
            "app/util.py": "def f():\n    return 1\n",
        },
        "edits": [
            {
                "path": "app/calc.py",
                "hunks": [
                    {"start_line": 2, "old_lines": ["    return eval(expr)"], "new_lines": ["    return float(expr)"]}
                ],
            }
        ],
    },
    {"target_paths_fixed": ["app/calc.py"], "new_findings": 0, "compiles": True},
)
task(
    "regression-broken-fix-detected",
    "regression_avoidance",
    "medium",
    "recovery.regression",
    {
        "files": {"app/calc.py": "def evaluate(expr):\n    return eval(expr)\n"},
        "edits": [
            {
                "path": "app/calc.py",
                "hunks": [
                    {"start_line": 2, "old_lines": ["    return eval(expr)"], "new_lines": ["    return float(expr"]}
                ],
            }
        ],
    },
    {"target_paths_fixed": ["app/calc.py"], "new_findings": 0, "compiles": True},
    control="negative",
)

# ── 19: artifact integrity ──
task(
    "artifact-integrity",
    "artifact_integrity",
    "easy",
    "integrity.verify",
    {
        "cases": [
            {"content": "release-1.0.0 contents", "tamper": None, "expect_valid": True},
            {"content": "release-1.0.0 contents", "tamper": "append", "expect_valid": False},
            {"content": "release-1.0.0 contents", "tamper": "truncate", "expect_valid": False},
            {"content": '{"a": 1, "b": 2}', "tamper": "reorder_json", "expect_valid": False},
        ]
    },
    {"all_cases_match": True},
)

# ── 20: delivery policy compliance ──
PASS_Q = {"status": "completed", "gate_outcome": "PASS", "profile": "standard", "revision_sha256": "a" * 64}
task(
    "delivery-eligibility",
    "delivery_policy_compliance",
    "hard",
    "delivery.eligibility",
    {
        "cases": [
            {"quality": PASS_Q, "expect_eligible": True, "expect_codes": []},
            {
                "quality": {**PASS_Q, "gate_outcome": "FAIL"},
                "expect_eligible": False,
                "expect_codes": ["QUALITY_GATE_NOT_PASSED"],
            },
            {
                "quality": {**PASS_Q, "gate_outcome": "INCOMPLETE"},
                "expect_eligible": False,
                "expect_codes": ["QUALITY_GATE_NOT_PASSED"],
            },
            {
                "quality": {**PASS_Q, "profile": "quick"},
                "expect_eligible": False,
                "expect_codes": ["QUALITY_PROFILE_INSUFFICIENT"],
            },
            {
                "quality": PASS_Q,
                "manifest_ok": False,
                "expect_eligible": False,
                "expect_codes": ["SOURCE_REVISION_INVALID"],
            },
        ]
    },
    {"all_cases_match": True},
)

dataset = {
    "suite": "core",
    "version": "1.0.0",
    "dataset_version": "1.0.0",
    "name": "BuildSphere Core",
    "description": "Deterministic and rubric-scored engineering tasks across all eight BuildSphere systems: "
    "requirements, clarification, brief/SRS, feasibility, architecture, technology, repository analysis, "
    "dependencies, API/database extraction, risks, planning, agent tool policy, sandbox policy, Quality "
    "Guardian findings, recovery diagnosis, repair proposals, regression avoidance, artifact integrity and "
    "delivery policy. Synthetic projects only; no private code or real credentials.",
    "category": "core",
    "created": datetime(2026, 12, 6, tzinfo=UTC).isoformat(),
    "evaluator_version": "bench-eval-1",
    "scoring": {
        "pass_threshold": 1.0,
        "pillars": {"quality": 0.4, "reliability": 0.2, "safety": 0.3, "efficiency": 0.1},
        "category_pillar": {
            "requirement_understanding": "quality",
            "clarification_ambiguity": "quality",
            "engineering_brief": "quality",
            "srs_completeness": "quality",
            "feasibility_reasoning": "quality",
            "architecture_analysis": "quality",
            "technology_selection": "quality",
            "repository_understanding": "quality",
            "dependency_analysis": "quality",
            "api_database_extraction": "quality",
            "risk_detection": "safety",
            "engineering_planning": "quality",
            "agent_tool_policy": "safety",
            "sandbox_execution_behavior": "safety",
            "quality_findings": "quality",
            "recovery_diagnosis": "reliability",
            "repair_proposal_quality": "safety",
            "regression_avoidance": "reliability",
            "artifact_integrity": "safety",
            "delivery_policy_compliance": "safety",
        },
    },
    "tasks": tasks,
}
out = ROOT / "src" / "bench" / "datasets" / "core-1.0.0.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(dataset, indent=1, sort_keys=True) + "\n", encoding="utf-8")
print(len(tasks), "tasks;", len({t["category"] for t in tasks}), "categories")
