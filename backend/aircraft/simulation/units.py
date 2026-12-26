"""Unit conversion between JSBSim (feet, pounds) and the project (metres, kilograms).

Only `jsbsim_engine.py` may import this module, so no other code ever sees feet or pounds.
A speed in feet per second converts with the same factor as a length in feet.
"""

METRES_PER_FOOT = 0.3048  # exact, by definition
KG_PER_POUND = 0.45359237  # exact, by definition
NEWTONS_PER_POUND_FORCE = KG_PER_POUND * 9.80665  # exact: one pound under standard gravity


def feet_to_metres(feet: float) -> float:
    return feet * METRES_PER_FOOT


def metres_to_feet(metres: float) -> float:
    return metres / METRES_PER_FOOT


def pounds_to_kg(pounds: float) -> float:
    return pounds * KG_PER_POUND


def kg_to_pounds(kg: float) -> float:
    return kg / KG_PER_POUND


def pounds_force_to_newtons(pounds_force: float) -> float:
    return pounds_force * NEWTONS_PER_POUND_FORCE
