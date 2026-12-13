"""Heat pump status interpretation, the same rules as the add-on's landing page.

The status keys differ per heat pump generation (WPU 4G/5G, air to water), so every
concept has a list of candidate keys; the first one present wins. Keys are matched
as the full label and as the normalized key the add-on produces with "Normalize
keys" on (lower case, spaces to dashes, unit as suffix).
"""

from __future__ import annotations

import re
from typing import Any

# Concept -> candidate status keys, kept in step with html_wpudash.html in the firmware.
WPD: dict[str, list[str]] = {
    "outside": ["Outside temp (°C)"],
    "room": ["Room temp (°C)"],
    "roomSet": ["Requested room temp (°C)"],
    "chSup": ["CV supply temp (°C)", "HP supply temperature (°C)"],
    "chRet": ["CV return temp (°C)", "HP return temperature (°C)"],
    "chFlow": ["Flow sensor (lt_hr)"],
    "chPress": ["CV pressure (Bar)"],
    "chPump": ["Cv pump (%)", "Pump speed"],
    "srcIn": ["Temp from source (°C)"],
    "srcOut": ["Temp to source (°C)"],
    "srcPump": ["Well pump (%)"],
    "dhwTop": ["Boiler temp up (°C)"],
    "dhwBot": ["Boiler temp down (°C)"],
    "dhwPump": ["Boiler pump (%)"],
    "demand": ["Heat demand total (%)", "Heat demand thermost. (%)"],
    "compSpeed": ["Compressor speed (Hz)"],
    "compOn": ["Compressor"],
    "fan": ["Fan speed (rpm)"],
    "zoneReq": ["Request OT zone 1"],
    "superheat": ["Super heating (°C)"],
    "exv": ["EXV expansion valve position (steps)", "Expansion valve position (steps)", "Expansion valve (pls)"],
    "mixTemp": ["HP mix temperature (°C)"],
    "hxWater": ["Water side heat exchanger temperature (°C)"],
    "hxAir": ["Air side heat exchanger temperature (°C)"],
    "airTemp": ["Measured air mix temperature (°C)"],
    "hpMode": ["HP mode"],
    "compCur": ["Compressor current (A)"],
    "evap": ["Evaporator temp (°C)", "Calculated evaporation temp CV (°C)"],
    "suction": ["Suction gas temp (°C)", "Suction temperature (°C)"],
    "cond": ["Calculated CV condensation temp (°C)"],
    "discharge": ["Compressed gas temp (°C)", "Discharge temperature (°C)"],
    "element": ["Element"],
    "status5g": ["Status", "HP state"],
    "eCh": ["E-consumption during heating (kWh)", "E-consumption heating (kWh)"],
    "eDhw": ["E-consumption during DHW (kWh)", "E-consumption DHW (kWh)"],
    "eCool": ["E-consumption during cooling (kWh)", "E-consumption cooling (kWh)"],
    "eStandby": ["E-consumption during stand-by (kWh)", "E-consumption stand-by (kWh)"],
    "eSrcOut": ["Energy out of source (MWh)"],
    "eSrcIn": ["Energy returned to source (MWh)"],
    "hComp": ["Compressor on (h)"],
    "nComp": ["Compressor starts"],
    "hCh": ["CH mode (h)"],
    "hDhw": ["DHW mode (h)"],
}

STATUS5G = ["Init", "Off", "Heating", "Hot water", "Cooling", "Venting"]


def _split_unit(label: str) -> tuple[str, str]:
    a, b = label.rfind("("), label.rfind(")")
    if a > 0 and b > a:
        return label[:a].strip(), label[a + 1 : b]
    return label, ""


def slug(label: str) -> str:
    """Normalized key of a status label, as the add-on writes it with Normalize keys on."""
    title, unit = _split_unit(label)
    s = "-".join(title.lower().split(" "))
    if unit:
        u = "perc" if unit == "%" else re.sub(r"[^a-z0-9]", "", unit.lower())
        s += f"_{u}"
    return s


def pick(status: dict[str, Any], name: str) -> Any:
    """Value of a concept from the status, None when no candidate key is present."""
    for key in WPD.get(name, []):
        if key in status:
            return status[key]
        sl = slug(key)
        if sl in status:
            return status[sl]
    return None


def num(value: Any) -> float | None:
    """Float of a status value, None when it is not a number."""
    if value is None or value == "not available":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def mode(status: dict[str, Any]) -> tuple[str | None, int | None]:
    """Mode text and the raw status code, (None, None) when the unit does not report it."""
    raw = num(pick(status, "status5g"))
    if raw is None:
        hp_mode = pick(status, "hpMode")
        return (f"Mode {hp_mode}", None) if hp_mode is not None else (None, None)
    code = int(raw)
    text = STATUS5G[code] if 0 <= code < len(STATUS5G) else f"Status {code}"
    return text, code


def compressor_on(status: dict[str, Any]) -> bool | None:
    """Compressor running: the Compressor flag, else speed above zero."""
    on = num(pick(status, "compOn"))
    if on is not None:
        return on > 0
    speed = num(pick(status, "compSpeed"))
    return None if speed is None else speed > 0


def element_on(status: dict[str, Any]) -> bool | None:
    """Electric element on, None when the unit does not report it."""
    on = num(pick(status, "element"))
    return None if on is None else on > 0


def default_sensor_keys(available: list[str]) -> list[str]:
    """Status keys a heat pump gets as sensors by default: what the landing page and the card show."""
    wanted = {k for keys in WPD.values() for k in keys}
    wanted |= {slug(k) for k in wanted}
    return [k for k in available if k in wanted]
