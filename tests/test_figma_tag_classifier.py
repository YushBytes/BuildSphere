from src.figma_classifier.classifier import classify_tag, classify_tags, classify_figma_file


def test_known_exact_tag_needs_no_llm_call(llm_factory):
    llm = llm_factory()  # no responses queued — must not be called
    result = classify_tag("#UserRegistration", llm_client=llm)

    assert result["confidence"] == "exact"
    assert result["component"] == "RegistrationForm"
    assert llm.prompts_seen == []


def test_unknown_tag_falls_back_to_llm(llm_factory):
    llm_json = """{
  "tag": "#GymSchedule",
  "component": "GymScheduleView",
  "plugin": "class_scheduler",
  "backend_action": "fetch_schedule",
  "api_route": "/api/classes",
  "db_table": "classes",
  "props": ["date"],
  "description": "Weekly gym schedule",
  "confidence": "inferred"
}"""
    llm = llm_factory(responses=[llm_json])
    result = classify_tag("#GymSchedule", llm_client=llm)

    assert result["confidence"] == "inferred"
    assert result["component"] == "GymScheduleView"
    assert len(llm.prompts_seen) == 1


def test_failed_classification_is_captured_not_raised(llm_factory):
    llm = llm_factory(responses=["not valid json"])
    results = classify_tags(["#TotallyUnknownTag"], llm_client=llm)

    assert len(results) == 1
    assert results[0]["confidence"] == "failed"
    assert "error" in results[0]


def test_batch_classification_mixes_exact_and_llm(llm_factory):
    llm_json = """{
  "tag": "#Custom",
  "component": "CustomThing",
  "plugin": "booking",
  "backend_action": "do_thing",
  "api_route": "/api/appointments",
  "db_table": "appointments",
  "props": [],
  "description": "custom",
  "confidence": "inferred"
}"""
    llm = llm_factory(responses=[llm_json])
    report = classify_figma_file(["#UserRegistration", "#Custom"], llm_client=llm)

    assert report["total_tags"] == 2
    assert report["exact_matches"] == 1
    assert report["inferred"] == 1
    assert "google_auth" in report["plugins_needed"]
    assert "booking" in report["plugins_needed"]
