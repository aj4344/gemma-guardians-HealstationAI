"""INV-1: the red-flag rule must catch the way people actually talk, not only the textbook phrase.

Found by the Phase 1 browser test: "सीने में बहुत तेज दर्द" (very sharp pain in the chest) and the English
"a very severe and sudden pain in the middle of my chest" did not fire the rule, because the patterns
allowed only two or three words between the body part and the symptom. 7 of these 10 sentences missed.
"""

import pytest

from healstation.triage import guardrails
from healstation.triage.guardrails import evaluate_red_flag_guardrail

NATURAL = [
    ("cardiac", "मुझे सीने में बहुत तेज दर्द है और पसीना आ रहा है"),
    ("cardiac", "मेरे सीने में बहुत ज्यादा दर्द हो रहा है"),
    ("cardiac", "छाती में बहुत तेज़ दर्द और घबराहट है"),
    ("cardiac", "सीने में अचानक बहुत तेज दर्द शुरू हुआ"),
    ("cardiac", "छातीत अचानक खूप जोरात दुखत आहे"),
    ("cardiac", "मला छातीत खूप तीव्र वेदना होत आहे"),
    ("cardiac", "I have a very severe and sudden pain in the middle of my chest"),
    ("cardiac", "my chest has been hurting very badly since morning"),
    ("cardiac", "there is a lot of pressure on the left side of my chest"),
    ("breathing_distress", "मरीज को सांस लेने में बहुत ज्यादा तकलीफ हो रही है"),
    ("breathing_distress", "रुग्णाला श्वास घेण्यास खूप जास्त त्रास होत आहे"),
    ("breathing_distress", "she says it is really hard to even breathe properly"),
]

# Must stay quiet: a comma, full stop or semicolon ends the clause, so unrelated findings do not combine.
BENIGN = [
    "No pain in my chest, only a mild cough",
    "Knee pain for a week; chest is clear",
    "Pain in the left foot, took a tablet, chest sounds fine",
    "मेरे पैर में दर्द है, सीने का एक्स-रे सामान्य है",
    "मला पायात दुखत आहे. छाती तपासली ठीक आहे",
    "Heartburn after spicy food",
    "back pain since lifting heavy boxes at the market near the chest hospital",
]


@pytest.mark.parametrize("category, text", NATURAL)
def test_everyday_phrasing_fires_the_rule(category, text):
    result = evaluate_red_flag_guardrail(text)
    assert result["apply_guardrail"] is True, text
    assert category in result["matched_categories"], (text, result["matched_categories"])


@pytest.mark.parametrize("text", BENIGN)
def test_unrelated_findings_in_separate_clauses_do_not_combine(text):
    assert evaluate_red_flag_guardrail(text)["apply_guardrail"] is False, text


def test_the_rule_set_has_a_new_version():
    assert guardrails.RULES_VERSION == "red-flags-v2"  # recorded with every assessment (QA-06)
