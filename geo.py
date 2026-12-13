"""Distance and ranking helpers. Straight-line miles x 1.25 stands in for road miles until a routing API is added."""
import math

ROAD_FACTOR = 1.25
TRUCK_MPH = 35.0  # loaded lowboy / flatbed average, including lights and highway


def haversine_miles(lat1, lng1, lat2, lng2):
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def road_miles(a, b):
    """a, b: rows/dicts with lat and lng (either may be None). Returns None if unknown."""
    if not a or not b or a["lat"] is None or b["lat"] is None:
        return None
    return haversine_miles(a["lat"], a["lng"], b["lat"], b["lng"]) * ROAD_FACTOR


def drive_minutes(miles):
    if miles is None:
        return 60
    return int(round(miles / TRUCK_MPH * 60))
