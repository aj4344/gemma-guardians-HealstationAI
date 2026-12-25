"""
Offline hospital list.

The names, addresses, phone numbers and positions below were typed into this
project by hand and have NOT been checked against an official source. Every
entry is therefore returned with "call_to_confirm". No doctor, rating, review,
fee, appointment time or specialty service is listed.

The file and class keep their old names because other code and tests use them.
"""

import math
from typing import Dict, List, Optional

from emergency_triage.hospital_routing_service import HospitalRoutingService

CITY_CENTRES = {
    "pune": (18.5204, 73.8567),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "bangalore": (12.9716, 77.5946),
    "chennai": (13.0827, 80.2707),
    "kolkata": (22.5726, 88.3639),
    "hyderabad": (17.3850, 78.4867),
}
_CITY_ALIASES = {
    "new delhi": "delhi", "delhi ncr": "delhi", "gurgaon": "delhi", "gurugram": "delhi",
    "bombay": "mumbai", "bengaluru": "bangalore", "madras": "chennai", "calcutta": "kolkata",
    "पुणे": "pune", "मुंबई": "mumbai", "दिल्ली": "delhi", "बेंगलुरु": "bangalore", "बंगळुरू": "bangalore",
    "चेन्नई": "chennai", "कोलकाता": "kolkata", "हैदराबाद": "hyderabad", "हैदराबाद शहर": "hyderabad",
}

# A centre that treats one kind of problem (as its name says) is only listed
# when that kind is asked for, so it is never offered for a general emergency.
_FOCUS_SPECIALTIES = {
    "eye": {"ophthalmologist"},
    "skin": {"dermatologist"},
    "fertility": {"fertility"},
    "urology": {"urologist", "nephrologist"},
    "chest": {"pulmonologist"},
    "mental health": {"psychiatrist"},
    "heart": {"cardiologist"},
}


def _place(name, address, phone, latitude=None, longitude=None, focus=None):
    # latitude/longitude are None when only the city-centre point was recorded.
    return {
        "name": name, "hospital": name, "address": address, "phone": phone,
        "latitude": latitude, "longitude": longitude, "focus": focus,
    }


_HOSPITALS = {
    "pune": [
        _place("Deenanath Mangeshkar Hospital", "Vakil Nagar, Erandwane, Pune", "+91 20 2613 2222", 18.5018, 73.8636),
        _place("Ruby Hall Clinic", "40, Sangamvadi, Sasoon Road, Pune", "+91 20 2613 6000"),
        _place("Jehangir Hospital", "32, Sasoon Road, Pune", "+91 20 2605 5555", 18.5314, 73.8446),
        _place("Sancheti Hospital", "Shivajinagar, Pune", "+91 20 6683 2500", 18.5285, 73.8486),
        _place("KEM Hospital", "489, Sardar Moodliar Road, Rasta Peth, Pune", "+91 20 2612 7777", 18.5196, 73.8553),
        _place("Sahyadri Hospital", "Deccan, Pune", "+91 20 6721 1000", 18.5112, 73.8471),
        _place("Noble Hospital", "Magarpatta City Road, Hadapsar, Pune", "+91 20 6712 2222", 18.5089, 73.9249),
        _place("National Institute of Ophthalmology", "Ghole Road, Shivajinagar, Pune", "+91 20 2553 3900",
               18.5252, 73.8489, focus="eye"),
        _place("Chest Research Foundation", "Gabriel Road, Pune", "+91 20 2553 5555", 18.5285, 73.8486, focus="chest"),
    ],
    "mumbai": [
        _place("Jaslok Hospital", "15, Dr. G. Deshmukh Marg, Mumbai", "+91 22 6657 3333", 18.9667, 72.8167),
        _place("Kokilaben Dhirubhai Ambani Hospital", "Four Bungalows, Andheri West, Mumbai", "+91 22 4269 6969",
               19.1315, 72.8269),
        _place("L H Hiranandani Hospital", "Powai, Mumbai", "+91 22 2576 3333", 19.1207, 72.9081),
        _place("Breach Candy Hospital", "Bhulabhai Desai Road, Mumbai", "+91 22 2366 7788", 18.9770, 72.8038),
        _place("Hinduja Hospital", "Mahim, Mumbai", "+91 22 2445 2222", 19.0406, 72.8414),
        _place("Narayana Health", "Andheri East, Mumbai", "+91 22 6262 6262", 19.1136, 72.8697),
        _place("Asian Heart Institute", "G-601, Chembur, Mumbai", "+91 22 6836 2222", 19.0596, 72.8856, focus="heart"),
        _place("Muljibhai Patel Urological Hospital", "Dr. E Moses Road, Mumbai", "+91 22 2308 7600",
               19.0109, 72.8437, focus="urology"),
        _place("Shroff Eye Hospital", "Bandra, Mumbai", "+91 22 6699 9999", 19.0595, 72.8295, focus="eye"),
        _place("Skinfiniti Aesthetic & Laser Clinic", "Bandra West, Mumbai", "+91 22 2640 6666",
               19.0595, 72.8295, focus="skin"),
    ],
    "delhi": [
        _place("Medanta - The Medicity", "Sector 38, Gurgaon, Delhi NCR", "+91 124 414 4444", 28.4595, 77.0266),
        _place("Max Super Speciality Hospital", "Saket, New Delhi", "+91 11 2651 5050", 28.5239, 77.2090),
        _place("Fortis Memorial Research Institute", "Sector 44, Gurgaon, Delhi NCR", "+91 124 496 2222",
               28.4516, 77.0716),
        _place("Apollo Hospitals", "Sarita Vihar, New Delhi", "+91 11 2987 1234", 28.5355, 77.2910),
        _place("Fortis Hospital", "Vasant Kunj, New Delhi", "+91 11 4277 6222", 28.5236, 77.1537),
        _place("Moolchand Hospital", "Lala Lajpat Rai Marg, New Delhi", "+91 11 4200 0000", 28.5776, 77.2384),
        _place("Centre for Sight", "Safdarjung, New Delhi", "+91 11 4066 7777", 28.5672, 77.1947, focus="eye"),
        _place("IHBAS", "Dilshad Garden, Delhi", "+91 11 2211 2233", 28.6909, 77.3178, focus="mental health"),
        _place("Southend Fertility", "Greater Kailash, New Delhi", "+91 11 4140 4444", 28.5539, 77.2407,
               focus="fertility"),
    ],
    "bangalore": [],
    "chennai": [],
    "kolkata": [],
    "hyderabad": [],
}

# The hospitals used by the emergency screen are listed here too.
for _city, _entries in HospitalRoutingService.STATIC_EMERGENCY_HOSPITALS.items():
    _HOSPITALS[_city] = [
        _place(h["name"], h["address"], h.get("phone"), h["latitude"], h["longitude"]) for h in _entries
    ] + _HOSPITALS.get(_city, [])


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Straight-line distance."""
    lat1, lon1, lat2, lon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


class AdvancedDoctorSearchService:
    """Lists hospitals from the offline list. It does not search for doctors."""

    def __init__(self):
        self.prominent_hospitals = {city: {"hospitals": entries} for city, entries in _HOSPITALS.items()}

    def _entries(self, city: str, specialty: str) -> List[Dict]:
        wanted = str(specialty or "").strip().lower()
        return [
            h for h in self.prominent_hospitals.get(city, {}).get("hospitals", [])
            if h["focus"] is None or wanted in _FOCUS_SPECIALTIES[h["focus"]]
        ]

    @staticmethod
    def _result(hospital: Dict, latitude: Optional[float], longitude: Optional[float]) -> Dict:
        away = None
        if None not in (latitude, longitude, hospital["latitude"], hospital["longitude"]):
            away = round(distance_km(latitude, longitude, hospital["latitude"], hospital["longitude"]), 1)
        return {
            "name": hospital["name"], "address": hospital["address"], "phone": hospital["phone"],
            "latitude": hospital["latitude"], "longitude": hospital["longitude"],
            "distance_km": away, "call_to_confirm": True,
        }

    @staticmethod
    def _nearest_first(results: List[Dict], limit: int) -> List[Dict]:
        return sorted(results, key=lambda h: (h["distance_km"] is None, h["distance_km"] or 0))[:limit]

    def search_near(self, specialty: str, latitude: float, longitude: float,
                    radius_m: int = 25000, limit: int = 20) -> List[Dict]:
        """Listed hospitals within the radius. Empty when none is listed there."""
        radius = radius_m / 1000
        found = []
        for city, centre in CITY_CENTRES.items():
            near_centre = distance_km(latitude, longitude, *centre) <= radius
            for hospital in self._entries(city, specialty):
                result = self._result(hospital, latitude, longitude)
                # With no recorded position, only the city is known.
                if near_centre if result["distance_km"] is None else result["distance_km"] <= radius:
                    found.append(result)
        return self._nearest_first(found, limit)

    def search_city(self, city: str, specialty: str, latitude: Optional[float] = None,
                    longitude: Optional[float] = None, limit: int = 20) -> List[Dict]:
        """Listed hospitals in a named city."""
        name = str(city or "").strip().lower()
        name = _CITY_ALIASES.get(name, name)
        return self._nearest_first(
            [self._result(h, latitude, longitude) for h in self._entries(name, specialty)], limit
        )
