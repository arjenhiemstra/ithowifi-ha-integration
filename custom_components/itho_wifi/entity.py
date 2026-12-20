"""Base entity for IthoWiFi integration."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import IthoDeviceInfoCoordinator, IthoStatusCoordinator

# HA 2026.8 deprecated `via_device` (identifier tuple) for `via_device_id` (registry id);
# older HA rejects the `via_device_id` key in a DeviceInfo. The helper arrived with it.
_VIA_DEVICE_ID = hasattr(dr, "async_get_device_id_by_identifier")


def via_addon(device_info_coordinator: IthoDeviceInfoCoordinator) -> dict[str, Any]:
    """DeviceInfo fields that link a sub-device (remote, meter, Spider) to the add-on."""
    if _VIA_DEVICE_ID:
        main_id = getattr(device_info_coordinator, "main_device_id", None)
        return {"via_device_id": main_id} if main_id else {}
    hwid = (device_info_coordinator.data or {}).get("add-on_hwid", "unknown")
    return {"via_device": (DOMAIN, hwid)}


class IthoEntity(CoordinatorEntity[IthoStatusCoordinator]):
    """Base entity for IthoWiFi."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: IthoStatusCoordinator,
        device_info_coordinator: IthoDeviceInfoCoordinator,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._device_info_coordinator = device_info_coordinator

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return addon_device_info(self._device_info_coordinator.data, self.coordinator.api._host)


def addon_device_info(info: dict | None, host: str) -> DeviceInfo:
    """Device info of the add-on itself, shared by every entity on the main device."""
    info = info or {}
    itho_devtype = info.get("itho_devtype", "Unknown")
    itho_fw = info.get("itho_fwversion", "")
    itho_hw = info.get("itho_hwversion", "")
    addon_fw = info.get("add-on_fwversion", "")
    mac = info.get("add-on_hwid")
    connections = (
        {(dr.CONNECTION_NETWORK_MAC, dr.format_mac(mac))}
        if isinstance(mac, str) and mac.strip() and mac.strip().lower() != "unknown"
        else set()
    )

    # Model line: show Itho device details
    itho_details = itho_devtype
    if itho_fw or itho_hw:
        parts = []
        if itho_fw:
            parts.append(
                f"FW: {itho_fw} (0x{itho_fw:02X})" if isinstance(itho_fw, int)
                else f"FW: {itho_fw}"
            )
        if itho_hw:
            parts.append(
                f"HW: {itho_hw} (0x{itho_hw:02X})" if isinstance(itho_hw, int)
                else f"HW: {itho_hw}"
            )
        itho_details += " — " + ", ".join(parts)

    return DeviceInfo(
        identifiers={(DOMAIN, info.get("add-on_hwid", "unknown"))},
        connections=connections,
        name=f"Itho {itho_devtype}",
        manufacturer=MANUFACTURER,
        model=f"WiFi add-on for {itho_details}",
        sw_version=addon_fw,
        configuration_url=f"http://{host}",
    )
