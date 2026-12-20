"""Centres of the cities a worker can search by name (CASE-06). Public geographic facts, rounded to 4 places."""

from __future__ import annotations

CITY_CENTRES: dict[str, tuple[float, float]] = {
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "new delhi": (28.6139, 77.2090),
    "pune": (18.5204, 73.8567),
    "bangalore": (12.9716, 77.5946),
    "bengaluru": (12.9716, 77.5946),
    "chennai": (13.0827, 80.2707),
    "kolkata": (22.5726, 88.3639),
    "hyderabad": (17.3850, 78.4867),
    "ahmedabad": (23.0225, 72.5714),
    "jaipur": (26.9124, 75.7873),
    "surat": (21.1702, 72.8311),
    "lucknow": (26.8467, 80.9462),
    "kanpur": (26.4499, 80.3319),
    "nagpur": (21.1458, 79.0882),
    "indore": (22.7196, 75.8577),
    "thane": (19.2183, 72.9781),
    "bhopal": (23.2599, 77.4126),
    "vadodara": (22.3072, 73.1812),
    "coimbatore": (11.0168, 76.9558),
    "agra": (27.1767, 78.0081),
    "nashik": (19.9975, 73.7898),
    "faridabad": (28.4089, 77.3178),
    "meerut": (28.9845, 77.7064),
    "rajkot": (22.3039, 70.8022),
    "kalyan": (19.2437, 73.1355),
    "vasai": (19.4909, 72.8065),
    "varanasi": (25.3176, 82.9739),
    "srinagar": (34.0837, 74.7973),
    "aurangabad": (19.8762, 75.3433),
    "dhanbad": (23.7957, 86.4304),
    "amritsar": (31.6340, 74.8723),
    "navi mumbai": (19.0330, 73.0297),
    "allahabad": (25.4358, 81.8463),
    "prayagraj": (25.4358, 81.8463),
    "bombay": (19.0760, 72.8777),
    "ranchi": (23.3441, 85.3096),
    "howrah": (22.5958, 88.2636),
    "jabalpur": (23.1815, 79.9864),
    "gwalior": (26.2183, 78.1828),
}


def centre_of(city: str | None) -> tuple[float, float] | None:
    """Latitude and longitude of a city by name, or ``None`` when the name is not one the product knows."""
    if not city:
        return None
    key = " ".join(city.lower().split())
    return CITY_CENTRES.get(key)
