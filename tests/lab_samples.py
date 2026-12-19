"""Synthetic report pages in the layouts Indian labs print, each with the results a reader must find.

These are written for the parser tests, so scores on them show the rules work on the shapes we know about,
not how they will do on real reports (PDF-03 needs 30 real, labelled reports; that measurement is still open).
Expected entries are (test key, printed value, printed unit); nothing outside the list may be extracted.
"""

SAMPLES: dict[str, tuple[str, list[tuple[str, str, str]]]] = {
    "classic table": (
        """CITY DIAGNOSTIC CENTRE
Patient Name: Sunita Devi     Age/Sex: 34 Y / F     Lab No: 2284
Reported on: 14/03/2026
TEST NAME            RESULT     UNIT        REFERENCE RANGE
Haemoglobin (Hb)     9.5        g/dL        12.0 - 15.5      L
Total WBC Count      11,200     /cumm       4000 - 11000     H
Platelet Count       1.2        Lakh/cumm   1.5 - 4.5        L
Serum Creatinine     1.1        mg/dL       0.6 - 1.2
Blood Sugar (Random) 142        mg/dL       70 - 140         H
""",
        [
            ("haemoglobin", "9.5", "g/dL"),
            ("wbc", "11,200", "/cumm"),
            ("platelets", "1.2", "Lakh/cumm"),
            ("creatinine", "1.1", "mg/dL"),
            ("glucose", "142", "mg/dL"),
        ],
    ),
    "electrolytes with parentheses": (
        """BIOCHEMISTRY
Sodium : 128 mmol/L (135 - 145)
Potassium : 6.8 mmol/L (3.5 - 5.1)
Chloride : 96 mmol/L (98 - 107)
Bicarbonate : 14 mmol/L (22 - 29)
Urea : 88 mg/dL (15 - 45)
""",
        [
            ("sodium", "128", "mmol/L"),
            ("potassium", "6.8", "mmol/L"),
            ("bicarbonate", "14", "mmol/L"),
            ("urea", "88", "mg/dL"),
        ],
    ),
    "one cell per line": (
        """Haemoglobin
7.2
g/dL
12.0 - 15.5
Platelet Count
85,000
/cumm
1,50,000 - 4,50,000
Serum Potassium
5.1
mEq/L
""",
        [
            ("haemoglobin", "7.2", "g/dL"),
            ("platelets", "85,000", "/cumm"),
            ("potassium", "5.1", "mEq/L"),
        ],
    ),
    "discharge summary narrative": (
        """DISCHARGE SUMMARY
Diagnosis: Severe anaemia with sepsis.
Investigations on admission: Hb 6.4 g/dL, TLC 18,200/cumm, Platelets 90,000/cumm; K 3.1 mmol/L, Na 132 mmol/L.
Creatinine 2.4 mg/dL on day 2. Advised to repeat CBC after 1 week.
Tab Potassium chloride 500 mg twice daily.
""",
        [
            ("haemoglobin", "6.4", "g/dL"),
            ("wbc", "18,200", "/cumm"),
            ("platelets", "90,000", "/cumm"),
            ("potassium", "3.1", "mmol/L"),
            ("sodium", "132", "mmol/L"),
            ("creatinine", "2.4", "mg/dL"),
        ],
    ),
    "hindi names and digits": (
        """रक्त जांच रिपोर्ट
हीमोग्लोबिन ८.२ g/dL
पोटैशियम ५.८ mmol/L
प्लेटलेट १.१ lakh/cumm
""",
        [
            ("haemoglobin", "8.2", "g/dL"),
            ("potassium", "5.8", "mmol/L"),
            ("platelets", "1.1", "lakh/cumm"),
        ],
    ),
    "SI units": (
        """Glucose 3.1 mmol/L 3.9 - 5.5 L
Creatinine 450 umol/L 60 - 110 H
Haemoglobin 82 g/L 120 - 155 L
Calcium 1.4 mmol/L 2.2 - 2.6 L
""",
        [
            ("glucose", "3.1", "mmol/L"),
            ("creatinine", "450", "umol/L"),
            ("haemoglobin", "82", "g/L"),
            ("calcium", "1.4", "mmol/L"),
        ],
    ),
    "cardiac and coagulation": (
        """Troponin I          0.52   ng/mL   < 0.04   H
PT INR              5.4
Lactate             4.8    mmol/L  0.5 - 2.2
""",
        [("troponin", "0.52", "ng/mL"), ("inr", "5.4", ""), ("lactate", "4.8", "mmol/L")],
    ),
    "no lab values at all": (
        """Prescription
Tab Paracetamol 500 mg SOS
Potassium chloride syrup 10 ml
Haemoglobin A1c test advised
Follow up after 2 weeks. BP 120/80, Pulse 78, SpO2 98%.
""",
        [],
    ),
}
