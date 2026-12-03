"""
Deterministic Intelligence test data: one realistic project ("FitSlot", a gym
class-booking app) with valid model outputs for every task, plus a scripted
LLM double. No live provider is ever called.
"""

import copy
import json
import re
from collections.abc import Callable

from src.llm import LLMClient

IDEA = {
    "title": "FitSlot",
    "description": "A web app where gym members book classes and pay monthly memberships online. "
    "Trainers manage class schedules and see who is attending.",
    "target_users": ["gym members", "trainers"],
    "desired_features": ["class booking", "monthly membership payments", "trainer schedule management"],
    "constraints": ["Must launch on a small budget"],
}

REQUIREMENTS = {
    "summary": "Online class booking and membership payments for a gym, with trainer schedule management.",
    "user_roles": [
        {
            "id": "ROLE-01",
            "name": "Member",
            "description": "Books classes and pays membership.",
            "origin": "explicit",
            "source_excerpt": "gym members book classes",
        },
        {
            "id": "ROLE-02",
            "name": "Trainer",
            "description": "Manages class schedules.",
            "origin": "explicit",
            "source_excerpt": "Trainers manage class schedules",
        },
    ],
    "features": [
        {
            "id": "FEAT-001",
            "name": "Class booking",
            "description": "Members reserve spots in classes.",
            "category": "core",
            "origin": "explicit",
            "source_excerpt": "class booking",
            "requirement_ids": ["FR-001"],
        },
        {
            "id": "FEAT-002",
            "name": "Membership billing",
            "description": "Monthly membership payments.",
            "category": "core",
            "origin": "explicit",
            "source_excerpt": "monthly membership payments",
            "requirement_ids": ["FR-002"],
        },
        {
            "id": "FEAT-003",
            "name": "Schedule management",
            "description": "Trainers create and edit classes.",
            "category": "supporting",
            "origin": "explicit",
            "source_excerpt": "trainer schedule management",
            "requirement_ids": ["FR-003"],
        },
    ],
    "requirements": [
        {
            "id": "FR-001",
            "type": "functional",
            "title": "Book a class",
            "priority": "must",
            "origin": "explicit",
            "description": "A member can reserve a spot in a scheduled class with free capacity.",
            "source_excerpt": "gym members book classes",
            "confidence": 0.95,
            "acceptance_criteria": [
                "Booking fails when the class is full",
                "The member sees the booking in their list",
            ],
        },
        {
            "id": "FR-002",
            "type": "functional",
            "title": "Pay membership",
            "priority": "must",
            "origin": "explicit",
            "description": "A member can pay a monthly membership online.",
            "source_excerpt": "pay monthly memberships online",
            "confidence": 0.9,
            "acceptance_criteria": ["A successful payment activates the membership for one month"],
        },
        {
            "id": "FR-003",
            "type": "functional",
            "title": "Manage schedule",
            "priority": "must",
            "origin": "explicit",
            "description": "A trainer can create, edit and cancel classes and view attendees.",
            "source_excerpt": "Trainers manage class schedules",
            "confidence": 0.9,
            "acceptance_criteria": ["Cancelling a class notifies booked members"],
        },
        {
            "id": "NFR-001",
            "type": "non_functional",
            "category": "security",
            "title": "Protect payment data",
            "priority": "must",
            "origin": "inferred",
            "confidence": 0.8,
            "description": "Card data is never stored by the application; a PCI-compliant provider handles it.",
            "rationale": "Online payments imply card handling obligations.",
            "acceptance_criteria": ["No card numbers are persisted"],
        },
        {
            "id": "NFR-002",
            "type": "non_functional",
            "category": "performance",
            "title": "Responsive booking",
            "priority": "should",
            "origin": "recommendation",
            "confidence": 0.6,
            "description": "Booking requests complete within two seconds under normal load.",
            "rationale": "Booking is the primary interaction.",
        },
        {
            "id": "BR-001",
            "type": "business_rule",
            "title": "Active membership required",
            "priority": "must",
            "origin": "inferred",
            "confidence": 0.7,
            "rationale": "Paid memberships gate access to classes.",
            "description": "Only members with an active membership can book classes.",
        },
        {
            "id": "CON-001",
            "type": "constraint",
            "title": "Small budget",
            "priority": "must",
            "origin": "explicit",
            "source_excerpt": "small budget",
            "confidence": 0.9,
            "description": "Infrastructure and services must fit a small budget.",
        },
    ],
    "user_stories": [
        {
            "id": "US-001",
            "role_id": "ROLE-01",
            "goal": "book a class",
            "benefit": "I can attend it",
            "priority": "must",
            "origin": "explicit",
            "source_excerpt": "gym members book classes",
            "requirement_ids": ["FR-001"],
            "acceptance_criteria": ["I receive a confirmation"],
        },
        {
            "id": "US-002",
            "role_id": "ROLE-02",
            "goal": "cancel a class",
            "benefit": "members are informed",
            "priority": "should",
            "origin": "explicit",
            "source_excerpt": "Trainers manage class schedules",
            "requirement_ids": ["FR-003"],
        },
    ],
    "assumptions": [
        {
            "id": "ASM-001",
            "statement": "A third-party payment provider will process payments.",
            "rationale": "Reduces compliance scope.",
            "related_requirement_ids": ["FR-002", "NFR-001"],
        },
    ],
    "dependencies": [
        {
            "id": "DEP-001",
            "name": "Payment provider",
            "description": "Processes recurring card payments.",
            "kind": "external_service",
        },
    ],
    "risks": [
        {
            "id": "RISK-001",
            "description": "Payment failures leave memberships in an inconsistent state.",
            "likelihood": "medium",
            "impact": "high",
            "mitigation": "Use provider webhooks and reconciliation.",
            "related_requirement_ids": ["FR-002"],
        },
    ],
}

CLARIFICATIONS = {
    "questions": [
        {
            "category": "scope",
            "question": "Can members cancel a booking, and until when?",
            "reason": "Cancellation rules affect capacity and the business rules.",
            "priority": "medium",
            "blocks_architecture": False,
            "related_requirement_ids": ["FR-001"],
        },
    ]
}

SRS = {
    "project_overview": "FitSlot lets gym members book classes and pay memberships online.",
    "problem_statement": "Bookings and payments are handled manually, causing overbooking and missed payments.",
    "objectives": ["Online class booking", "Automated monthly billing"],
    "scope": {
        "in_scope": ["Class booking", "Membership payments", "Trainer schedules"],
        "out_of_scope": ["Native mobile apps"],
    },
    "stakeholders": [{"name": "Gym owner", "interest": "Revenue and utilization", "role_ids": []}],
    "use_cases": [
        {
            "id": "UC-001",
            "name": "Book a class",
            "actor_role_id": "ROLE-01",
            "preconditions": ["Active membership"],
            "main_flow": ["Member selects a class", "System checks capacity", "System confirms booking"],
            "requirement_ids": ["FR-001", "BR-001"],
        },
    ],
    "data_requirements": [
        {
            "entity": "Booking",
            "description": "A member's reservation in a class.",
            "sensitivity": "internal",
            "key_attributes": ["member_id", "class_id", "status"],
            "requirement_ids": ["FR-001"],
        },
    ],
    "api_requirements": [
        {
            "name": "Bookings API",
            "description": "Create and cancel bookings.",
            "consumers": ["Web app"],
            "requirement_ids": ["FR-001"],
        }
    ],
    "integration_requirements": [
        {"system": "Payment provider", "purpose": "Recurring billing", "requirement_ids": ["FR-002"]}
    ],
}

_DIMENSIONS = ["technical", "operational", "cost", "time_complexity", "infrastructure", "integration", "security"]
FEASIBILITY = {
    "overall_assessment": "feasible_with_risks",
    "summary": "Standard web application; the main risk is payment integration.",
    "complexity": "medium",
    "dimensions": [
        {
            "dimension": d,
            "assessment": "feasible" if d != "integration" else "feasible_with_risks",
            "rationale": f"Assessment of {d} based on the stated requirements.",
            "basis": "evidence" if d == "technical" else "estimate",
            "related_requirement_ids": ["FR-002"] if d == "integration" else [],
        }
        for d in _DIMENSIONS
    ],
    "effort_estimate": {
        "range": "2-4 developer-months",
        "confidence": "low",
        "assumptions": ["One small team", "Hosted payment provider"],
    },
    "cost_considerations": ["Payment provider fees per transaction"],
    "infrastructure_requirements": ["Managed database", "HTTPS hosting"],
    "key_risks": [
        {
            "description": "Webhook handling errors",
            "likelihood": "medium",
            "impact": "high",
            "mitigation": "Idempotent webhook processing",
            "related_requirement_ids": ["FR-002"],
        }
    ],
    "dependencies": ["Payment provider account"],
    "implementation_challenges": ["Subscription lifecycle edge cases"],
}

_CATEGORIES = [
    "frontend",
    "backend",
    "database",
    "authentication",
    "storage",
    "ai_llm",
    "background_jobs",
    "hosting",
    "monitoring",
    "testing",
]
TECHNOLOGY = {
    "summary": "A small, conventional stack that fits the budget constraint.",
    "recommendations": [
        {
            "category": c,
            "applicability": "not_needed" if c == "ai_llm" else "recommended",
            "technology": "None" if c == "ai_llm" else f"Option for {c}",
            "rationale": f"Chosen for {c} because of the requirements and budget.",
            "advantages": ["Simple"],
            "trade_offs": [] if c == "ai_llm" else ["Less flexible at large scale"],
            "alternatives": [{"technology": "Alternative", "reason_not_selected": "Higher cost"}],
            "requirement_ids": ["CON-001"] if c != "ai_llm" else [],
        }
        for c in _CATEGORIES
    ],
    "considered_constraints": ["Small budget"],
    "preference_notes": [],
}

ARCHITECTURE = {
    "overview": "A modular monolith with a web frontend and a managed database.",
    "style": "modular_monolith",
    "components": [
        {
            "id": "CMP-01",
            "name": "Web app",
            "kind": "frontend",
            "responsibility": "Member and trainer UI.",
            "technologies": ["Web"],
            "requirement_ids": ["FR-001", "FR-003"],
            "depends_on": ["CMP-02"],
        },
        {
            "id": "CMP-02",
            "name": "API",
            "kind": "backend_service",
            "responsibility": "Bookings, schedules, billing.",
            "requirement_ids": ["FR-001", "FR-002", "FR-003"],
            "depends_on": ["CMP-03", "CMP-04"],
        },
        {"id": "CMP-03", "name": "Database", "kind": "database", "responsibility": "Persistent state."},
        {
            "id": "CMP-04",
            "name": "Payment provider",
            "kind": "external_service",
            "responsibility": "Recurring payments.",
            "requirement_ids": ["FR-002"],
        },
    ],
    "data_flows": [
        {
            "id": "FLOW-01",
            "source": "CMP-01",
            "target": "CMP-02",
            "description": "UI calls the API",
            "data": "booking requests",
            "protocol": "HTTPS",
        },
        {
            "id": "FLOW-02",
            "source": "CMP-02",
            "target": "CMP-04",
            "description": "Create subscriptions",
            "data": "payment intents",
        },
    ],
    "external_integrations": [
        {"name": "Payment provider", "purpose": "Billing", "component_id": "CMP-04", "requirement_ids": ["FR-002"]}
    ],
    "data_model": [
        {
            "entity": "Booking",
            "description": "Reservation",
            "key_fields": ["id", "member_id"],
            "relationships": ["Booking belongs to Class"],
        }
    ],
    "api_boundaries": [
        {
            "name": "Public API",
            "owner_component_id": "CMP-02",
            "style": "rest",
            "description": "JSON over HTTPS",
            "consumers": ["Web app"],
        }
    ],
    "authn_authz": ["Members and trainers authenticate; trainers have elevated permissions."],
    "security_boundaries": [
        {"name": "Payment boundary", "description": "Card data stays with the provider.", "component_ids": ["CMP-04"]}
    ],
    "deployment": {
        "summary": "Single region managed hosting.",
        "environments": ["staging", "production"],
        "topology": "Web app and API on a managed platform; managed database.",
    },
    "decisions": [
        {
            "id": "DEC-01",
            "title": "Modular monolith",
            "decision": "Start with one deployable.",
            "rationale": "Small team and budget.",
            "alternatives": ["Microservices"],
            "consequences": ["Simpler operations"],
        }
    ],
}

OUTPUTS = {
    "requirements": REQUIREMENTS,
    "clarifications": CLARIFICATIONS,
    "srs": SRS,
    "feasibility": FEASIBILITY,
    "technology": TECHNOLOGY,
    "architecture": ARCHITECTURE,
}


def output(task: str) -> dict:
    return copy.deepcopy(OUTPUTS[task])


Script = str | dict | Exception | Callable[[str], str | dict]


class ScriptedLLM(LLMClient):
    """
    Answers by the 'TASK: <name>' marker in the prompt. Each task maps to a
    list consumed in order (the last entry repeats); entries may be dicts
    (serialized), raw strings, exceptions (raised) or callables(prompt).
    Defaults to the valid fixture output for every task.
    """

    provider_name = "fake"
    model_name = "fake-model-1"

    def __init__(self, scripts: dict[str, list[Script]] = None):
        self.scripts = {k: list(v) for k, v in (scripts or {}).items()}
        self.prompts: list[str] = []
        self.tasks: list[str] = []

    def generate(self, prompt: str) -> str:
        match = re.search(r"TASK: (\w+)", prompt)
        assert match, "prompt has no TASK marker"
        task = match.group(1)
        self.prompts.append(prompt)
        self.tasks.append(task)
        queue = self.scripts.get(task) or [output(task)]
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        if callable(item):
            item = item(prompt)
        return item if isinstance(item, str) else json.dumps(item)
