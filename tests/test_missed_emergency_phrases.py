"""
Emergencies the rules used to miss, and near misses that must stay quiet.

Each emergency here was rated "schedule an appointment" or "could not
understand". The benign list matters as much: every new pattern has a sentence
that uses the same words without an emergency.

The Hindi and Marathi wording has not been checked by a clinician.
"""

import pytest

from emergency_triage.detector import assess
from emergency_triage.red_flags import detect_red_flags

EMERGENCIES = [
    # Snake bite: words between "snake" and "bit", and the one-word Marathi term
    ("snake_bite", "रात को सांप ने बच्चे के हाथ में काट लिया"),
    ("snake_bite", "सर्पदंश झाला आहे"),
    ("snake_bite", "सांप ने मेरे भाई के दाहिने पैर पर डस लिया"),
    ("snake_bite", "सांप आया, काट लिया"),
    ("snake_bite", "शेतात सापाने वडिलांच्या पायाला चावा घेतला"),
    # Stroke: weakness or numbness of one named side, broken speech
    ("stroke", "बाएं पैर में अचानक सुन्नपन आ गया है"),
    ("stroke", "उजव्या हातात अचानक अशक्तपणा आला आहे"),
    ("stroke", "दाहिने हाथ में सुबह से कमजोरी है"),
    ("stroke", "डावा पाय अचानक बधिर झाला"),
    ("stroke", "पापा का बायां हाथ सुन्न पड़ गया है"),
    ("stroke", "बाएं हाथ में ताकत नहीं है अचानक से"),
    ("stroke", "आजोबांचे बोलणे अडखळत आहे"),
    # Bleeding
    ("severe_bleeding", "जखमेतून रक्ताची धार लागली आहे"),
    ("severe_bleeding", "हाथ से खून की धार निकल रही है"),
    ("severe_bleeding", "ब्लीडिंग बंद नहीं हो रही"),
    ("severe_bleeding", "khoon nahi ruk raha"),
    ("severe_bleeding", "khoon band nahi ho raha"),
    ("severe_bleeding", "rakta thambat nahi"),
    # Not responding
    ("unconscious", "we cannot wake him, he does not respond"),
    ("unconscious", "I can't wake my mother up"),
    ("unconscious", "she doesn't respond when we call her name"),
    ("unconscious", "वह गिर पड़ा और कोई जवाब नहीं दे रहा, उसे जगा नहीं पा रहे।"),
    ("unconscious", "बुलाने पर भी जवाब नहीं दे रही हैं"),
    ("unconscious", "पिताजी को होश नहीं है"),
    ("unconscious", "तो कोसळला आणि प्रतिसाद देत नाही, आम्ही त्याला उठवू शकत नाही."),
    ("unconscious", "आम्ही त्यांना उठवू शकत नाही"),
    # Seizure (same category as unconscious in these rules)
    ("unconscious", "मुँह से झाग आ रहा है और हाथ पैर अकड़ गए"),
    ("unconscious", "त्याच्या तोंडातून फेस येतोय"),
    ("unconscious", "मुंह से सफेद झाग निकल रहा है"),
    ("unconscious", "दौरा नहीं रुक रहा"),
    ("unconscious", "he is foaming at the mouth"),
    # Heart
    ("cardiac", "छाती के बीच में 30 मिनट से बहुत तेज दबाव वाला दर्द है, बहुत पसीना आ रहा है, दर्द बाएं हाथ में जा रहा है।"),
    ("cardiac", "छातीत जडपणा आहे आणि घाम येतोय, चक्कर येईल असे वाटते"),
    ("cardiac", "छातीवर दगड ठेवल्यासारखे जड वाटते"),
    ("cardiac", "छातीच्या मध्यभागी आज सकाळपासून सतत आणि खूप जास्त वेदना आहेत"),
    # Fast or laboured breathing
    ("breathing_distress", "बच्चा बहुत तेज सांस ले रहा है"),
    ("breathing_distress", "बच्चे की सांस बहुत तेज चल रही है"),
    ("breathing_distress", "बाळ खूप जलद श्वास घेत आहे"),
    ("breathing_distress", "मूल खूप जलद श्वास घेत आहे आणि छाती आत ओढली जात आहे, बोलू शकत नाही"),
    ("breathing_distress", "bachcha tez saans le raha hai"),
    ("breathing_distress", "बच्चे की पसली चल रही है"),
    # Self-harm
    ("self_harm", "aatmahatya karna chahta hai"),
    ("self_harm", "to atmahatya karnar mhanto"),
]

# Same words, no emergency.
BENIGN = [
    "साप सापडला नाही, तो शेतात गेला",
    "खेत में सांप देखा था, बाद में घर आकर सब्जी काट रही थी",
    "दोनों पैरों में दर्द और थकान है",
    "व्यायामानंतर हातात हलका थकवा आहे",
    "लहानपणापासून बोलणे अडखळते",
    "रक्तदाब तपासायचा आहे",
    "khoon ki jaanch karani hai",
    "चाकूला धार लावली",
    "my rash does not respond to the cream",
    "the infection doesn't respond to antibiotics",
    "डॉक्टर फोन पर जवाब नहीं दे रहे, रिपोर्ट दिखानी है",
    "साबण से झाग बनता है, हाथ में खुजली है",
    "तेज बुखार नहीं, बस खांसी है",
    "बच्चे को सर्दी है और नाक बह रही है",
    "बाळाला सर्दी आहे, दूध नीट पीत आहे",
    "छाती का एक्स-रे सामान्य है",
    "sleep is poor, I cannot wake up early for work",
    "I can't wake up on time in the morning",
]

OLD_ILLNESS = [
    "10 वर्षांपूर्वी सर्पदंश झाला होता, आता आहार सल्ला हवा",
]


@pytest.mark.parametrize("category, text", EMERGENCIES)
def test_emergency_is_recognised(category, text):
    result = assess(text)
    assert result.level <= 2, (text, result)
    assert category in detect_red_flags(text)["matched_categories"], text


@pytest.mark.parametrize("text", BENIGN + OLD_ILLNESS)
def test_same_words_without_an_emergency_stay_quiet(text):
    result = assess(text)
    assert result.level >= 3, (text, result)


@pytest.mark.parametrize("text", [
    "सीने में दर्द नहीं है",
    "छातीत दुखत नाही",
    "seene mein dard nahi hai",
    "वह बेहोश नहीं है",
    "उजव्या पायात कमजोरपणा नाही, फक्त सर्दी",
    "दाहिने हाथ में कमजोरी नहीं है",
])
def test_denied_findings_stay_quiet(text):
    assert assess(text).level >= 3, text
