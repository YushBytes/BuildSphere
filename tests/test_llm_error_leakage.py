"""
Raw LLM output must never appear in exception messages: those messages are
persisted (job.error / Boom stage.error) and returned by the platform API.
"""
import pytest

from src.figma_classifier.classifier import classify_tag
from src.intent_parser.parser import parse_intent

MARKER = "SENSITIVE_MODEL_OUTPUT_7f3a"


def test_parse_intent_non_json_error_does_not_echo_model_output(llm_factory):
    llm = llm_factory(responses=[f"Sorry, I cannot help. {MARKER}"])
    with pytest.raises(ValueError) as exc:
        parse_intent("a gym", llm_client=llm)
    assert MARKER not in str(exc.value)
    assert "non-JSON" in str(exc.value)


def test_parse_intent_validation_error_names_fields_not_values(llm_factory):
    # business_name has the wrong type: pydantic's own message would echo the value.
    llm = llm_factory(responses=[f'{{"business_type": "gym", "business_name": ["{MARKER}"], "plugins": []}}'])
    with pytest.raises(ValueError) as exc:
        parse_intent("a gym", llm_client=llm)
    assert MARKER not in str(exc.value)
    assert "business_name" in str(exc.value)
    assert exc.value.__cause__ is None  # pydantic error (which contains the value) is not chained


def test_parse_intent_rejects_non_object_json(llm_factory):
    llm = llm_factory(responses=[f'["{MARKER}"]'])
    with pytest.raises(ValueError) as exc:
        parse_intent("a gym", llm_client=llm)
    assert MARKER not in str(exc.value)


def test_classify_tag_non_json_error_does_not_echo_model_output(llm_factory):
    llm = llm_factory(responses=[f"no json here {MARKER}"])
    with pytest.raises(ValueError) as exc:
        classify_tag("#SomethingCustom", llm_client=llm)
    assert MARKER not in str(exc.value)


def test_classify_tag_validation_error_names_fields_not_values(llm_factory):
    llm = llm_factory(responses=[f'{{"tag": "#X", "component": ["{MARKER}"]}}'])
    with pytest.raises(ValueError) as exc:
        classify_tag("#SomethingCustom", llm_client=llm)
    assert MARKER not in str(exc.value)
    assert "component" in str(exc.value)
