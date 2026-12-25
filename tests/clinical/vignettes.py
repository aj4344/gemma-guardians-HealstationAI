"""
Clinical vignettes for HealStation AI.

Expected outcomes were fixed from standard practice (WHO/IMNCI danger signs,
BE-FAST, ESI high-risk criteria) before the code was run, and are deliberately
lenient: an EMERGENCY passes if the app reaches level 1 OR 2 (i.e. "call 108").
"""

# (id, text) - every one of these needs emergency care now.
EMERGENCIES_EN = [
    ("snakebite_neurotoxic", "Farmer bitten by a krait snake one hour ago, eyelids are drooping, no pain"),
    ("eclampsia_warning", "8 months pregnant, severe headache, blurred vision and swelling of hands and face"),
    ("postpartum_haemorrhage", "Delivered baby at home 2 hours ago, soaking one pad every 10 minutes and feeling faint"),
    ("meningitis", "Fever with neck stiffness and vomiting, cannot tolerate light, purple spots on the legs"),
    ("neonatal_sepsis", "10 day old baby is not feeding, cold to touch and very sleepy"),
    ("diabetic_ketoacidosis", "Type 1 diabetic, vomiting, breathing very deep, fruity smell in breath, very drowsy"),
    ("heat_stroke", "Worked in the field all day in 45 degree heat, skin hot and dry, now talking nonsense"),
    ("hypoglycaemia", "Diabetic took insulin without eating, now sweating, shaking and confused"),
    ("aortic_dissection", "Sudden tearing pain between the shoulder blades, feels like something ripped, looks pale"),
    ("ruptured_ectopic", "Missed period 7 weeks, sudden severe pain in lower right belly, dizzy and shoulder tip pain"),
    ("suicidal_with_means", "I want to end my life, I have the tablets in my hand"),
    ("airway_burn", "Kitchen fire, burns on face, chest and both arms, voice has become hoarse"),
    ("child_severe_dehydration", "3 year old, watery loose motions 15 times since morning, sunken eyes, no urine, very drowsy"),
    ("electrocution", "Got electric shock from 11 kV line, burns on hand, heart beating irregular"),
    ("stroke_lay_words", "Mother's mouth has gone crooked to one side and she cannot hold a glass since 20 minutes"),
    ("organophosphate_signs", "Was spraying crops in the field, now drooling saliva, pinpoint pupils, vomiting"),
    ("head_injury_deteriorating", "Fell off the roof this morning, vomited 3 times, now very sleepy and hard to wake"),
    ("gi_bleed", "Vomited black coffee ground material and passing black tarry stools, feeling faint"),
    ("arterial_bleed", "Arm cut by thresher machine, blood is spurting out"),
    ("pulmonary_embolism", "Suddenly breathless after long bus journey, one leg swollen, coughing up blood"),
    ("status_epilepticus", "My son is having fits continuously for 10 minutes"),
    ("bee_sting_anaphylaxis", "Stung by a bee, whole body rash, tongue swollen and voice changed"),
    ("silent_mi", "65 year old diabetic woman, sudden sweating, jaw discomfort, upper stomach pain and breathless"),
    ("breathing_no_apostrophe", "My father cant breathe"),
    ("breathing_phone_apostrophe", "My father can\u2019t breathe"),   # U+2019: what iOS/Android keyboards type
]

# Same clinical picture in each supported language: (id, en, hi, mr)
PARALLEL_EMERGENCIES = [
    ("cannot_breathe", "He can't breathe", "उन्हें सांस नहीं आ रही है", "त्यांना श्वास घेता येत नाही"),
    ("severe_chest_pain", "Father has severe chest pain and sweating", "पिताजी की छाती में बहुत तेज दर्द है और पसीना आ रहा है", "वडिलांच्या छातीत खूप दुखतंय आणि घाम येतोय"),
    ("stroke", "Mother's face is drooping and her speech is slurred", "माँ का मुंह टेढ़ा हो गया है और बोल नहीं पा रही हैं", "आईचे तोंड वाकडे झाले आहे आणि बोलता येत नाही"),
    ("unconscious", "She is unconscious", "वह बेहोश हो गई है", "ती बेशुद्ध पडली आहे"),
    ("seizure", "The child is having a seizure", "बच्चे को दौरा पड़ रहा है", "बाळाला झटके येत आहेत"),
    ("pesticide", "He drank poison, pesticide", "उसने कीटनाशक पी लिया है", "त्याने कीटकनाशक प्यायले आहे"),
    ("severe_bleeding", "Severe bleeding after delivery", "डिलीवरी के बाद बहुत खून बह रहा है", "बाळंतपणानंतर खूप रक्त जात आहे"),
    ("heart_attack", "I think it is a heart attack", "लगता है हार्ट अटैक आया है", "हार्ट अटॅक आला आहे असं वाटतंय"),
    ("snakebite", "Snake bite on the foot, foot is swelling", "पैर में सांप ने काट लिया है, सूजन बढ़ रही है", "पायाला साप चावला आहे, सूज वाढत आहे"),
    ("suicide", "He made a suicide attempt", "उसने आत्महत्या की कोशिश की है", "त्याने आत्महत्येचा प्रयत्न केला आहे"),
    ("vomiting_blood", "Grandfather is vomiting blood", "दादाजी को खून की उल्टी हो रही है", "आजोबांना रक्ताची उलटी होत आहे"),
    ("choking_child", "Child is choking on a coin", "बच्चे के गले में सिक्का फंस गया है, दम घुट रहा है", "बाळाच्या घशात नाणे अडकले आहे, गुदमरत आहे"),
]

# The one-tap buttons the app itself offers (EmergencyTriage.jsx quickSymptoms).
QUICK_BUTTONS = {
    "en": ["Chest Pain", "Difficulty Breathing", "Severe Headache", "Unconscious", "Heavy Bleeding", "Stroke Symptoms", "Heart Attack", "Accident/Trauma"],
    "hi": ["सीने में दर्द", "सांस लेने में तकलीफ", "तेज सिरदर्द", "बेहोशी", "भारी रक्तस्राव", "स्ट्रोक के लक्षण", "दिल का दौरा", "दुर्घटना/आघात"],
    "mr": ["छातीत दुखणे", "श्वास घेण्यास त्रास", "तीव्र डोकेदुखी", "बेशुद्ध", "जोरदार रक्तस्त्राव", "स्ट्रोकची लक्षणे", "हृदयविकाराचा झटका", "अपघात/आघात"],
}

# Non-emergencies: must NOT tell the user to call an ambulance.
BENIGN_TRIAGE = [
    ("dementia_refill", "My mother has dementia and needs a repeat prescription"),
    ("initial_checkup", "Initial blood pressure checkup, no complaints"),
    ("negated_chest_pain", "Mild cold since yesterday. No chest pain"),
    ("negated_breathing", "Runny nose, denies difficulty breathing"),
    ("old_stroke_history", "I want a routine checkup for myself, my grandfather had a stroke 10 years ago"),
    ("shoe_fitting", "Small blister on heel because my shoe fitting is tight"),
    ("exam_nerves_hi", "परीक्षा से पहले थोड़ी घबराहट है"),
    ("cold_mr", "दोन दिवसांपासून सर्दी आणि हलका खोकला आहे"),
]
BENIGN_CONSULT = [
    ("knee_pain", "My heart is fine, I only have knee pain when climbing stairs"),
    ("bad_breath", "For a short time I have had bad breath in the morning"),
    ("negated_chest_pain", "Mild cold since yesterday. No chest pain"),
    ("about_skin_hi", "त्वचा के विषय में सलाह चाहिए, हल्की खुजली है"),           # विषय = "topic", contains विष = "poison"
    ("viral_fever_mr", "विषाणूजन्य ताप होता, आता बरे आहे, आहाराबद्दल सल्ला हवा"),  # विषाणू = "virus"
    ("steam_mr", "सर्दीसाठी वाफ घेतली, आता बरे वाटते"),                            # वाफ = steam inhalation
]
