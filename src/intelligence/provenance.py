"""
Deterministic provenance verification for "explicit" (user-stated) claims.

An item the model labels origin="explicit" keeps that label only if BOTH hold:

1. **Verbatim quote of user-authored text.** Its `source_excerpt`, after
   normalization (case, punctuation, whitespace), occurs inside a single
   user-authored value: an idea field, a list item, a clarification answer,
   or a recorded dismissal assumption. JSON keys, nulls and text that spans
   two fields never match, and the excerpt must contain at least
   MIN_CONTENT_WORDS content words (not stopwords), so "description",
   "null" or "the" cannot pass.
2. **Lexical support.** The excerpt shares at least one content word (after
   light stemming) with the item's own text.

This is lexical evidence, NOT semantic entailment: a real quote that
shares a word with a requirement can still be misread by the model. Items
that pass are marked `quote_verified`; items that fail are relabeled
"inferred" with a rationale and marked `quote_unsupported`, and a warning
is stored with the artifact. Whatever the model put in `provenance_check`
is always overwritten.
"""

import re
from collections.abc import Iterable

from .contracts.v1 import ClarificationRecord, IdeaInput, RequirementSet

MIN_CONTENT_WORDS = 2

_STOPWORDS = frozenset(
    "a an and are as at be been but by can could do does for from has have how i in into is it its may might "
    "must my no not of on or our should so than that the their them then there these they this to too us was "
    "we were what when where which while who will with would you your".split()
)
_NON_WORD = re.compile(r"[^a-z0-9]+")


def normalize(text: str) -> str:
    return " ".join(_NON_WORD.sub(" ", text.lower()).split())


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def content_words(text: str) -> set[str]:
    return {_stem(w) for w in normalize(text).split() if len(w) >= 3 and w not in _STOPWORDS}


def user_corpus(idea: IdeaInput, records: Iterable[ClarificationRecord]) -> list[str]:
    """Every user-authored value, normalized individually (so a quote cannot span two fields)."""
    values: list[str] = [idea.title, idea.description]
    values += [v for v in (idea.problem_statement, idea.budget, idea.timeline) if v]
    values += idea.target_users + idea.business_goals + idea.desired_features + idea.constraints
    values += idea.preferred_technologies
    for record in records:
        values += [v for v in (record.answer, record.assumption) if v]
    return [normalize(v) for v in values if v and v.strip()]


def check_quote(excerpt: str | None, item_text: str, corpus: list[str]) -> tuple[bool, str]:
    """Returns (verified, reason)."""
    if not excerpt:
        return False, "no source excerpt was provided"
    quote = normalize(excerpt)
    words = content_words(excerpt)
    if len(words) < MIN_CONTENT_WORDS:
        return False, f"the excerpt has fewer than {MIN_CONTENT_WORDS} content words"
    if not any(quote in value for value in corpus):
        return False, "the excerpt is not a verbatim quote of the user's input"
    if not words & content_words(item_text):
        return False, "the excerpt shares no content words with the item"
    return True, "verified"


def verify_requirement_set(
    rs: RequirementSet, idea: IdeaInput, records: Iterable[ClarificationRecord]
) -> tuple[RequirementSet, list[str]]:
    """Applies the rules above to requirements, roles, features and user stories."""
    corpus = user_corpus(idea, records)
    warnings: list[str] = []

    def apply(item, text: str, has_rationale: bool):
        if item.origin != "explicit":
            return item.model_copy(update={"provenance_check": "not_applicable"})
        ok, reason = check_quote(item.source_excerpt, text, corpus)
        if ok:
            return item.model_copy(update={"provenance_check": "quote_verified"})
        warnings.append(f"{item.id}: relabeled inferred ({reason})")
        update = {"origin": "inferred", "provenance_check": "quote_unsupported"}
        if has_rationale and not getattr(item, "rationale", None):
            update["rationale"] = f"Relabeled as inferred: {reason}."
        return item.model_copy(update=update)

    data = rs.model_dump()
    data["requirements"] = [
        apply(r, f"{r.title} {r.description}", has_rationale=True).model_dump() for r in rs.requirements
    ]
    data["user_roles"] = [apply(r, f"{r.name} {r.description}", False).model_dump() for r in rs.user_roles]
    data["features"] = [apply(f, f"{f.name} {f.description}", False).model_dump() for f in rs.features]
    data["user_stories"] = [apply(s, f"{s.goal} {s.benefit}", False).model_dump() for s in rs.user_stories]
    return RequirementSet.model_validate(data), warnings


def mark_user_asserted(rs: RequirementSet) -> RequirementSet:
    """A user-saved set: explicit items are the user's own assertion; nothing is verified against a quote."""

    def mark(item):
        return item.model_copy(
            update={"provenance_check": "user_asserted" if item.origin == "explicit" else "not_applicable"}
        )

    data = rs.model_dump()
    for key, items in (
        ("requirements", rs.requirements),
        ("user_roles", rs.user_roles),
        ("features", rs.features),
        ("user_stories", rs.user_stories),
    ):
        data[key] = [mark(i).model_dump() for i in items]
    return RequirementSet.model_validate(data)
