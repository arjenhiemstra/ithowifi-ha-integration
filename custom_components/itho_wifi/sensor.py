"""Sensor platform for IthoWiFi integration."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import logging
import re
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONCENTRATION_PARTS_PER_MILLION,
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfEnergy,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolumeFlowRate,
)
try:
    from homeassistant.const import UnitOfEnergy as _UnitOfEnergy
    _MWH = UnitOfEnergy.MEGA_WATT_HOUR  # type: ignore[attr-defined]
except AttributeError:
    _MWH = "MWh"
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    CONF_DIAGNOSTICS,
    CONF_REMOTE_SENSORS,
    CONF_SENSORS,
    DIAGNOSTIC_KEYS,
    DOMAIN,
    MANUFACTURER,
    is_fan_device,
    is_heatpump_device,
    is_hru_device,
)
from . import wpu
from .coordinator import (
    IthoAutotempRoomsCoordinator,
    IthoDemandFlowZonesCoordinator,
    IthoDeviceInfoCoordinator,
    IthoKwhMetersCoordinator,
    IthoRemotesCoordinator,
    IthoRFStatusCoordinator,
    IthoStatusCoordinator,
    IthoWpuFaultsCoordinator,
    autotemp_rooms,
    configured_kwh_meters,
    demandflow_zones,
    joined_rf_source_ids,
)
from .binary_sensor import wpu_fault_attributes
from .entity import IthoEntity, addon_device_info, via_addon

_LOGGER = logging.getLogger(__name__)


# Map normalized unit strings to sensor metadata.
# Each entry: (native_unit, device_class_or_None, state_class_or_None, icon_or_None)
# Keys are normalized via _normalize_unit() — lowercase, underscores→slashes, no whitespace.
_UNIT_MAP: dict[str, tuple[str | None, SensorDeviceClass | None, SensorStateClass | None, str | None]] = {
    # Temperature
    "°c": (UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, None),
    "c": (UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, None),
    # Temperature delta (Kelvin difference, used for hysteresis)
    "k": ("K", None, SensorStateClass.MEASUREMENT, None),
    "k/min": ("K/min", None, SensorStateClass.MEASUREMENT, None),
    # Percentage
    "%": (PERCENTAGE, None, SensorStateClass.MEASUREMENT, None),
    "%rh": (PERCENTAGE, SensorDeviceClass.HUMIDITY, SensorStateClass.MEASUREMENT, None),
    # CO2
    "ppm": ("ppm", SensorDeviceClass.CO2, SensorStateClass.MEASUREMENT, None),
    # Moisture (grams water per kg dry air)
    "ppmw": ("ppmw", None, SensorStateClass.MEASUREMENT, "mdi:water-percent"),
    # Fan speed
    "rpm": (REVOLUTIONS_PER_MINUTE, None, SensorStateClass.MEASUREMENT, "mdi:fan"),
    # Time / duration
    "sec": (UnitOfTime.SECONDS, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT, "mdi:timer-outline"),
    "s": (UnitOfTime.SECONDS, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT, "mdi:timer-outline"),
    "min": (UnitOfTime.MINUTES, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT, "mdi:timer-outline"),
    "h": (UnitOfTime.HOURS, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT, "mdi:clock-outline"),
    "hr": (UnitOfTime.HOURS, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT, "mdi:clock-outline"),
    "hrs": (UnitOfTime.HOURS, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT, "mdi:clock-outline"),
    "hour": (UnitOfTime.HOURS, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT, "mdi:clock-outline"),
    "hours": (UnitOfTime.HOURS, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT, "mdi:clock-outline"),
    "day": (UnitOfTime.DAYS, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT, "mdi:calendar"),
    "days": (UnitOfTime.DAYS, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT, "mdi:calendar"),
    # Volume flow rate
    "l/s": (UnitOfVolumeFlowRate.LITERS_PER_SECOND, SensorDeviceClass.VOLUME_FLOW_RATE, SensorStateClass.MEASUREMENT, "mdi:weather-windy"),
    "l/sec": (UnitOfVolumeFlowRate.LITERS_PER_SECOND, SensorDeviceClass.VOLUME_FLOW_RATE, SensorStateClass.MEASUREMENT, "mdi:weather-windy"),
    "l/h": ("L/h", SensorDeviceClass.VOLUME_FLOW_RATE, SensorStateClass.MEASUREMENT, "mdi:weather-windy"),
    "lt/hr": ("L/h", SensorDeviceClass.VOLUME_FLOW_RATE, SensorStateClass.MEASUREMENT, "mdi:weather-windy"),
    "m3/h": (UnitOfVolumeFlowRate.CUBIC_METERS_PER_HOUR, SensorDeviceClass.VOLUME_FLOW_RATE, SensorStateClass.MEASUREMENT, "mdi:weather-windy"),
    "kg/h": ("kg/h", None, SensorStateClass.MEASUREMENT, "mdi:weather-windy"),
    # Electric current
    "a": (UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT, None),
    "ma": (UnitOfElectricCurrent.MILLIAMPERE, SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT, None),
    # Energy (cumulative)
    "kwh": (UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, None),
    "wh": (UnitOfEnergy.WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, None),
    # Pressure
    "bar": (UnitOfPressure.BAR, SensorDeviceClass.PRESSURE, SensorStateClass.MEASUREMENT, None),
    "pa": (UnitOfPressure.PA, SensorDeviceClass.PRESSURE, SensorStateClass.MEASUREMENT, None),
    "kpa": (UnitOfPressure.KPA, SensorDeviceClass.PRESSURE, SensorStateClass.MEASUREMENT, None),
    # Position (valve steps/pulses — no HA unit, keep as-is)
    "steps": ("steps", None, SensorStateClass.MEASUREMENT, None),
    "pulse": ("pulses", None, SensorStateClass.MEASUREMENT, None),
    "pls": ("pulses", None, SensorStateClass.MEASUREMENT, None),
    "puls": ("pulses", None, SensorStateClass.MEASUREMENT, None),
}


# Map key suffixes (after underscore) to sensor metadata.
# Handles Itho WPU-style keys like "boilertemp-down_c", "e-consumption_kwh", etc.
# Each entry: (native_unit, device_class_or_None, state_class_or_None, icon_or_None)
# Checked in order — more specific suffixes first.
_SUFFIX_MAP: dict[str, tuple[str | None, "SensorDeviceClass | None", "SensorStateClass | None", str | None]] = {
    # Energy — cumulative counters
    "_kwh":  (UnitOfEnergy.KILO_WATT_HOUR,                   SensorDeviceClass.ENERGY,            SensorStateClass.TOTAL_INCREASING, None),
    "_mwh":  (_MWH,                                           SensorDeviceClass.ENERGY,            SensorStateClass.TOTAL_INCREASING, None),
    # Temperature
    "_c":    (UnitOfTemperature.CELSIUS,                      SensorDeviceClass.TEMPERATURE,       SensorStateClass.MEASUREMENT,      "mdi:thermometer"),
    # Temperature delta
    "_k":    ("K",                                            None,                                SensorStateClass.MEASUREMENT,      "mdi:thermometer"),
    # Pressure
    "_bar":  (UnitOfPressure.BAR,                             SensorDeviceClass.PRESSURE,          SensorStateClass.MEASUREMENT,      None),
    # Electric current
    "_a":    (UnitOfElectricCurrent.AMPERE,                   SensorDeviceClass.CURRENT,           SensorStateClass.MEASUREMENT,      None),
    # Percentage (pump speed, valve position, heat demand, etc.)
    "_perc": (PERCENTAGE,                                     None,                                SensorStateClass.MEASUREMENT,      None),
    # Pulses (expansion valve)
    "_pls":  ("pulses",                                       None,                                SensorStateClass.MEASUREMENT,      None),
    # Time — runtime hours are cumulative counters; sec/min are timers that reset
    "_h":    (UnitOfTime.HOURS,                               SensorDeviceClass.DURATION,          SensorStateClass.TOTAL_INCREASING, "mdi:clock-outline"),
    "_min":  (UnitOfTime.MINUTES,                             SensorDeviceClass.DURATION,          SensorStateClass.MEASUREMENT,      "mdi:timer-outline"),
    "_sec":  (UnitOfTime.SECONDS,                             SensorDeviceClass.DURATION,          SensorStateClass.MEASUREMENT,      "mdi:timer-outline"),
    # Volume flow rate
    "_m3h":  (UnitOfVolumeFlowRate.CUBIC_METERS_PER_HOUR,    SensorDeviceClass.VOLUME_FLOW_RATE,  SensorStateClass.MEASUREMENT,      "mdi:weather-windy"),
    "_lh":   ("L/h",                                          SensorDeviceClass.VOLUME_FLOW_RATE,  SensorStateClass.MEASUREMENT,      "mdi:pump"),
    "_lthr": ("L/h",                                          SensorDeviceClass.VOLUME_FLOW_RATE,  SensorStateClass.MEASUREMENT,      "mdi:pump"),
}


def _normalize_unit(unit_raw: str) -> str:
    """Normalize a unit string for matching against _UNIT_MAP.

    Handles Itho's inconsistent unit formatting:
    - "l sec", "l/sec", "l_sec" → "l/sec"
    - "m3/h", "m3_h", "M3/h" → "m3/h"
    - "l_h", "l/h", "Lt/hr" → "l/h"
    - "%RH", "%rh" → "%rh"
    - strips whitespace and lowercases
    """
    u = unit_raw.strip().lower().rstrip(".")
    # Replace underscores with slashes for compound units
    u = u.replace("_", "/")
    # Collapse spaces inside compound units (e.g. "l sec" -> "l/sec")
    u = re.sub(r"\s*/\s*", "/", u)
    # Collapse remaining whitespace to a single slash for known space-separated units
    if " " in u:
        parts = u.split()
        if len(parts) == 2 and parts[0] in ("l", "m3", "kg", "lt"):
            u = f"{parts[0]}/{parts[1]}"
        else:
            u = u.replace(" ", "")
    return u


# Track which unrecognized units we've already logged to avoid log spam
_logged_unknown_units: set[str] = set()


def _looks_boolean(value: Any) -> bool:
    """Return True if value looks like a boolean/yes-no state."""
    if isinstance(value, bool):
        return True
    if isinstance(value, str):
        return value.lower() in ("yes", "no", "on", "off", "true", "false", "ok", "nok")
    return False


def _looks_numeric(value: Any) -> bool:
    """Return True if value is a number (or numeric string)."""
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, str):
        try:
            float(value)
            return True
        except (ValueError, TypeError):
            return False
    return False


def _keyword_hints(key: str) -> dict[str, Any]:
    """Infer sensor metadata from keywords in the key name."""
    lower = key.lower()
    # Strip unit part for cleaner keyword matching
    lower_nou = re.sub(r"\s*\([^)]*\)\s*$", "", lower)
    hints: dict[str, Any] = {}

    # Diagnostic keywords (error codes, faults, internal state bytes, dirty filters)
    diagnostic_kw = (
        "error", "fault", "alarm", "warning", "byte", "retry", "blocked",
        "spare input", "blockage", "task active", "internal fault", "dirty",
        "fault code",
    )
    is_diagnostic = any(w in lower_nou for w in diagnostic_kw)

    # Counter keywords (monotonically increasing)
    counter_kw = (
        "total operation", "startup counter", "start-up counter", "startupcounter",
        "filter use", "airfilter counter", "air filter counter", "pulse counter",
        "filterusage",
    )
    is_counter = any(w in lower_nou for w in counter_kw)

    # Status/mode/enum keywords (plain text sensors)
    enum_kw = (
        "status", "condition", "selection", "mode", "phase", "faninfo",
        "operating phase", "control mode", "operating mode", "actual mode",
        "selected mode", "measurement method", "speedcap", "sub_status",
    )
    is_enum = any(w in lower_nou for w in enum_kw)

    # Icon selection based on keyword
    if is_enum:
        hints["icon"] = "mdi:information-outline"
    elif "bypass" in lower_nou:
        hints["icon"] = "mdi:valve"
    elif any(w in lower_nou for w in ("fan", "speed", "ventilation")):
        hints["icon"] = "mdi:fan"
    elif "filter" in lower_nou:
        hints["icon"] = "mdi:air-filter"
    elif any(w in lower_nou for w in ("temp", "temperature")):
        hints["icon"] = "mdi:thermometer"
    elif "timer" in lower_nou or "time" in lower_nou:
        hints["icon"] = "mdi:timer-outline"
    elif "pump" in lower_nou:
        hints["icon"] = "mdi:pump"
    elif "valve" in lower_nou:
        hints["icon"] = "mdi:valve"
    elif "humidity" in lower_nou or lower_nou.startswith("rh "):
        hints["icon"] = "mdi:water-percent"
    elif "co2" in lower_nou:
        hints["icon"] = "mdi:molecule-co2"

    if is_diagnostic:
        hints["entity_category"] = EntityCategory.DIAGNOSTIC
        hints["icon"] = "mdi:alert-circle-outline"
    if is_counter:
        hints["state_class"] = SensorStateClass.TOTAL_INCREASING
        hints["icon"] = "mdi:counter"
    elif is_enum:
        # Plain text sensor — no state_class (avoids HA warnings)
        hints["state_class"] = None

    return hints


def _description_from_key(key: str, value: Any = None) -> SensorEntityDescription:
    """Build a SensorEntityDescription by inspecting the key and value.

    Strategy (in order):
    1. Parse and normalize unit from parentheses at end of key (e.g. "Foo (°C)").
    2. Merge keyword hints (counters, diagnostics, enums, icons).
    3. For keys without a unit, fall back to value type inference.
    Unknown units are logged once at WARNING level for future mapping.
    """
    kwargs: dict[str, Any] = {}
    hints = _keyword_hints(key)

    # 1. Unit from parentheses (with normalization)
    match = re.search(r"\(([^)]+)\)\s*$", key)
    unit_raw: str | None = None
    if match:
        unit_raw = match.group(1).strip()
        unit_lookup = _normalize_unit(unit_raw)
        if unit_lookup in _UNIT_MAP:
            native_unit, device_class, state_class, icon = _UNIT_MAP[unit_lookup]
            kwargs["native_unit_of_measurement"] = native_unit
            if device_class is not None:
                kwargs["device_class"] = device_class
            if state_class is not None:
                kwargs["state_class"] = state_class
            if icon is not None and "icon" not in hints:
                kwargs["icon"] = icon
        elif unit_lookup not in _logged_unknown_units:
            _logged_unknown_units.add(unit_lookup)
            _LOGGER.warning(
                "Unknown unit '%s' for sensor key '%s' — no unit/device_class set. "
                "Please report this so it can be added.",
                unit_raw, key,
            )

    # 1b. Unit from key suffix (e.g. _c -> Celsius, _kwh -> kWh, _bar -> bar)
    #     Only applies when step 1 found no parenthesised unit.
    if unit_raw is None:
        key_lower = key.lower()
        for suffix, (native_unit, device_class, state_class, icon) in _SUFFIX_MAP.items():
            if key_lower.endswith(suffix):
                kwargs["native_unit_of_measurement"] = native_unit
                if device_class is not None:
                    kwargs["device_class"] = device_class
                if state_class is not None:
                    kwargs["state_class"] = state_class
                if icon is not None and "icon" not in hints:
                    kwargs["icon"] = icon
                unit_raw = suffix  # mark as resolved so step 3 is skipped
                break

    # 2. Merge keyword hints -- hints override unit defaults only for:
    #    - entity_category (diagnostic)
    #    - state_class = TOTAL_INCREASING (counter keyword wins)
    #    - state_class = None (enum keyword wins)
    #    - icon (only if not already set by unit map)
    if "entity_category" in hints:
        kwargs["entity_category"] = hints["entity_category"]
    if hints.get("state_class") is None and "state_class" in hints:
        # Enum-style field -- strip numeric classification
        kwargs.pop("state_class", None)
        kwargs.pop("device_class", None)
    elif hints.get("state_class") == SensorStateClass.TOTAL_INCREASING:
        kwargs["state_class"] = SensorStateClass.TOTAL_INCREASING
    if "icon" in hints:
        kwargs["icon"] = hints["icon"]

    # 3. Value-type inference when no unit was present
    if unit_raw is None and value is not None and "state_class" not in kwargs:
        if _looks_boolean(value):
            pass  # keep as plain sensor
        elif _looks_numeric(value):
            kwargs["state_class"] = SensorStateClass.MEASUREMENT

    return SensorEntityDescription(
        key=key, name=key, has_entity_name=True, **kwargs
    )

# Sensor descriptions for known status keys.
# Sensors are created dynamically based on what keys the device actually reports.
KNOWN_SENSORS: dict[str, SensorEntityDescription] = {
    "temp": SensorEntityDescription(
        key="temp",
        translation_key="temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "hum": SensorEntityDescription(
        key="hum",
        translation_key="humidity",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.HUMIDITY,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "ppmw": SensorEntityDescription(
        key="ppmw",
        translation_key="ppmw",
        native_unit_of_measurement="ppmw",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:water-percent",
    ),
    "Speed status": SensorEntityDescription(
        key="Speed status",
        translation_key="speed_status",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "ExhFanSpeed (%)": SensorEntityDescription(
        key="ExhFanSpeed (%)",
        translation_key="exhaust_fan_speed",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:fan",
    ),
    "InFanSpeed (%)": SensorEntityDescription(
        key="InFanSpeed (%)",
        translation_key="inlet_fan_speed",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:fan",
    ),
    "Fan speed (rpm)": SensorEntityDescription(
        key="Fan speed (rpm)",
        translation_key="fan_speed_rpm",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:fan",
    ),
    "Fan setpoint (rpm)": SensorEntityDescription(
        key="Fan setpoint (rpm)",
        translation_key="fan_setpoint_rpm",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:fan",
    ),
    "Ventilation setpoint (%)": SensorEntityDescription(
        key="Ventilation setpoint (%)",
        translation_key="ventilation_setpoint",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:fan",
    ),
    "RemainingTime (min)": SensorEntityDescription(
        key="RemainingTime (min)",
        translation_key="remaining_time",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:timer-outline",
    ),
    "CO2level (ppm)": SensorEntityDescription(
        key="CO2level (ppm)",
        translation_key="co2_level",
        native_unit_of_measurement="ppm",
        device_class=SensorDeviceClass.CO2,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "Indoorhumidity (%)": SensorEntityDescription(
        key="Indoorhumidity (%)",
        translation_key="indoor_humidity",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.HUMIDITY,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "IndoorTemp (°C)": SensorEntityDescription(
        key="IndoorTemp (°C)",
        translation_key="indoor_temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "OutdoorTemp (°C)": SensorEntityDescription(
        key="OutdoorTemp (°C)",
        translation_key="outdoor_temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "Exhausttemp (°C)": SensorEntityDescription(
        key="Exhausttemp (°C)",
        translation_key="exhaust_temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "SupplyTemp (°C)": SensorEntityDescription(
        key="SupplyTemp (°C)",
        translation_key="supply_temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    "BypassPos (%)": SensorEntityDescription(
        key="BypassPos (%)",
        translation_key="bypass_position",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:valve",
    ),
    "FanInfo": SensorEntityDescription(
        key="FanInfo",
        translation_key="fan_info",
        icon="mdi:information-outline",
    ),
    "Filter dirty": SensorEntityDescription(
        key="Filter dirty",
        translation_key="filter_dirty",
        icon="mdi:air-filter",
    ),
    "Internal fault": SensorEntityDescription(
        key="Internal fault",
        translation_key="internal_fault",
        icon="mdi:alert-circle-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    "Error": SensorEntityDescription(
        key="Error",
        translation_key="error_code",
        icon="mdi:alert-circle-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    "Total operation (hours)": SensorEntityDescription(
        key="Total operation (hours)",
        translation_key="total_operation_hours",
        native_unit_of_measurement="h",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:clock-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    "Startup counter": SensorEntityDescription(
        key="Startup counter",
        translation_key="startup_counter",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:counter",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    "PostHeat (%)": SensorEntityDescription(
        key="PostHeat (%)",
        translation_key="postheat",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:radiator",
    ),
    "PreHeat (%)": SensorEntityDescription(
        key="PreHeat (%)",
        translation_key="preheat",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:radiator",
    ),
    "InFlow (l sec)": SensorEntityDescription(
        key="InFlow (l sec)",
        translation_key="inflow",
        native_unit_of_measurement="l/s",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:weather-windy",
    ),
    "ExhFlow (l sec)": SensorEntityDescription(
        key="ExhFlow (l sec)",
        translation_key="exhaust_flow",
        native_unit_of_measurement="l/s",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:weather-windy",
    ),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up IthoWiFi sensors based on device status keys."""
    data = hass.data[DOMAIN][entry.entry_id]
    status_coord: IthoStatusCoordinator = data["status_coordinator"]
    device_coord: IthoDeviceInfoCoordinator = data["device_coordinator"]

    entities: list[SensorEntity] = []

    # Get user-selected sensors and diagnostics from options
    selected_sensors = set(entry.options.get(CONF_SENSORS, []))
    selected_diagnostics = set(entry.options.get(CONF_DIAGNOSTICS, []))
    selected_keys = selected_sensors | selected_diagnostics

    # Use current status data for value-type inference on unknown keys
    current_status = (status_coord.data or {}).get("status", {}) if status_coord.data else {}

    # Status sensors deselected in the options are removed instead of lingering as unavailable
    hwid = (device_coord.data or {}).get("add-on_hwid", "itho")
    registry = er.async_get(hass)
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        uid = reg_entry.unique_id or ""
        if reg_entry.domain == "sensor" and uid.startswith(f"{hwid}_"):
            key = uid[len(hwid) + 1 :]
            if key in current_status and key not in selected_keys:
                registry.async_remove(reg_entry.entity_id)

    # Create sensors only for selected keys
    for key in selected_keys:
        if key in KNOWN_SENSORS:
            entities.append(
                IthoSensor(status_coord, device_coord, KNOWN_SENSORS[key])
            )
        else:
            value = current_status.get(key)
            entities.append(
                IthoSensor(status_coord, device_coord, _description_from_key(key, value))
            )

    # Last command and add-on timer remaining (PWM2I2C timer1/2/3, cook30/60):
    # ventilation units only. Firmware exposes timer_remaining_ms on /api/v2/speed
    # from 3.1.4-beta5+; on older firmware the sensor simply stays unavailable.
    if is_fan_device((device_coord.data or {}).get("itho_devtype")):
        entities.append(IthoLastCommandSensor(status_coord, device_coord))
        entities.append(IthoTimerRemainingSensor(status_coord, device_coord))

    # Device info diagnostic sensors
    entities.append(IthoDeviceInfoSensor(status_coord, device_coord))

    # Per-remote sensors: surface the live values a RECEIVE remote reports
    # over RF (CO2, temperature, humidity, battery, ...) plus its last
    # received command. Opt-in per remote via the CONF_REMOTE_SENSORS option
    # (chosen in the setup/options flow, same as per-remote fans). Each
    # selected remote is exposed as its own sub-device grouped under the add-on.
    selected_remote_sensors = set(entry.options.get(CONF_REMOTE_SENSORS, []))
    remotes_coord: IthoRemotesCoordinator | None = data.get("remotes_coordinator")
    if remotes_coord is not None and selected_remote_sensors:
        known_remote_sensors: set[str] = set()
        entities.extend(
            _build_remote_sensors(
                remotes_coord, device_coord, selected_remote_sensors, known_remote_sensors
            )
        )

        # The add-on only reports a value once it has received it over RF
        # (e.g. after a reboot), so add entities as their values show up.
        @callback
        def _add_new_remote_sensors() -> None:
            new = _build_remote_sensors(
                remotes_coord, device_coord, selected_remote_sensors, known_remote_sensors
            )
            if new:
                async_add_entities(new)

        entry.async_on_unload(remotes_coord.async_add_listener(_add_new_remote_sensors))

    # Sensors of a device joined through an RF SEND remote: its own device, added
    # as soon as the join and the values are there. Polling starts with the join.
    rf_coord: IthoRFStatusCoordinator | None = data.get("rfstatus_coordinator")
    if remotes_coord is not None and rf_coord is not None:
        known_rf_sensors: set[str] = set()
        polling = False

        def _new_rf_source_sensors() -> list[SensorEntity]:
            nonlocal polling
            joined = joined_rf_source_ids(remotes_coord.data)
            if joined and not polling:
                polling = True
                entry.async_on_unload(rf_coord.async_add_listener(_add_rf_source_sensors))
            return _build_rf_source_sensors(rf_coord, device_coord, status_coord, joined, known_rf_sensors)

        @callback
        def _add_rf_source_sensors() -> None:
            new = _new_rf_source_sensors()
            if new:
                async_add_entities(new)

        entry.async_on_unload(remotes_coord.async_add_listener(_add_rf_source_sensors))
        # After the main entities: these refer to the main device, which those create
        entities.extend(_new_rf_source_sensors())

    # RF kWh meters the add-on polls (configured on its kWh meters page): one
    # sub-device per meter with an energy sensor per counter, added as the
    # meters answer. The coordinator only polls while it has listeners.
    kwh_coord: IthoKwhMetersCoordinator | None = data.get("kwh_coordinator")
    if kwh_coord is not None and kwh_coord.supported:
        known_kwh: set[str] = set()

        @callback
        def _add_kwh_sensors() -> None:
            new = _build_kwh_sensors(kwh_coord, device_coord, known_kwh)
            if new:
                async_add_entities(new)

        entry.async_on_unload(kwh_coord.async_add_listener(_add_kwh_sensors))
        entities.extend(_build_kwh_sensors(kwh_coord, device_coord, known_kwh))

    # Heat pump: the mode as text and the texts of the active faults (firmware 3.4.0 or newer).
    if is_heatpump_device((device_coord.data or {}).get("itho_devtype")):
        entities.append(IthoWpuModeSensor(status_coord, device_coord))
    faults_coord: IthoWpuFaultsCoordinator | None = data.get("wpu_faults_coordinator")
    if faults_coord is not None and faults_coord.supported:
        entities.append(IthoWpuCurrentFaultSensor(faults_coord, device_coord))

    # Heat recovery unit: one sensor with the values of the system overview card
    # In RF standalone mode the source is a heat recovery unit when it reports a supply temperature
    # (HRU 400, Orcon WTW)
    if is_hru_device((device_coord.data or {}).get("itho_devtype")) or (
        status_coord.rf_standalone and _rf_is_hru((status_coord.data or {}).get("status"))
    ):
        entities.append(IthoHruOverviewSensor(status_coord, device_coord))

    # Autotemp: one sub-device per room (thermostat A to L) with the room values from
    # the status, plus a warnings sensor on the add-on. Rooms appear once the add-on
    # has read the configuration from the unit.
    rooms_coord: IthoAutotempRoomsCoordinator | None = data.get("autotemp_rooms_coordinator")
    if rooms_coord is not None and rooms_coord.supported:
        known_rooms: set[str] = set()
        entities.append(IthoAutotempRoomWarningsSensor(rooms_coord, device_coord))
        entities.append(IthoAutotempOverviewSensor(status_coord, rooms_coord, device_coord))

        @callback
        def _add_room_sensors() -> None:
            new = _build_autotemp_room_sensors(rooms_coord, status_coord, device_coord, known_rooms)
            if new:
                async_add_entities(new)

        entry.async_on_unload(rooms_coord.async_add_listener(_add_room_sensors))
        entities.extend(_build_autotemp_room_sensors(rooms_coord, status_coord, device_coord, known_rooms))

    # DemandFlow / QualityFlow: the plenum and the unit's status on the add-on, one sub-device per
    # zone the unit reports values for (firmware 3.4.0-beta3 or newer).
    zones_coord: IthoDemandFlowZonesCoordinator | None = data.get("demandflow_zones_coordinator")
    if zones_coord is not None and zones_coord.supported:
        known_zones: set[int] = set()
        entities.append(IthoDemandFlowStatusSensor(zones_coord, device_coord))
        entities.append(IthoDemandFlowPlenumCo2Sensor(zones_coord, device_coord))
        entities.append(IthoDemandFlowOverviewSensor(zones_coord, device_coord))

        @callback
        def _add_zone_sensors() -> None:
            new = _build_demandflow_zone_sensors(zones_coord, device_coord, known_zones)
            if new:
                async_add_entities(new)

        entry.async_on_unload(zones_coord.async_add_listener(_add_zone_sensors))
        entities.extend(_build_demandflow_zone_sensors(zones_coord, device_coord, known_zones))

    async_add_entities(entities)


# Values per DemandFlow zone: (key in the zones JSON, unique id suffix, name, unit, device class, state class, icon)
_DEMANDFLOW_ZONE_SENSORS: tuple[tuple[str, str, str, str | None, SensorDeviceClass | None, SensorStateClass | None, str | None], ...] = (
    ("co2", "co2", "CO2", CONCENTRATION_PARTS_PER_MILLION, SensorDeviceClass.CO2, SensorStateClass.MEASUREMENT, None),
    ("valve", "valve", "Valve position", PERCENTAGE, None, SensorStateClass.MEASUREMENT, "mdi:valve"),
    ("flow", "flow", "Airflow", UnitOfVolumeFlowRate.CUBIC_METERS_PER_HOUR, SensorDeviceClass.VOLUME_FLOW_RATE, SensorStateClass.MEASUREMENT, "mdi:weather-windy"),
    ("rh", "humidity", "Humidity", PERCENTAGE, SensorDeviceClass.HUMIDITY, SensorStateClass.MEASUREMENT, None),
)


def _build_demandflow_zone_sensors(
    zones_coord: IthoDemandFlowZonesCoordinator,
    device_coord: IthoDeviceInfoCoordinator,
    known: set[int],
) -> list[SensorEntity]:
    """Create the sensors of every zone the unit reports a value for; a value never reported is skipped."""
    out: list[SensorEntity] = []
    for zone in demandflow_zones(zones_coord.data):
        n = int(zone["zone"])
        if n in known:
            continue
        known.add(n)
        for key, suffix, name, unit, device_class, state_class, icon in _DEMANDFLOW_ZONE_SENSORS:
            if zone.get(key) is None:
                continue
            out.append(IthoDemandFlowZoneSensor(zones_coord, device_coord, n, key, suffix, name, unit, device_class, state_class, icon))
    return out


class IthoDemandFlowZoneSensor(CoordinatorEntity[IthoDemandFlowZonesCoordinator], SensorEntity):
    """One value of a DemandFlow zone, exposed on the zone's own device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: IthoDemandFlowZonesCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
        number: int,
        key: str,
        suffix: str,
        name: str,
        unit: str | None,
        device_class: SensorDeviceClass | None,
        state_class: SensorStateClass | None,
        icon: str | None,
    ) -> None:
        super().__init__(coordinator)
        self._device_info_coordinator = device_info_coordinator
        self._number = number
        self._key = key
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._device_uid = f"{hwid}_demandflow_zone_{number}"
        self._attr_unique_id = f"{self._device_uid}_{suffix}"
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        if device_class is not None:
            self._attr_device_class = device_class
        if state_class is not None:
            self._attr_state_class = state_class
        if icon is not None:
            self._attr_icon = icon

    def _zone(self) -> dict[str, Any]:
        for z in demandflow_zones(self.coordinator.data, with_values=False):
            if int(z.get("zone", 0)) == self._number:
                return z
        return {}

    @property
    def device_info(self) -> DeviceInfo:
        """One device per zone, named after the user given name or the unit's zone name."""
        z = self._zone()
        name = z.get("name") or z.get("unit_name") or f"Zone {self._number}"
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_uid)},
            name=name,
            manufacturer=MANUFACTURER,
            model=f"DemandFlow zone {self._number} ({z.get('unit_name') or 'zone'})",
            **via_addon(self._device_info_coordinator),
        )

    @property
    def native_value(self) -> float | None:
        """The zone value from the last poll."""
        value = self._zone().get(self._key)
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Zone number and the unit's own zone name."""
        return {"zone": self._number, "unit_zone_name": self._zone().get("unit_name")}


class IthoDemandFlowStatusSensor(CoordinatorEntity[IthoDemandFlowZonesCoordinator], SensorEntity):
    """The DemandFlow operating status as text, with setting and fault as attributes."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:air-filter"

    def __init__(self, coordinator: IthoDemandFlowZonesCoordinator, device_info_coordinator: IthoDeviceInfoCoordinator) -> None:
        super().__init__(coordinator)
        self._device_info_coordinator = device_info_coordinator
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._attr_unique_id = f"{hwid}_demandflow_status"
        self._attr_name = "DemandFlow status"

    @property
    def device_info(self) -> DeviceInfo:
        return addon_device_info(self._device_info_coordinator.data, self.coordinator.api._host)

    @property
    def native_value(self) -> str | None:
        d = self.coordinator.data or {}
        text = d.get("status_text")
        if text is not None:
            return str(text)
        return None if d.get("status") is None else str(d.get("status"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self.coordinator.data or {}
        return {
            "setting": d.get("setting_text") if d.get("setting_text") is not None else d.get("setting"),
            "fault": d.get("fault_text") if d.get("fault_text") is not None else d.get("fault"),
            "exhaust_fan": d.get("exhaust_fan"),
            "supply_fan": d.get("supply_fan"),
            "co2_sum": d.get("co2_sum"),
        }


class IthoDemandFlowOverviewSensor(CoordinatorEntity[IthoDemandFlowZonesCoordinator], SensorEntity):
    """Everything the DemandFlow card draws in one entity. The state is the number of zones with values."""

    _attr_has_entity_name = True
    _attr_name = "System overview"
    _attr_icon = "mdi:pipe-valve"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _unrecorded_attributes = frozenset({"zones", "status", "setting", "fault", "exhaust_fan", "supply_fan", "plenum_co2", "co2_sum"})

    def __init__(self, coordinator: IthoDemandFlowZonesCoordinator, device_info_coordinator: IthoDeviceInfoCoordinator) -> None:
        super().__init__(coordinator)
        self._device_info_coordinator = device_info_coordinator
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._attr_unique_id = f"{hwid}_demandflow_overview"

    @property
    def device_info(self) -> DeviceInfo:
        return addon_device_info(self._device_info_coordinator.data, self.coordinator.api._host)

    @property
    def native_value(self) -> int | None:
        if not self.coordinator.data:
            return None
        return len(demandflow_zones(self.coordinator.data))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self.coordinator.data or {}
        text = lambda k: d.get(f"{k}_text") if d.get(f"{k}_text") is not None else d.get(k)  # noqa: E731
        return {
            "itho_key": "demandflow_overview",
            "status": text("status"),
            "setting": text("setting"),
            "fault": text("fault"),
            "fault_code": d.get("fault"),
            "exhaust_fan": d.get("exhaust_fan"),
            "supply_fan": d.get("supply_fan"),
            "plenum_co2": d.get("plenum_co2"),
            "co2_sum": d.get("co2_sum"),
            "zones": demandflow_zones(d, with_values=False),
        }


class IthoDemandFlowPlenumCo2Sensor(CoordinatorEntity[IthoDemandFlowZonesCoordinator], SensorEntity):
    """CO2 measured in the plenum of the DemandFlow."""

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.CO2
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = CONCENTRATION_PARTS_PER_MILLION

    def __init__(self, coordinator: IthoDemandFlowZonesCoordinator, device_info_coordinator: IthoDeviceInfoCoordinator) -> None:
        super().__init__(coordinator)
        self._device_info_coordinator = device_info_coordinator
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._attr_unique_id = f"{hwid}_demandflow_plenum_co2"
        self._attr_name = "Plenum CO2"

    @property
    def device_info(self) -> DeviceInfo:
        return addon_device_info(self._device_info_coordinator.data, self.coordinator.api._host)

    @property
    def native_value(self) -> float | None:
        value = (self.coordinator.data or {}).get("plenum_co2")
        try:
            return None if value is None else float(value)
        except (TypeError, ValueError):
            return None


# Status keys per room, "{n}" is the room number: (suffix, name, unit, device class, state class, icon)
_AUTOTEMP_ROOM_SENSORS: tuple[tuple[str, str, str, str | None, SensorDeviceClass | None, SensorStateClass | None, str | None], ...] = (
    ("Room {n} temp", "temperature", "Temperature", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, None),
    ("Room {n} setp", "setpoint", "Setpoint", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, "mdi:thermostat"),
    ("Room {n} power % (%)", "power", "Heating power", PERCENTAGE, None, SensorStateClass.MEASUREMENT, "mdi:radiator"),
)


def _build_autotemp_room_sensors(
    rooms_coord: IthoAutotempRoomsCoordinator,
    status_coord: IthoStatusCoordinator,
    device_coord: IthoDeviceInfoCoordinator,
    known: set[str],
) -> list[SensorEntity]:
    """Create the sensors of every room the Autotemp has valves for."""
    out: list[SensorEntity] = []
    for room in autotemp_rooms(rooms_coord.data):
        letter = str(room["letter"])
        if letter in known:
            continue
        known.add(letter)
        for key, suffix, name, unit, device_class, state_class, icon in _AUTOTEMP_ROOM_SENSORS:
            out.append(
                IthoAutotempRoomSensor(
                    status_coord, rooms_coord, device_coord, letter, int(room["n"]),
                    key.format(n=room["n"]), suffix, name, unit, device_class, state_class, icon,
                )
            )
    return out


def _room_valves(room: dict[str, Any]) -> list[str]:
    """Valves of a room as "distributor 1 valve 2" texts."""
    return [
        f"distributor {v.get('distributor')} valve {v.get('valve')}"
        for v in room.get("valves") or []
        if isinstance(v, dict)
    ]


class IthoAutotempRoomSensor(CoordinatorEntity[IthoStatusCoordinator], SensorEntity):
    """One value of an Autotemp room, exposed on the room's own device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        rooms_coordinator: IthoAutotempRoomsCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
        letter: str,
        number: int,
        status_key: str,
        suffix: str,
        name: str,
        unit: str | None,
        device_class: SensorDeviceClass | None,
        state_class: SensorStateClass | None,
        icon: str | None,
    ) -> None:
        super().__init__(coordinator)
        self._rooms_coordinator = rooms_coordinator
        self._device_info_coordinator = device_info_coordinator
        self._letter = letter
        self._number = number
        self._status_key = status_key
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._device_uid = f"{hwid}_autotemp_room_{letter}"
        self._attr_unique_id = f"{self._device_uid}_{suffix}"
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        if device_class is not None:
            self._attr_device_class = device_class
        if state_class is not None:
            self._attr_state_class = state_class
        if icon is not None:
            self._attr_icon = icon

    def _room(self) -> dict[str, Any]:
        for r in autotemp_rooms(self._rooms_coordinator.data):
            if str(r.get("letter")) == self._letter:
                return r
        return {}

    @property
    def device_info(self) -> DeviceInfo:
        """One device per room, named after the thermostat letter."""
        name = self._room().get("name") or f"Room {self._letter}"
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_uid)},
            name=name,
            manufacturer=MANUFACTURER,
            model=f"Autotemp room {self._letter} (thermostat {self._number})",
            **via_addon(self._device_info_coordinator),
        )

    @property
    def native_value(self) -> float | None:
        """The room value from the Autotemp status."""
        value = ((self.coordinator.data or {}).get("status") or {}).get(self._status_key)
        if value is None or value == "not available":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Room number and the valves the Autotemp drives for this room."""
        return {"room_letter": self._letter, "room_number": self._number, "valves": _room_valves(self._room())}


class IthoAutotempRoomWarningsSensor(CoordinatorEntity[IthoAutotempRoomsCoordinator], SensorEntity):
    """Number of warnings about the Autotemp room configuration, texts as attribute."""

    _attr_has_entity_name = True
    _attr_name = "Room configuration warnings"
    _attr_icon = "mdi:home-alert-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: IthoAutotempRoomsCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
    ) -> None:
        super().__init__(coordinator)
        self._device_info_coordinator = device_info_coordinator
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._attr_unique_id = f"{hwid}_autotemp_room_warnings"

    @property
    def device_info(self) -> DeviceInfo:
        """Same device as the other entities of the add-on."""
        return addon_device_info(self._device_info_coordinator.data, self.coordinator.api._host)

    @property
    def native_value(self) -> int | None:
        """Warning count, None until the configuration has been read."""
        data = self.coordinator.data or {}
        if data.get("state") not in ("ok", "partial"):
            return None
        return len(data.get("warnings") or [])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Warning texts, read state and the rooms with their valves."""
        data = self.coordinator.data or {}
        return {
            "state": data.get("state"),
            "warnings": data.get("warnings") or [],
            "rooms": {str(r["letter"]): _room_valves(r) for r in autotemp_rooms(data)},
            "stale": data.get("stale"),
        }


# Status keys the HRU card draws (lower case, letters and digits only); the key table of itho-hru-card.js
_HRU_OVERVIEW_KEYS = frozenset({
    "actualspeedrpm",
    "airdischargetemperaturec",
    "airfiltercounter",
    "airquality",
    "balance",
    "bypassposition",
    "bypasspositionpulse",
    "currentbypassshare",
    "drainactualrpm",
    "drainfanspeedrpm",
    "error",
    "errornumber",
    "exhaustfanactualrpm",
    "exhaustfanrpm",
    "exhausttempc",
    "filterusecounterhour",
    "frostblock",
    "frostlock",
    "froststatus",
    "globalfaultcode",
    "highestmeasuredco2ppm",
    "highestmeasuredrh",
    "highestreceivedco2valueppm",
    "highestreceivedrhvaluerh",
    "inlettemperaturec",
    "maxco2levelppm",
    "maxrhlevel",
    "measuredoutsidetemperaturec",
    "measuredtemperatureofmixedoutsideairc",
    "numberofstepsthefrostvalveisopensteps",
    "outdoortempc",
    "outsidetemperaturec",
    "percentagethatthebypassvalveisopen",
    "positionoffrostvalve",
    "relativefanspeed",
    "remainingoverridetimersec",
    "requestedfanspeed",
    "requestedspeed",
    "roomtempc",
    "rpmofthemotorrpm",
    "status",
    "supplyactualrpm",
    "supplyfanactualrpm",
    "supplyfanrpm",
    "supplyfanspeedrpm",
    "supplytempc",
    "temperatureoftheblownoutairofthehousec",
    "temperatureoftheextractedairc",
    "tempofexhaustairc",
    "tempofsupplyairc",
    "theflowoftheblownairm3h",
    "theflowoftheinflatedairm3h",
    "valveposition",
    "valvepositionpulse",
    "ventilationsetpoint",
})


def _rf_is_hru(status: dict[str, Any] | None) -> bool:
    """True when RF status values hold a numeric supply temperature."""
    for k, v in (status or {}).items():
        if re.sub(r"[^a-z0-9]", "", str(k).lower()) == "supplytempc":
            return isinstance(v, (int, float)) and not isinstance(v, bool)
    return False


class IthoHruOverviewSensor(IthoEntity, SensorEntity):
    """Everything the HRU card draws in one entity. The state is the number of values, the values are not recorded."""

    _attr_name = "System overview"
    _attr_icon = "mdi:hvac"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _unrecorded_attributes = frozenset({"values"})

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
    ) -> None:
        super().__init__(coordinator, device_info_coordinator)
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._attr_unique_id = f"{hwid}_hru_overview"

    def _values(self) -> dict[str, Any]:
        status = (self.coordinator.data or {}).get("status") or {}
        if self.coordinator.rf_standalone:
            # RF status: a short fixed list, the card translates it
            return dict(status)
        return {
            k: v
            for k, v in status.items()
            if re.sub(r"[^a-z0-9]", "", str(k).lower()) in _HRU_OVERVIEW_KEYS
        }

    @property
    def native_value(self) -> int | None:
        """Number of values the unit reports for the overview."""
        if self.coordinator.data is None:
            return None
        return len(self._values())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The values of the drawing, keyed by the add-on's status key."""
        return {
            "itho_key": "hru_overview",
            "source": "rf" if self.coordinator.rf_standalone else "i2c",
            "values": self._values(),
        }


# Status keys the Autotemp card draws (compared lower case, letters and digits only)
_AUTOTEMP_OVERVIEW_KEYS = re.compile(
    r"^(room\d+(temp|setp|power)|distributor\d+valve\d+|valvefailure|malfunctionvalve|heatsource|desiredpower|mode$|commspace)"
)


class IthoAutotempOverviewSensor(CoordinatorEntity[IthoStatusCoordinator], SensorEntity):
    """Everything the Autotemp card draws in one entity: distributors, rooms and live values.

    The state is the number of rooms. The attributes are not recorded.
    """

    _attr_has_entity_name = True
    _attr_name = "System overview"
    _attr_icon = "mdi:pipe-valve"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _unrecorded_attributes = frozenset({"distributors", "rooms", "values", "warnings"})

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        rooms_coordinator: IthoAutotempRoomsCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
    ) -> None:
        super().__init__(coordinator)
        self._rooms_coordinator = rooms_coordinator
        self._device_info_coordinator = device_info_coordinator
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._attr_unique_id = f"{hwid}_autotemp_overview"

    async def async_added_to_hass(self) -> None:
        """Follow the room configuration as well as the status."""
        await super().async_added_to_hass()
        self.async_on_remove(self._rooms_coordinator.async_add_listener(self._handle_coordinator_update))

    @property
    def device_info(self) -> DeviceInfo:
        """Same device as the other entities of the add-on."""
        return addon_device_info(self._device_info_coordinator.data, self.coordinator.api._host)

    @property
    def native_value(self) -> int | None:
        """Number of rooms, None until the configuration has been read."""
        data = self._rooms_coordinator.data or {}
        if data.get("state") not in ("ok", "partial"):
            return None
        return len(autotemp_rooms(data))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Layout from the room configuration, live values from the status."""
        data = self._rooms_coordinator.data or {}
        status = (self.coordinator.data or {}).get("status") or {}
        values = {
            k: v
            for k, v in status.items()
            if _AUTOTEMP_OVERVIEW_KEYS.match(re.sub(r"[^a-z0-9]", "", str(k).lower()))
        }
        return {
            "itho_key": "autotemp_overview",
            "state": data.get("state"),
            "product_version": data.get("product_version"),
            "list_version": data.get("list_version"),
            "distributors": data.get("distributors") or [],
            "rooms": autotemp_rooms(data),
            "warnings": data.get("warnings") or [],
            "values": values,
        }


class IthoWpuModeSensor(IthoEntity, SensorEntity):
    """Heat pump mode as text (Heating, Hot water, Cooling, ...), decoded like the add-on's landing page."""

    _attr_name = "Mode"
    _attr_icon = "mdi:heat-pump-outline"
    _attr_extra_state_attributes = {"itho_key": "mode"}

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
    ) -> None:
        super().__init__(coordinator, device_info_coordinator)
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._attr_unique_id = f"{hwid}_wpu_mode"

    @property
    def native_value(self) -> str | None:
        """Mode text, None when the unit does not report a status."""
        return wpu.mode((self.coordinator.data or {}).get("status") or {})[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Raw status code next to the text."""
        return {"itho_key": "mode", "status_code": wpu.mode((self.coordinator.data or {}).get("status") or {})[1]}


class IthoWpuCurrentFaultSensor(CoordinatorEntity[IthoWpuFaultsCoordinator], SensorEntity):
    """Texts of the active heat pump faults, "no fault" when there is none."""

    _attr_has_entity_name = True
    _attr_name = "Current fault"
    _attr_icon = "mdi:alert-circle-outline"
    _attr_extra_state_attributes = {"itho_key": "wpu_current_fault"}

    def __init__(
        self,
        coordinator: IthoWpuFaultsCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
    ) -> None:
        super().__init__(coordinator)
        self._device_info_coordinator = device_info_coordinator
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._attr_unique_id = f"{hwid}_wpu_current_fault"

    @property
    def device_info(self) -> DeviceInfo:
        """Same device as the other entities of the add-on."""
        return addon_device_info(self._device_info_coordinator.data, self.coordinator.api._host)

    @property
    def native_value(self) -> str | None:
        """Fault text, None until the add-on has a reply from the unit."""
        data = self.coordinator.data or {}
        if data.get("state") not in ("ok", "fault"):
            return None
        return data.get("fault")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Active and reported faults with code and text."""
        return {"itho_key": "wpu_current_fault", **wpu_fault_attributes(self.coordinator.data)}


class IthoSensor(IthoEntity, SensorEntity):
    """Representation of an Itho status sensor."""

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
        description: SensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, device_info_coordinator)
        self.entity_description = description
        info = device_info_coordinator.data or {}
        hw_id = info.get("add-on_hwid", "itho")
        self._attr_unique_id = f"{hw_id}_{description.key}"
        # The status key, so a card can find the values of a device without knowing names
        self._attr_extra_state_attributes = {"itho_key": description.key}

    @property
    def native_value(self) -> Any | None:
        """Return the sensor value."""
        if self.coordinator.data is None:
            return None
        status = self.coordinator.data.get("status", {})
        value = status.get(self.entity_description.key)
        if value == "not available":
            return None
        return value


class IthoLastCommandSensor(IthoEntity, SensorEntity):
    """Sensor showing the last executed command."""

    _attr_name = "Last command"
    _attr_icon = "mdi:console"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, device_info_coordinator)
        info = device_info_coordinator.data or {}
        self._attr_unique_id = f"{info.get('add-on_hwid', 'itho')}_last_command"

    @property
    def native_value(self) -> str | None:
        """Return the last command."""
        if self.coordinator.data is None:
            return None
        lastcmd = self.coordinator.data.get("lastcmd", {})
        return lastcmd.get("command")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return additional attributes."""
        if self.coordinator.data is None:
            return {}
        lastcmd = self.coordinator.data.get("lastcmd", {})
        attrs: dict[str, Any] = {}
        if "source" in lastcmd:
            attrs["source"] = lastcmd["source"]
        if "timestamp" in lastcmd:
            attrs["timestamp"] = datetime.fromtimestamp(
                lastcmd["timestamp"], tz=timezone.utc
            ).isoformat()
        return attrs


class IthoTimerRemainingSensor(IthoEntity, SensorEntity):
    """Minutes remaining on the add-on-tracked PWM2I2C timer queue.

    For CVE / HRU200 units controlled via PWM2I2C, the timer1/2/3 and
    cook30/60 buttons drive the fan to a fixed speed for N minutes via
    the add-on's IthoQueue (the Itho unit itself only sees a PWM speed
    write, so its protocol-level RemainingTime stays 0). The firmware
    exposes the head-of-queue remaining time on /api/v2/speed as
    timer_remaining_ms — this sensor surfaces it as minutes.

    Unavailable when no timer is active or when running against firmware
    that doesn't expose the field yet (<3.1.4-beta5).
    """

    _attr_name = "Add-on timer remaining"
    _attr_icon = "mdi:timer-sand"
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, device_info_coordinator)
        info = device_info_coordinator.data or {}
        self._attr_unique_id = f"{info.get('add-on_hwid', 'itho')}_timer_remaining"

    @property
    def native_value(self) -> float | None:
        """Return remaining time in minutes, or None when the firmware
        doesn't expose the field. Returns 0 when no timer is queued so
        the sensor matches the Itho-side "Remaining time" field (which
        reports 0, not unknown) and template checks like
        ``states('sensor.x') | int > 0`` work as expected.
        """
        if self.coordinator.data is None:
            return None
        speed = self.coordinator.data.get("speed", {}) or {}
        remaining_ms = speed.get("timer_remaining_ms")
        if remaining_ms is None:
            return None  # firmware too old (<3.1.4-beta5) — field not exposed
        return max(0.0, round(remaining_ms / 60000, 1))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Surface the queued speed (0–255) as an attribute."""
        if self.coordinator.data is None:
            return {}
        speed = self.coordinator.data.get("speed", {}) or {}
        timer_speed = speed.get("timer_speed")
        if timer_speed is None or timer_speed < 0:
            return {}
        return {"timer_speed": timer_speed}


class IthoDeviceInfoSensor(IthoEntity, SensorEntity):
    """Diagnostic sensor showing Itho device details."""

    _attr_name = "Itho device"
    _attr_icon = "mdi:information-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, device_info_coordinator)
        info = device_info_coordinator.data or {}
        self._attr_unique_id = f"{info.get('add-on_hwid', 'itho')}_itho_device"

    @property
    def native_value(self) -> str | None:
        """Return the Itho device type."""
        info = self._device_info_coordinator.data or {}
        return info.get("itho_devtype")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return Itho device details."""
        info = self._device_info_coordinator.data or {}
        attrs: dict[str, Any] = {}
        itho_fw = info.get("itho_fwversion")
        itho_hw = info.get("itho_hwversion")
        if itho_fw is not None:
            attrs["firmware"] = f"{itho_fw} (0x{itho_fw:02X})" if isinstance(itho_fw, int) else str(itho_fw)
        if itho_hw is not None:
            attrs["hardware"] = f"{itho_hw} (0x{itho_hw:02X})" if isinstance(itho_hw, int) else str(itho_hw)
        if "itho_deviceid" in info:
            attrs["device_id"] = info["itho_deviceid"]
        return attrs


# Per-remote capability -> sensor metadata. Mirrors the firmware's own MQTT
# discovery (HADiscovery.cpp) for received-RF sensor values. All values arrive
# in their final unit: the firmware converts temp/dewpoint/setpoint to degrees
# (IthoRemote::addCapabilities) since 2.5.0, so nothing is scaled here.
_REMOTE_CAP_SENSORS: dict[str, dict[str, Any]] = {
    "co2": {
        "name": "CO2", "unit": "ppm", "device_class": SensorDeviceClass.CO2,
        "state_class": SensorStateClass.MEASUREMENT, "scale": 1.0,
    },
    "temp": {
        "name": "Temperature", "unit": UnitOfTemperature.CELSIUS,
        "device_class": SensorDeviceClass.TEMPERATURE,
        "state_class": SensorStateClass.MEASUREMENT, "scale": 1.0,
    },
    "hum": {
        "name": "Humidity", "unit": PERCENTAGE,
        "device_class": SensorDeviceClass.HUMIDITY,
        "state_class": SensorStateClass.MEASUREMENT, "scale": 1.0,
    },
    "dewpoint": {
        "name": "Dew point", "unit": UnitOfTemperature.CELSIUS,
        "device_class": SensorDeviceClass.TEMPERATURE,
        "state_class": SensorStateClass.MEASUREMENT, "scale": 1.0,
    },
    "setpoint": {
        "name": "Setpoint", "unit": UnitOfTemperature.CELSIUS,
        "device_class": SensorDeviceClass.TEMPERATURE,
        "state_class": SensorStateClass.MEASUREMENT, "scale": 1.0,
    },
    "battery": {
        "name": "Battery", "unit": PERCENTAGE,
        "device_class": SensorDeviceClass.BATTERY,
        "state_class": SensorStateClass.MEASUREMENT, "scale": 1.0,
        "entity_category": EntityCategory.DIAGNOSTIC,
    },
    "pir": {
        "name": "Motion", "unit": None, "device_class": None,
        "state_class": None, "scale": 1.0, "icon": "mdi:motion-sensor",
    },
}

# Values each RF remote type can report, so their entities exist before the
# first value arrives. Mirrors the firmware (HADiscConfig::getAvailableSensorsForType).
_REMOTE_TYPE_CAPS: dict[int, tuple[str, ...]] = {
    0x1298: ("temp", "co2"),  # RFT CO2
    0x12A0: ("temp", "hum", "dewpoint", "battery"),  # RFT RV
    0x2E10: ("pir",),  # RFT PIR
}

# Special (non-measurement) per-remote sensors.
_REMOTE_LASTCMD_META: dict[str, Any] = {
    "name": "Last command", "unit": None, "device_class": None,
    "state_class": None, "scale": None, "icon": "mdi:console",
    "entity_category": EntityCategory.DIAGNOSTIC,
}
_REMOTE_TIME_META: dict[str, Any] = {
    "name": "Last command time", "unit": None,
    "device_class": SensorDeviceClass.TIMESTAMP, "state_class": None,
    "scale": None, "entity_category": EntityCategory.DIAGNOSTIC,
}


def _remote_is_empty(remote: dict[str, Any]) -> bool:
    """Match the firmware's isEmptySlot() check (all ID bytes zero)."""
    rid = remote.get("id") or [0, 0, 0]
    return all(b == 0 for b in rid[:3])


def _build_remote_sensors(
    remotes_coord: IthoRemotesCoordinator,
    device_coord: IthoDeviceInfoCoordinator,
    selected: set[str],
    known: set[str],
) -> list[SensorEntity]:
    """Create per-remote sensor entities for the selected remotes.

    `selected` holds "rf:<index>" / "vr:<index>" entries chosen in the
    setup/options flow. An RF remote gets the entities its type can report
    (unavailable until the add-on receives a value) plus any other capability
    present in the coordinator data; `known` tracks the ones already created
    so repeated calls only return newly-appearing ones. Empty slots are skipped.
    """
    out: list[SensorEntity] = []
    data = remotes_coord.data or {}

    def add(kind: str, index: int, cap_key: str, meta: dict[str, Any]) -> None:
        key = f"{kind}:{index}:{cap_key}"
        if key not in known:
            known.add(key)
            out.append(IthoRemoteSensor(remotes_coord, device_coord, kind, index, cap_key, meta))

    for kind in ("rf", "vr"):
        for remote in data.get(kind, []):
            if _remote_is_empty(remote):
                continue
            index = int(remote.get("index", 0))
            if f"{kind}:{index}" not in selected:
                continue
            caps = remote.get("capabilities")
            if not isinstance(caps, dict):
                caps = {}
            type_caps = _REMOTE_TYPE_CAPS.get(remote.get("remtype"), ()) if kind == "rf" else ()
            for cap_key, meta in _REMOTE_CAP_SENSORS.items():
                if cap_key in type_caps or caps.get(cap_key) is not None:
                    add(kind, index, cap_key, meta)
            if caps.get("lastcmdmsg") is not None or caps.get("lastcmd") is not None:
                add(kind, index, "lastcmdmsg", _REMOTE_LASTCMD_META)
            if caps.get("timestamp") is not None:
                add(kind, index, "timestamp", _REMOTE_TIME_META)
    return out


class IthoRemoteSensor(CoordinatorEntity[IthoRemotesCoordinator], SensorEntity):
    """A sensor for one capability of a single RF or virtual remote.

    Values come from the remotes coordinator (`/api/v2/remotes` and
    `/api/v2/vremotes`), whose per-remote `capabilities` object is populated
    from received RF frames (CO2, temperature, humidity, battery, last
    command, ...). Each remote is exposed as its own sub-device grouped under
    the main add-on device.
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: IthoRemotesCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
        kind: str,
        index: int,
        cap_key: str,
        meta: dict[str, Any],
    ) -> None:
        """Initialize a per-remote capability sensor."""
        super().__init__(coordinator)
        self._device_info_coordinator = device_info_coordinator
        self._kind = kind  # "rf" or "vr"
        self._index = index
        self._cap = cap_key
        self._scale = meta.get("scale")
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._remote_uid = f"{hwid}_{kind}_{index}"
        self._attr_unique_id = f"{self._remote_uid}_{cap_key}"
        self._attr_name = meta["name"]
        if meta.get("unit") is not None:
            self._attr_native_unit_of_measurement = meta["unit"]
        if meta.get("device_class") is not None:
            self._attr_device_class = meta["device_class"]
        if meta.get("state_class") is not None:
            self._attr_state_class = meta["state_class"]
        if meta.get("icon") is not None:
            self._attr_icon = meta["icon"]
        if meta.get("entity_category") is not None:
            self._attr_entity_category = meta["entity_category"]

    def _remote(self) -> dict[str, Any] | None:
        """Find this entity's remote in the coordinator's latest data."""
        data = self.coordinator.data or {}
        for r in data.get(self._kind, []):
            if r.get("index") == self._index:
                return r
        return None

    @property
    def device_info(self) -> DeviceInfo:
        """Expose each remote as its own sub-device under the add-on."""
        r = self._remote() or {}
        rname = r.get("name") or f"{self._index}"
        rtype = r.get("remtypename") or (
            "Virtual remote" if self._kind == "vr" else "RF remote"
        )
        rfunc = r.get("remfuncname") or ""
        return DeviceInfo(
            identifiers={(DOMAIN, self._remote_uid)},
            name=f"{rname} ({rtype})",
            manufacturer=MANUFACTURER,
            model=(f"{rfunc} remote").strip(),
            **via_addon(self._device_info_coordinator),
        )

    def _value_from_caps(self, caps: dict[str, Any]) -> Any:
        """Extract and normalize this sensor's value from a capabilities dict."""
        if self._cap == "lastcmdmsg":
            msg = caps.get("lastcmdmsg")
            if msg is None:
                code = caps.get("lastcmd")
                return None if code is None else str(code)
            # Strip the firmware's "Itho" prefix (IthoLow -> Low).
            if isinstance(msg, str) and msg.startswith("Itho"):
                return msg[4:]
            return msg
        val = caps.get(self._cap)
        if val is None:
            return None
        if self._cap == "timestamp":
            try:
                return datetime.fromtimestamp(int(val), tz=timezone.utc)
            except (TypeError, ValueError, OSError, OverflowError):
                return None
        if self._scale and self._scale != 1.0:
            try:
                return round(float(val) * self._scale, 2)
            except (TypeError, ValueError):
                return val
        return val

    @property
    def available(self) -> bool:
        """Available while the slot exists and this capability has a value."""
        if not super().available:
            return False
        r = self._remote()
        if r is None or _remote_is_empty(r):
            return False
        caps = r.get("capabilities")
        return isinstance(caps, dict) and self._value_from_caps(caps) is not None

    @property
    def native_value(self) -> Any:
        """Return the current value for this remote capability."""
        r = self._remote()
        if r is None:
            return None
        caps = r.get("capabilities")
        if not isinstance(caps, dict):
            return None
        return self._value_from_caps(caps)


def _build_rf_source_sensors(
    rf_coord: IthoRFStatusCoordinator,
    device_coord: IthoDeviceInfoCoordinator,
    status_coord: IthoStatusCoordinator,
    joined: set[str],
    known: set[str],
) -> list[SensorEntity]:
    """Create sensors for the values of joined RF devices not seen before.

    Values the device does not report ("not available") get no entity. The
    source a standalone setup already uses as its main device is skipped.
    """
    out: list[SensorEntity] = []
    main_source = status_coord.rf_source_name if status_coord.rf_standalone else None
    for source_id in joined:
        source = (rf_coord.data or {}).get(source_id)
        if not source or (main_source and source.get("name") == main_source):
            continue
        for key, value in (source.get("data") or {}).items():
            uid = f"{source_id}:{key}"
            if value == "not available" or uid in known:
                continue
            known.add(uid)
            description = KNOWN_SENSORS.get(key) or _description_from_key(key, value)
            if key in DIAGNOSTIC_KEYS:
                description = replace(description, entity_category=EntityCategory.DIAGNOSTIC)
            out.append(IthoRFSourceSensor(rf_coord, device_coord, source_id, description))
    return out


class IthoRFSourceSensor(CoordinatorEntity[IthoRFStatusCoordinator], SensorEntity):
    """A value received over RF from a device joined through an RF SEND remote."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: IthoRFStatusCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
        source_id: str,
        description: SensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._device_info_coordinator = device_info_coordinator
        self._source_id = source_id
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._device_uid = f"{hwid}_rfsource_{source_id.replace(':', '')}"
        self._attr_unique_id = f"{self._device_uid}_{description.key}"

    def _value(self) -> Any:
        """Return the current value, None when there is none."""
        source = (self.coordinator.data or {}).get(self._source_id) or {}
        value = (source.get("data") or {}).get(self.entity_description.key)
        return None if value == "not available" else value

    @property
    def device_info(self) -> DeviceInfo:
        """Expose the joined RF device as its own device under the add-on."""
        source = (self.coordinator.data or {}).get(self._source_id) or {}
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_uid)},
            name=source.get("name") or f"Itho {self._source_id}",
            manufacturer=MANUFACTURER,
            model=f"RF device {self._source_id}",
            **via_addon(self._device_info_coordinator),
        )

    @property
    def available(self) -> bool:
        """Available while the device reports this value."""
        return super().available and self._value() is not None

    @property
    def native_value(self) -> Any:
        """Return the value."""
        return self._value()


def _build_kwh_sensors(
    kwh_coord: IthoKwhMetersCoordinator,
    device_coord: IthoDeviceInfoCoordinator,
    known: set[str],
) -> list[SensorEntity]:
    """Create energy sensors for configured kWh meters that have answered.

    A counter that is still zero gets no entity (single-phase meters only fill
    the first one); it is added once it carries a value.
    """
    out: list[SensorEntity] = []
    for meter_id, meter in configured_kwh_meters(kwh_coord.data).items():
        if not meter.get("lastseen"):
            continue
        for counter in (1, 2, 3):
            key = f"e{counter}_kwh"
            uid = f"{meter_id}:{key}"
            if uid in known or (counter > 1 and not meter.get(key)):
                continue
            known.add(uid)
            out.append(IthoKwhMeterSensor(kwh_coord, device_coord, meter_id, counter))
        uid = f"{meter_id}:lastseen"
        if uid not in known:
            known.add(uid)
            out.append(IthoKwhMeterLastSeenSensor(kwh_coord, device_coord, meter_id))
    return out


class _IthoKwhMeterBase(CoordinatorEntity[IthoKwhMetersCoordinator]):
    """Entity of one RF kWh meter, exposed as its own device under the add-on."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: IthoKwhMetersCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
        meter_id: str,
    ) -> None:
        super().__init__(coordinator)
        self._device_info_coordinator = device_info_coordinator
        self._meter_id = meter_id
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._device_uid = f"{hwid}_kwhmeter_{meter_id.replace(',', '')}"

    def _meter(self) -> dict[str, Any]:
        return ((self.coordinator.data or {}).get("kwhmeters") or {}).get(self._meter_id) or {}

    @property
    def device_info(self) -> DeviceInfo:
        """One device per meter, named after the name given on the add-on."""
        name = self._meter().get("name") or f"kWh meter {self._meter_id}"
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_uid)},
            name=name,
            manufacturer=MANUFACTURER,
            model=f"RF kWh meter {self._meter_id}",
            **via_addon(self._device_info_coordinator),
        )

    @property
    def available(self) -> bool:
        """Available while the add-on lists the meter and has a reading."""
        return super().available and bool(self._meter().get("lastseen"))


class IthoKwhMeterSensor(_IthoKwhMeterBase, SensorEntity):
    """One energy counter of an RF kWh meter."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 3

    def __init__(
        self,
        coordinator: IthoKwhMetersCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
        meter_id: str,
        counter: int,
    ) -> None:
        super().__init__(coordinator, device_info_coordinator, meter_id)
        self._key = f"e{counter}_kwh"
        self._attr_unique_id = f"{self._device_uid}_{self._key}"
        self._attr_name = f"Energy E{counter}"

    @property
    def native_value(self) -> float | None:
        """Return the counter in kWh."""
        value = self._meter().get(self._key)
        return None if value is None else float(value)


class IthoKwhMeterLastSeenSensor(_IthoKwhMeterBase, SensorEntity):
    """Time of the last reply of an RF kWh meter."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_name = "Last reply"

    def __init__(
        self,
        coordinator: IthoKwhMetersCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
        meter_id: str,
    ) -> None:
        super().__init__(coordinator, device_info_coordinator, meter_id)
        self._attr_unique_id = f"{self._device_uid}_lastseen"

    @property
    def native_value(self) -> datetime | None:
        """Return the last reply time."""
        ts = self._meter().get("lastseen")
        if not ts:
            return None
        return datetime.fromtimestamp(int(ts), tz=timezone.utc)
