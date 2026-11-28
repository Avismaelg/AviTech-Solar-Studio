"""Unit handling with Pint (ADR-0001: units are validated in the engine)."""

from __future__ import annotations

import pint

from .errors import EngineError

ureg = pint.UnitRegistry()


def validate_unit(unit: str) -> str:
    """Return the unit string unchanged if Pint understands it; raise otherwise."""
    try:
        ureg.parse_units(unit)
    except (pint.errors.PintError, ValueError, TypeError, AttributeError) as exc:
        raise EngineError(
            "invalid_unit", f"Unidad no reconocida: «{unit}».", {"unit": unit}
        ) from exc
    return unit
