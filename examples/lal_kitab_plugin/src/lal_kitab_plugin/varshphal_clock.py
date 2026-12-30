"""Varshphal temporal clock adapter for SVTS G_when epoch slicing.

Encodes canonical Lal Kitab 1952 Pakka Aayu maturity ages, the 35-year cycle sequence,
and Maheena/Din house rotations with zero external dependencies.
"""

from typing import Dict, Tuple


PAKKA_AAYU_AGES: Dict[str, int] = {
    "Jupiter": 16,
    "Sun": 22,
    "Moon": 24,
    "Venus": 25,
    "Mars": 28,
    "Mercury": 34,
    "Saturn": 36,
    "Rahu": 42,
    "Ketu": 48,
}

CYCLE_35YR_SEQUENCE: Tuple[Tuple[str, int, int], ...] = (
    ("Saturn", 1, 6),
    ("Rahu", 7, 12),
    ("Ketu", 13, 15),
    ("Jupiter", 16, 21),
    ("Sun", 22, 23),
    ("Moon", 24, 24),
    ("Venus", 25, 27),
    ("Mars", 28, 33),
    ("Mercury", 34, 35),
)

LAMP_HOUSES: frozenset[int] = frozenset({1, 7, 9})


def cycle_35yr_ruler(age: int) -> str:
    """Return the canonical 35-year cycle ruler for a 1-based life year age."""
    if age < 1:
        raise ValueError(f"age must be >= 1, got {age}")
    pos = ((age - 1) % 35) + 1
    for planet, start, end in CYCLE_35YR_SEQUENCE:
        if start <= pos <= end:
            return planet
    raise ValueError(f"Unable to resolve 35-year cycle ruler for age={age}")


def maheena_sun_house(month_index: int) -> int:
    """Rotate Sun to house M in [1..12] for Maheena Kundli."""
    if not 1 <= month_index <= 12:
        raise ValueError(f"month_index must be in 1..12, got {month_index}")
    return month_index


def din_mars_house(base_mars_house: int, day_index: int) -> int:
    """Advance Mars by (day_index - 1) houses modulo 12 for Din Kundli."""
    if not 1 <= base_mars_house <= 12:
        raise ValueError(f"base_mars_house must be in 1..12, got {base_mars_house}")
    if day_index < 1:
        raise ValueError(f"day_index must be >= 1, got {day_index}")
    return ((base_mars_house - 1) + (day_index - 1)) % 12 + 1


def build_g_when_epochs(max_age: int = 75) -> Dict[str, Dict[str, object]]:
    """Emit G_when temporal_baselines sliced by canonical 35-year Lal Kitab cycles."""
    epochs: Dict[str, Dict[str, object]] = {}
    cycle_num = 1
    for start in range(1, max_age + 1, 35):
        end = min(start + 34, max_age)
        epochs[f"epoch_cycle_{cycle_num}"] = {
            "start_age": start,
            "end_age": end,
            "params": {"cycle_index": cycle_num, "rarity_threshold": 3.5},
        }
        cycle_num += 1
    return epochs
