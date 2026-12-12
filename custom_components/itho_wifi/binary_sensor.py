"""Binary sensor platform for IthoWiFi integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import wpu
from .const import DOMAIN, is_heatpump_device
from .coordinator import IthoDeviceInfoCoordinator, IthoStatusCoordinator, IthoWpuFaultsCoordinator
from .entity import IthoEntity, addon_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up IthoWiFi binary sensors."""
    data = hass.data[DOMAIN][entry.entry_id]
    device_coord: IthoDeviceInfoCoordinator = data["device_coordinator"]
    entities: list[BinarySensorEntity] = []
    if is_heatpump_device((device_coord.data or {}).get("itho_devtype")):
        entities.append(IthoWpuCompressorBinarySensor(data["status_coordinator"], device_coord))
        entities.append(IthoWpuElementBinarySensor(data["status_coordinator"], device_coord))
    faults_coord: IthoWpuFaultsCoordinator | None = data.get("wpu_faults_coordinator")
    if faults_coord is not None and faults_coord.supported:
        entities.append(IthoWpuFaultBinarySensor(faults_coord, device_coord))
    if entities:
        async_add_entities(entities)


def wpu_fault_attributes(data: dict[str, Any] | None) -> dict[str, Any]:
    """Return the fault lists as entity attributes, same shape as the MQTT discovery entities."""
    data = data or {}
    return {
        "active": data.get("active", []),
        "reported": data.get("reported", []),
        "list_version": data.get("list_version"),
        "age": data.get("age"),
    }


class IthoWpuFaultBinarySensor(CoordinatorEntity[IthoWpuFaultsCoordinator], BinarySensorEntity):
    """On while the heat pump reports at least one active fault."""

    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_name = "Fault"

    def __init__(
        self,
        coordinator: IthoWpuFaultsCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
    ) -> None:
        super().__init__(coordinator)
        self._device_info_coordinator = device_info_coordinator
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._attr_unique_id = f"{hwid}_wpu_fault"

    @property
    def device_info(self) -> DeviceInfo:
        """Same device as the other entities of the add-on."""
        return addon_device_info(self._device_info_coordinator.data, self.coordinator.api._host)

    @property
    def is_on(self) -> bool | None:
        """True on an active fault, None until the add-on has a reply from the unit."""
        state = (self.coordinator.data or {}).get("state")
        if state == "fault":
            return True
        if state == "ok":
            return False
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Active and reported faults with code and text."""
        return {"itho_key": "wpu_fault", **wpu_fault_attributes(self.coordinator.data)}


class _IthoWpuStatusBinarySensor(IthoEntity, BinarySensorEntity):
    """A boolean derived from the heat pump status, like the add-on's landing page does."""

    _key = ""

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
    ) -> None:
        super().__init__(coordinator, device_info_coordinator)
        hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "itho")
        self._attr_unique_id = f"{hwid}_wpu_{self._key}"
        self._attr_extra_state_attributes = {"itho_key": self._key}

    def _status(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get("status") or {}


class IthoWpuCompressorBinarySensor(_IthoWpuStatusBinarySensor):
    """Compressor running."""

    _key = "compressor"
    _attr_name = "Compressor"
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    @property
    def is_on(self) -> bool | None:
        return wpu.compressor_on(self._status())


class IthoWpuElementBinarySensor(_IthoWpuStatusBinarySensor):
    """Electric heating element on."""

    _key = "element"
    _attr_name = "Electric element"
    _attr_device_class = BinarySensorDeviceClass.POWER
    _attr_icon = "mdi:heating-coil"

    @property
    def is_on(self) -> bool | None:
        return wpu.element_on(self._status())
