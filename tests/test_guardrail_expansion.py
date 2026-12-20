"""INV-1 coverage found by the first evaluation run (QA-02), rules only, on the seed vignettes.

The run showed the rules missed 13 of 48 red-flag seeds: snakebite had no category at all, and Hindi/Marathi
descriptions of stroke, spurting bleeding, an unresponsive person, fits and a child's laboured breathing used words
the tables did not know. ``red-flags-v3`` adds them. The additions only ever *raise* urgency (INV-2).

These sentences are phrased differently from the seed vignettes so the tests do not merely repeat the data the rules
were tuned on.
"""

import pytest

from healstation.triage import fast_path, guardrails, localization
from healstation.triage.guardrails import evaluate_red_flag_guardrail

NEW = [
    # snakebite
    ("snakebite", "he was bitten by a snake near the well"),
    ("snakebite", "the snake bit her on the hand, cobra I think"),
    ("snakebite", "मरीज को साँप ने काट लिया है"),
    ("snakebite", "रात को सांप ने बच्चे के हाथ में काट लिया"),
    ("snakebite", "सर्पदंश झाला आहे"),
    ("snakebite", "आज्जीला सापाने चावा घेतला आहे"),
    # stroke
    ("stroke", "मरीज़ का मुंह टेढ़ा हो गया और बोली लड़खड़ा रही है"),
    ("stroke", "बाएं पैर में अचानक सुन्नपन आ गया है"),
    ("stroke", "मुलाचा चेहरा एका बाजूला लटकला आहे"),
    ("stroke", "उजव्या हातात अचानक अशक्तपणा आला आहे"),
    ("stroke", "आजोबांचे बोलणे अडखळत आहे"),
    # severe bleeding
    ("severe_bleeding", "heavy bleeding, blood gushing from the arm"),
    ("severe_bleeding", "हाथ कट गया है और खून बहुत देर से नहीं रुक रहा"),
    ("severe_bleeding", "जखमेतून रक्ताची धार लागली आहे"),
    ("severe_bleeding", "जखमेतून रक्त खूप वेळ थांबत नाही"),
    # unconscious
    ("unconscious", "the child is not waking up since morning"),
    ("unconscious", "we cannot wake him, he does not respond"),
    ("unconscious", "बुलाने पर भी जवाब नहीं दे रही हैं"),
    ("unconscious", "आजी शुद्धीवर नाहीत"),
    ("unconscious", "आम्ही त्यांना उठवू शकत नाही"),
    # seizure
    ("seizure", "he is having a fit right now, foaming at the mouth"),
    ("seizure", "बच्चे को दौरे पड़ रहे हैं"),
    ("seizure", "मुँह से झाग आ रहा है और हाथ पैर अकड़ गए"),
    # breathing distress
    ("breathing_distress", "बच्चा बहुत तेज सांस ले रहा है"),
    ("breathing_distress", "बाळ खूप जलद श्वास घेत आहे"),
    # cardiac, said the way people say it
    ("cardiac", "my chest feels heavy and I am sweating"),
    ("cardiac", "chest feels tight and squeezing since an hour"),
]

# Plain findings the new rules must leave alone (over-triage has a cost too), including Devanagari near-misses.
BENIGN = [
    "mild cold and runny nose for two days",
    "bitten by mosquitoes, itchy rash on the legs",
    "the shoe fits well, no fever",
    "heavy rain and a cold since Monday",
    "my back feels tight after lifting boxes",
    "she is tight on money and tired",
    "बुखार और हल्की खांसी है",
    "बच्चे को सर्दी है और नाक बह रही है",
    "हाथ में हल्का दर्द है",
    "सर्दी और हल्का बुखार आहे",
    "पायाला किरकोळ खरचटले आहे",
    "साप सापडला नाही, तो शेतात गेला",  # "the snake was not found" has no bite: needs a bite word to fire
    "my chest is clear, only knee pain",
]


@pytest.mark.parametrize("category, text", NEW)
def test_new_phrasing_fires_the_rule(category, text):
    result = evaluate_red_flag_guardrail(text)
    assert result["apply_guardrail"] is True, text
    assert category in result["matched_categories"], (text, result["matched_categories"])


@pytest.mark.parametrize("text", BENIGN)
def test_benign_text_stays_quiet(text):
    assert evaluate_red_flag_guardrail(text)["apply_guardrail"] is False, text


@pytest.mark.parametrize("category, text", NEW)
def test_the_fast_path_raises_the_result_to_high(category, text):
    """Not just the guardrail: the synchronous path every assessment starts with (INV-1) says HIGH."""
    fast = fast_path.evaluate(text, "en", {})
    assert fast["urgency"] == "high", text


@pytest.mark.parametrize(
    "text", ["no snakebite, only a mosquito bite", "he did not have a seizure, just fever", "no snake bite seen"]
)
def test_an_explicit_negation_still_wins_in_english(text):
    result = evaluate_red_flag_guardrail(text)
    assert "snakebite" not in result["matched_categories"], text
    assert "seizure" not in result["matched_categories"], text


def test_every_category_has_a_label_in_every_language():
    """A new category without a translation would show the worker an English or empty label."""
    for category in guardrails.RED_FLAG_KEYWORDS:
        for language in ("en", "hi", "mr"):
            assert category in localization.GUARDRAIL_CATEGORY_LABELS[language], (category, language)


def test_snakebite_is_named_in_the_workers_language():
    flag = evaluate_red_flag_guardrail("the snake bit her on the hand")
    hindi = localization.localize_guardrail_categories(flag["matched_categories"], "hi")
    marathi = localization.localize_guardrail_categories(flag["matched_categories"], "mr")
    assert "snakebite" not in hindi and "snakebite" not in marathi
    assert "सांप" in hindi and "सर्पदंश" in marathi


def test_the_rule_tables_carry_a_new_version():
    """QA-06: every assessment records which rule tables produced it, so changing them must change the label."""
    assert guardrails.RULES_VERSION == "red-flags-v4"
