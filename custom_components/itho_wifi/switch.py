"""Switch platform for IthoWiFi: heat pump manual operation (experimental)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .api import IthoWiFiApiError, IthoWiFiConnectionError
from .const import CONF_WPU_CONTROLS, DOMAIN, is_heatpump_device
from .coordinator import IthoDeviceInfoCoordinator, IthoStatusCoordinator
from .entity import IthoEntity
from . import wpu


@dataclass(frozen=True)
class WpuManualSwitch:
    """A 4030 manual operation switch: what to send for on and for off."""

    key: str
    name: str
    icon: str
    index: int
    on: tuple[int, int]  # (value, checked)
    off: tuple[int, int]
    status_key: str | None = None  # status value that reports the state, else assumed


# Indexes and values per the add-on wiki (Itho WPU heat pump support, manual control).
WPU_SWITCHES: tuple[WpuManualSwitch, ...] = (
    WpuManualSwitch("low_tariff", "Low tariff", "mdi:water-boiler", 15, (1, 1), (0, 0), "Tariff"),
    WpuManualSwitch("block_heating", "Block heating", "mdi:radiator-off", 30, (0, 1), (0, 0)),
    WpuManualSwitch("block_cooling", "Block cooling", "mdi:snowflake-off", 34, (0, 1), (1, 0)),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the heat pump switches when the experimental controls are enabled."""
    data = hass.data[DOMAIN][entry.entry_id]
    device_coord: IthoDeviceInfoCoordinator = data["device_coordinator"]
    if not is_heatpump_device((device_coord.data or {}).get("itho_devtype")):
        return
    if not entry.options.get(CONF_WPU_CONTROLS, False):
        return
    async_add_entities(
        IthoWpuManualSwitch(data["status_coordinator"], device_coord, desc) for desc in WPU_SWITCHES
    )


class IthoWpuManualSwitch(IthoEntity, SwitchEntity, RestoreEntity):
    """One manual operation override of the heat pump.

    The unit reports no state for most overrides, so the switch remembers what it sent
    (also across restarts); the unit itself ends manual operation after its
    "Max manual operation time" setting, which the switch cannot see.
    """

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
        desc: WpuManualSwitch,
    ) -> None:
        super().__init__(coordinator, device_info_coordinator)
        self._desc = desc
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._attr_unique_id = f"{hwid}_wpu_{desc.key}"
        self._attr_name = desc.name
        self._attr_icon = desc.icon
        self._attr_assumed_state = desc.status_key is None
        self._base_attributes = {"itho_key": f"wpu_{desc.key}", "manual_operation_index": desc.index}
        self._sent_on: bool | None = None

    async def async_added_to_hass(self) -> None:
        """Restore the last sent state."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in ("on", "off"):
            self._sent_on = last.state == "on"

    def _status(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get("status") or {}

    @property
    def is_on(self) -> bool | None:
        """Reported by the unit where it has a status value, else the last sent state."""
        if self._desc.status_key is not None:
            value = wpu.num(self._status().get(self._desc.status_key))
            if value is not None:
                return value > 0
        return self._sent_on

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The unit's manual operation flag, when it reports one."""
        attrs = dict(self._base_attributes)
        manual = wpu.num(self._status().get("Manual operation"))
        if manual is not None:
            attrs["manual_operation_active"] = manual > 0
        return attrs

    async def _send(self, on: bool) -> None:
        value, checked = self._desc.on if on else self._desc.off
        try:
            await self.coordinator.api.set_wpu_manual_control(self._desc.index, value, checked)
        except (IthoWiFiApiError, IthoWiFiConnectionError) as err:
            raise HomeAssistantError(f"{self._desc.name} failed: {err}") from err
        self._sent_on = on
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Send the override."""
        await self._send(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Release the override."""
        await self._send(False)
