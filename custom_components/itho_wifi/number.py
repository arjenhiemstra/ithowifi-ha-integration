"""Number platform for IthoWiFi integration."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode, RestoreNumber
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import IthoWiFiApiError, IthoWiFiConnectionError
from .const import CONF_WPU_CONTROLS, DOMAIN, is_demandflow_device, is_fan_device, is_heatpump_device
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import IthoDeviceInfoCoordinator, IthoSettingsCoordinator, IthoStatusCoordinator
from .entity import addon_device_info
from . import wpu
from .entity import IthoEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up IthoWiFi number entities for fan demand."""
    data = hass.data[DOMAIN][entry.entry_id]
    status_coord: IthoStatusCoordinator = data["status_coordinator"]
    device_coord: IthoDeviceInfoCoordinator = data["device_coordinator"]

    devtype = (device_coord.data or {}).get("itho_devtype")
    if is_heatpump_device(devtype) and entry.options.get(CONF_WPU_CONTROLS, False):
        async_add_entities([IthoWpuOutsideTempNumber(status_coord, device_coord)])

    # Itho settings the add-on has activated for writing: one number per setting, created as
    # the list is read and removed again when a setting leaves the list.
    settings_coord: IthoSettingsCoordinator | None = data.get("settings_coordinator")
    if settings_coord is not None and settings_coord.supported:
        known_settings: dict[int, str] = {}

        @callback
        def _sync_setting_numbers() -> None:
            new = _build_setting_numbers(hass, entry, settings_coord, device_coord, known_settings)
            if new:
                async_add_entities(new)

        entry.async_on_unload(settings_coord.async_add_listener(_sync_setting_numbers))
        _sync_setting_numbers()
    if not is_fan_device(devtype) or is_demandflow_device(devtype):
        # Heatpump / AutoTemp / DemandFlow devices have no fan demand. Drop the
        # entity an older version created on a DemandFlow.
        hwid = (device_coord.data or {}).get("add-on_hwid", "itho")
        registry = er.async_get(hass)
        entity_id = registry.async_get_entity_id("number", DOMAIN, f"{hwid}_fan_demand")
        if entity_id:
            registry.async_remove(entity_id)
        return

    entities: list[NumberEntity] = [
        IthoFanDemandNumber(status_coord, device_coord),
        IthoTimerDurationNumber(status_coord, device_coord, data),
    ]

    async_add_entities(entities)


TIMER_DURATION_KEY = "timer_duration"
TIMER_DURATION_DEFAULT = 15


class IthoTimerDurationNumber(IthoEntity, RestoreNumber):
    """Minutes for the "Start timer" button (firmware 3.4.0+).

    Stored in hass.data for the entry so the button can read it; restored
    across restarts. Nothing is sent to the add-on when the value changes.
    """

    _attr_name = "Timer duration"
    _attr_icon = "mdi:timer-cog-outline"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = 1
    _attr_native_max_value = 255
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "min"
    _attr_mode = NumberMode.BOX

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
        entry_data: dict[str, Any],
    ) -> None:
        """Initialize the number."""
        super().__init__(coordinator, device_info_coordinator)
        self._entry_data = entry_data
        info = device_info_coordinator.data or {}
        self._attr_unique_id = f"{info.get('add-on_hwid', 'itho')}_timer_duration"
        self._value = TIMER_DURATION_DEFAULT

    async def async_added_to_hass(self) -> None:
        """Restore the last value."""
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            self._value = int(last.native_value)
        self._entry_data[TIMER_DURATION_KEY] = self._value

    @property
    def native_value(self) -> float:
        """Return the duration in minutes."""
        return self._value

    async def async_set_native_value(self, value: float) -> None:
        """Store the duration."""
        self._value = int(value)
        self._entry_data[TIMER_DURATION_KEY] = self._value
        self.async_write_ha_state()


class IthoFanDemandNumber(IthoEntity, NumberEntity):
    """Number entity for setting fan demand percentage."""

    _attr_name = "Fan demand"
    _attr_icon = "mdi:fan"
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "%"
    _attr_mode = NumberMode.SLIDER

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
    ) -> None:
        """Initialize the number entity."""
        super().__init__(coordinator, device_info_coordinator)
        info = device_info_coordinator.data or {}
        self._attr_unique_id = (
            f"{info.get('add-on_hwid', 'itho')}_fan_demand"
        )

    @property
    def native_value(self) -> float | None:
        """Return the current fan speed as percentage."""
        if self.coordinator.data is None:
            return None
        # currentspeed wins when the add-on drives the speed (see fan.percentage)
        speed = self.coordinator.data.get("speed", {}).get("currentspeed")
        if speed:
            return min(round(speed / 2.55), 100)
        # Speed status from ithostatus (works when PWM2I2C is off)
        status = self.coordinator.data.get("status", {})
        val = status.get("Speed status")
        if val is not None and val != "not available":
            return min(round(float(val)), 100)
        return None if speed is None else 0

    async def async_set_native_value(self, value: float) -> None:
        """Set the fan demand. Tries RF demand first, falls back to speed."""
        try:
            await self.coordinator.api.send_rf_command("auto")
            demand = int(value * 2)  # 0-100% → 0-200 demand
            await self.coordinator.api.send_rf_demand(demand)
        except Exception:
            import math
            speed = math.ceil(value * 2.55)
            await self.coordinator.api.set_speed(speed)
        await self.coordinator.async_request_refresh()


class IthoWpuOutsideTempNumber(IthoEntity, RestoreNumber):
    """Outside temperature sent to the heat pump (CE30), for units without an outdoor sensor.

    Experimental. The add-on's settings API must be enabled. The value shown is the last one
    sent from Home Assistant; the unit's own reading is the "Outside temp" sensor.
    """

    _attr_name = "Outside temperature"
    _attr_icon = "mdi:thermometer-lines"
    _attr_native_min_value = -30.0
    _attr_native_max_value = 50.0
    _attr_native_step = 0.5
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_mode = NumberMode.BOX
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
    ) -> None:
        super().__init__(coordinator, device_info_coordinator)
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._attr_unique_id = f"{hwid}_wpu_outside_temp"
        self._attr_native_value = None

    async def async_added_to_hass(self) -> None:
        """Restore the last value sent."""
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            self._attr_native_value = last.native_value

    async def async_set_native_value(self, value: float) -> None:
        """Send the temperature to the heat pump."""
        try:
            await self.coordinator.api.set_wpu_outside_temp(round(value, 2))
        except (IthoWiFiApiError, IthoWiFiConnectionError) as err:
            raise HomeAssistantError(f"Setting the outside temperature failed: {err}") from err
        self._attr_native_value = value
        self.async_write_ha_state()


def _setting_uid(hwid: str, label: str) -> str:
    """Unique id of a setting number: by label, so it survives a shift of the index."""
    return f"{hwid}_setting_{wpu.slug(label)}"


def _build_setting_numbers(
    hass: HomeAssistant,
    entry: ConfigEntry,
    settings_coord: IthoSettingsCoordinator,
    device_coord: IthoDeviceInfoCoordinator,
    known: dict[int, str],
) -> list[NumberEntity]:
    """Numbers for activated settings with a read value; drop numbers of settings no longer activated."""
    hwid = (device_coord.data or {}).get("add-on_hwid", "itho")
    data = settings_coord.data or {}
    settings: dict[int, dict[str, Any]] = data.get("settings") or {}
    registry = er.async_get(hass)
    wanted = {_setting_uid(hwid, s["label"]) for s in settings.values() if s.get("label")}
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        uid = reg_entry.unique_id or ""
        if reg_entry.domain == "number" and uid.startswith(f"{hwid}_setting_") and uid not in wanted:
            registry.async_remove(reg_entry.entity_id)
    for index in list(known):
        if index not in settings:
            del known[index]
    out: list[NumberEntity] = []
    for index, setting in settings.items():
        label = setting.get("label")
        if not label or setting.get("current") is None or index in known:
            continue
        known[index] = label
        out.append(IthoSettingNumber(settings_coord, device_coord, index, label))
    return out


class IthoSettingNumber(CoordinatorEntity[IthoSettingsCoordinator], NumberEntity):
    """One Itho setting the add-on allows to be written, with the unit's range."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:tune-variant"

    def __init__(
        self,
        coordinator: IthoSettingsCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
        index: int,
        label: str,
    ) -> None:
        super().__init__(coordinator)
        self._device_info_coordinator = device_info_coordinator
        self._index = index
        self._label = label
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._attr_unique_id = _setting_uid(hwid, label)
        title, unit = label, None
        a, b = label.rfind("("), label.rfind(")")
        if a > 0 and b > a:
            title, unit = label[:a].strip(), label[a + 1 : b]
        self._attr_name = title
        if unit:
            self._attr_native_unit_of_measurement = {"degC": "°C", "°C": "°C", "sec": "s", "min": "min", "Amp": "A"}.get(unit, unit)
        self._attr_extra_state_attributes = {"itho_key": f"setting_{index}", "setting_index": index, "setting_label": label}

    def _setting(self) -> dict[str, Any]:
        return ((self.coordinator.data or {}).get("settings") or {}).get(self._index) or {}

    @property
    def device_info(self) -> DeviceInfo:
        """Same device as the other entities of the add-on."""
        return addon_device_info(self._device_info_coordinator.data, self.coordinator.api._host)

    @property
    def available(self) -> bool:
        """Available while the setting is activated and has been read."""
        return super().available and self._setting().get("current") is not None

    @property
    def native_min_value(self) -> float:
        value = self._setting().get("minimum")
        return float(value) if value is not None else 0.0

    @property
    def native_max_value(self) -> float:
        value = self._setting().get("maximum")
        return float(value) if value is not None else 65535.0

    @property
    def native_step(self) -> float:
        """Whole steps unless the unit reports a decimal somewhere."""
        s = self._setting()
        values = [s.get(k) for k in ("current", "minimum", "maximum")]
        return 0.1 if any(isinstance(v, float) and v != int(v) for v in values) else 1.0

    @property
    def native_value(self) -> float | None:
        value = self._setting().get("current")
        return None if value is None else float(value)

    async def async_set_native_value(self, value: float) -> None:
        """Write the setting through the add-on (validated against the activated list there)."""
        try:
            await self.coordinator.api.set_setting(self._index, value)
        except (IthoWiFiApiError, IthoWiFiConnectionError) as err:
            raise HomeAssistantError(f"Writing {self._label} failed: {err}") from err
        await self.coordinator.async_refresh_setting(self._index)
