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
from .coordinator import IthoDeviceInfoCoordinator, IthoStatusCoordinator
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
