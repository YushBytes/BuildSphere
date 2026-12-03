"""
Deterministic ambiguity detection.

These rules catch common, architecture-relevant gaps without an LLM, so the
most important clarifications are asked reliably and are testable. The LLM
then adds project-specific questions (conflicts, domain gaps). Rules fire
only when the input gives no signal at all on the topic, to avoid asking
about things the user already covered.
"""

import re
from collections.abc import Callable

from .contracts.v1 import ClarificationSuggestion, IdeaInput, RequirementSet


def _idea_text(idea: IdeaInput, extra: list[str]) -> str:
    fields = [idea.title, idea.description, idea.problem_statement or "", idea.budget or "", idea.timeline or ""]
    fields += idea.target_users + idea.business_goals + idea.desired_features + idea.constraints
    fields += idea.preferred_technologies + extra
    return " \n".join(fields).lower()


def _mentions(text: str, words: tuple[str, ...]) -> bool:
    return any(re.search(rf"\b{re.escape(w)}", text) for w in words)


AUTH_WORDS = (
    "login",
    "log in",
    "sign in",
    "sign-in",
    "signin",
    "sign up",
    "signup",
    "auth",
    "account",
    "password",
    "sso",
    "oauth",
    "single sign",
    "magic link",
    "passwordless",
)
PAYMENT_WORDS = (
    "pay",
    "payment",
    "billing",
    "checkout",
    "subscription",
    "purchase",
    "invoice",
    "price",
    "pricing",
    "sell",
    "fee",
    "monetiz",
)
PAYMENT_DETAIL_WORDS = (
    "stripe",
    "paypal",
    "razorpay",
    "braintree",
    "adyen",
    "square",
    "one-time",
    "one time",
    "recurring",
    "monthly plan",
    "annual plan",
    "commission",
    "freemium",
    "per seat",
)
PERSONAL_DATA_WORDS = (
    "email",
    "profile",
    "personal",
    "health",
    "medical",
    "patient",
    "address",
    "phone",
    "customer data",
    "user data",
    "location",
    "payment details",
    "date of birth",
)
RETENTION_WORDS = (
    "retention",
    "retain",
    "delete",
    "deletion",
    "gdpr",
    "ccpa",
    "hipaa",
    "data policy",
    "anonymi",
    "archive",
)
DEPLOYMENT_WORDS = (
    "aws",
    "azure",
    "gcp",
    "google cloud",
    "cloud",
    "on-prem",
    "on prem",
    "self-host",
    "self host",
    "vercel",
    "netlify",
    "heroku",
    "render",
    "kubernetes",
    "docker",
    "deploy",
    "hosting",
    "hosted",
    "server",
)
SCALE_WORDS = (
    "concurrent",
    "scale",
    "scalab",
    "traffic",
    "requests per",
    "thousand",
    "million",
    "daily active",
    "monthly active",
    "peak",
)
_SCALE_NUMBER = re.compile(r"\b\d[\d,.]*\s*(k|m)?\s*(users|customers|members|requests|visitors|orders)\b")


Rule = Callable[[IdeaInput, RequirementSet, str], list[ClarificationSuggestion]]


def _target_users(idea: IdeaInput, rs: RequirementSet, text: str) -> list[ClarificationSuggestion]:
    if idea.target_users or any(r.origin == "explicit" for r in rs.user_roles):
        return []
    return [
        ClarificationSuggestion(
            category="target_users",
            priority="high",
            blocks_architecture=False,
            question="Who are the primary users of this product, and are there distinct user types (for example "
            "customers, staff, administrators) with different permissions?",
            reason="No target users were specified; user roles drive functional scope, permissions and UX.",
        )
    ]


def _authentication(idea: IdeaInput, rs: RequirementSet, text: str) -> list[ClarificationSuggestion]:
    if _mentions(text, AUTH_WORDS):
        return []
    return [
        ClarificationSuggestion(
            category="authentication",
            priority="medium",
            blocks_architecture=True,
            question="Do users need accounts? If so, how should they sign in (email and password, social login, "
            "single sign-on, or no login)?",
            reason="Authentication was not mentioned; it determines identity storage, security boundaries and "
            "third-party integrations.",
        )
    ]


def _payments(idea: IdeaInput, rs: RequirementSet, text: str) -> list[ClarificationSuggestion]:
    if not _mentions(text, PAYMENT_WORDS) or _mentions(text, PAYMENT_DETAIL_WORDS):
        return []
    related = [r.id for r in rs.requirements if _mentions(f"{r.title} {r.description}".lower(), PAYMENT_WORDS)][:10]
    return [
        ClarificationSuggestion(
            category="payments",
            priority="high",
            blocks_architecture=True,
            related_requirement_ids=related,
            question="What payment model is intended (one-time purchases, recurring subscriptions, marketplace "
            "commissions) and is there a preferred payment provider?",
            reason="Payments are mentioned but the model and provider are unspecified; this affects compliance "
            "scope, data handling and integrations.",
        )
    ]


def _data_retention(idea: IdeaInput, rs: RequirementSet, text: str) -> list[ClarificationSuggestion]:
    if not _mentions(text, PERSONAL_DATA_WORDS) or _mentions(text, RETENTION_WORDS):
        return []
    return [
        ClarificationSuggestion(
            category="data_retention",
            priority="medium",
            blocks_architecture=False,
            question="How long should personal data be retained, can users delete their data, and do any "
            "regulations (for example GDPR) apply?",
            reason="The product handles personal data but no retention or deletion requirements were given.",
        )
    ]


def _deployment(idea: IdeaInput, rs: RequirementSet, text: str) -> list[ClarificationSuggestion]:
    if _mentions(text, DEPLOYMENT_WORDS):
        return []
    return [
        ClarificationSuggestion(
            category="deployment",
            priority="medium",
            blocks_architecture=True,
            question="Where should the product run (a specific cloud provider, a managed platform, or on-premises), "
            "and are there hosting constraints?",
            reason="No deployment target was specified; it shapes infrastructure, cost and operational choices.",
        )
    ]


def _scale(idea: IdeaInput, rs: RequirementSet, text: str) -> list[ClarificationSuggestion]:
    if _mentions(text, SCALE_WORDS) or _SCALE_NUMBER.search(text):
        return []
    return [
        ClarificationSuggestion(
            category="scale",
            priority="low",
            blocks_architecture=False,
            question="Roughly how many users or transactions do you expect at launch and after a year?",
            reason="Expected scale is unknown; it informs performance requirements and infrastructure sizing.",
        )
    ]


RULES: tuple[Rule, ...] = (_target_users, _authentication, _payments, _data_retention, _deployment, _scale)


def detect(idea: IdeaInput, rs: RequirementSet, answered_texts: list[str]) -> list[ClarificationSuggestion]:
    """Runs every rule. Answers to earlier clarifications count as input, so answered topics don't re-fire."""
    text = _idea_text(idea, answered_texts)
    found: list[ClarificationSuggestion] = []
    for rule in RULES:
        found.extend(rule(idea, rs, text))
    return found
