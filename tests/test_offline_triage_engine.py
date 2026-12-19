from emergency_triage.offline_triage_engine import select_offline_first_triage


def test_local_success_case_uses_local_output():
    local_payload = {
        "urgency": "high",
        "reasons": ["Severe chest pain with sweating"],
        "actions": ["Call 108 immediately"],
        "specialist": "cardiologist",
        "confidence": 0.92,
    }
    emergency_payload = {
        "urgency": "medium",
        "reasons": ["Fallback reason"],
        "actions": ["Fallback action"],
        "specialist": "general",
        "confidence": 0.7,
    }

    triage, source = select_offline_first_triage(
        local_payload=local_payload,
        emergency_payload=emergency_payload,
        confidence_threshold=0.6,
    )

    assert source == "local_gemma"
    assert triage["urgency"] == "high"
    assert triage["specialist"] == "cardiologist"


def test_malformed_local_output_falls_back_to_emergency():
    local_payload = {
        "urgency": "high",
        # Missing canonical fields expected from local model output
        "confidence": "not_a_number",
    }
    emergency_payload = {
        "urgency": "medium",
        "reasons": ["Emergency classifier detected moderate risk"],
        "actions": ["Visit emergency room"],
        "specialist": "general",
        "confidence": 0.73,
    }

    triage, source = select_offline_first_triage(
        local_payload=local_payload,
        emergency_payload=emergency_payload,
        confidence_threshold=0.6,
    )

    assert source == "emergency_fallback"
    assert triage["urgency"] == "medium"
    assert triage["reasons"] == ["Emergency classifier detected moderate risk"]


def test_low_confidence_local_output_falls_back_to_emergency_when_it_is_not_more_urgent():
    local_payload = {
        "urgency": "low",
        "reasons": ["Probably nothing"],
        "actions": ["Rest"],
        "specialist": "general",
        "confidence": 0.21,
    }
    emergency_payload = {
        "urgency": "medium",
        "reasons": ["Emergency classifier detected moderate risk"],
        "actions": ["Schedule clinic visit"],
        "specialist": "general",
        "confidence": 0.8,
    }

    triage, source = select_offline_first_triage(
        local_payload=local_payload,
        emergency_payload=emergency_payload,
        confidence_threshold=0.6,
    )

    assert source == "emergency_fallback"
    assert triage["urgency"] == "medium"
    assert triage["actions"] == ["Schedule clinic visit"]


def test_low_confidence_but_more_urgent_local_output_is_kept_d8():
    """PRD D8: a doubtful HIGH from the model is not silenced by a calmer rules-based result (INV-2)."""
    local_payload = {
        "urgency": "high",
        "reasons": ["Possible emergency"],
        "actions": ["Call ambulance"],
        "specialist": "cardiologist",
        "confidence": 0.21,
    }
    emergency_payload = {
        "urgency": "low",
        "reasons": ["No critical signs from emergency scoring"],
        "actions": ["Schedule clinic visit"],
        "specialist": "general",
        "confidence": 0.8,
    }

    triage, source = select_offline_first_triage(
        local_payload=local_payload,
        emergency_payload=emergency_payload,
        confidence_threshold=0.6,
    )

    assert source == "local_gemma_low_confidence"
    assert triage["urgency"] == "high"
    assert triage["actions"] == ["Call ambulance"]


def test_low_confidence_local_output_is_also_kept_over_unassessed_but_never_below_it():
    high = {"urgency": "high", "reasons": ["r"], "actions": ["a"], "specialist": "general", "confidence": 0.1}
    low = {"urgency": "low", "reasons": ["r"], "actions": ["a"], "specialist": "general", "confidence": 0.1}

    triage, source = select_offline_first_triage(high, None, confidence_threshold=0.6)
    assert (source, triage["urgency"]) == ("local_gemma_low_confidence", "high")

    # a doubtful "low" never replaces "unassessed" (INV-3: nobody assessed this patient)
    triage, source = select_offline_first_triage(low, None, confidence_threshold=0.6)
    assert source == "unassessed" and triage["urgency"] != "low"


def test_invalid_local_output_never_raises_the_result():
    bad = {"urgency": "high", "confidence": "n/a"}
    emergency_payload = {
        "urgency": "low",
        "reasons": ["r"],
        "actions": ["a"],
        "specialist": "general",
        "confidence": 0.8,
    }
    triage, source = select_offline_first_triage(bad, emergency_payload, confidence_threshold=0.6)
    assert (source, triage["urgency"]) == ("emergency_fallback", "low")
