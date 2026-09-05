import pytest

from src.intent_parser.parser import parse_intent, _normalize_plugins


def test_valid_intent_returns_manifest(llm_factory, valid_manifest_json):
    llm = llm_factory(responses=[valid_manifest_json])
    manifest = parse_intent("I want a gym website", llm_client=llm)

    assert manifest["business_type"] == "gym"
    assert manifest["business_name"] == "IronWorks"
    assert "google_auth" in manifest["plugins"]
    assert "class_scheduler" in manifest["plugins"]
    # enrichment must have pulled in blueprint data for selected plugins
    assert "users" in manifest["db_tables"]
    assert "classes" in manifest["db_tables"]


def test_strips_markdown_fences(llm_factory):
    fenced = "```json\n" + '{"business_type":"saas","business_name":"X","plugins":[],"db_tables":[],"ui_components":[],"api_routes":[],"env_vars":[]}' + "\n```"
    llm = llm_factory(responses=[fenced])
    manifest = parse_intent("a saas tool", llm_client=llm)
    assert manifest["business_type"] == "saas"


def test_malformed_llm_output_raises_value_error(llm_factory):
    llm = llm_factory(responses=["this is not json at all"])
    with pytest.raises(ValueError):
        parse_intent("something", llm_client=llm)


def test_recovers_json_embedded_in_extra_text(llm_factory):
    noisy = 'Sure, here you go:\n{"business_type":"blog","business_name":"B","plugins":["google_auth"],"db_tables":[],"ui_components":[],"api_routes":[],"env_vars":[]}\nHope that helps!'
    llm = llm_factory(responses=[noisy])
    manifest = parse_intent("a blog", llm_client=llm)
    assert manifest["business_type"] == "blog"


def test_google_auth_invariant_when_llm_omits_it(llm_factory):
    """
    Even if the LLM forgets the instruction to always include google_auth,
    the manifest must still include it — and its blueprint data.
    """
    missing_auth = '{"business_type":"ecommerce","business_name":"Shop","plugins":["inventory"],"db_tables":[],"ui_components":[],"api_routes":[],"env_vars":[]}'
    llm = llm_factory(responses=[missing_auth])
    manifest = parse_intent("an online shop", llm_client=llm)

    assert "google_auth" in manifest["plugins"]
    assert "users" in manifest["db_tables"]
    assert "LoginButton" in manifest["ui_components"]


def test_invalid_business_type_falls_back_to_other(llm_factory):
    bad_type = '{"business_type":"spaceship-factory","business_name":"X","plugins":["google_auth"],"db_tables":[],"ui_components":[],"api_routes":[],"env_vars":[]}'
    llm = llm_factory(responses=[bad_type])
    manifest = parse_intent("a spaceship factory", llm_client=llm)
    assert manifest["business_type"] == "other"


def test_unknown_plugin_names_are_dropped(llm_factory):
    bogus_plugin = '{"business_type":"saas","business_name":"X","plugins":["google_auth","time_travel"],"db_tables":[],"ui_components":[],"api_routes":[],"env_vars":[]}'
    llm = llm_factory(responses=[bogus_plugin])
    manifest = parse_intent("a saas tool", llm_client=llm)
    assert "time_travel" not in manifest["plugins"]


def test_normalize_plugins_dedupes_and_lowercases():
    result = _normalize_plugins(["GOOGLE_AUTH", "google_auth", "Booking"])
    assert result.count("google_auth") == 1
    assert "booking" in result
