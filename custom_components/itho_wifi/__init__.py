"""The IthoWiFi integration."""

from __future__ import annotations

import logging
from pathlib import Path

import aiohttp

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import IthoWiFiApi
from .entity import addon_device_info
from .repairs import async_check_spider_issues
from .const import (
    CONF_RF_SOURCE,
    CONF_RF_SOURCE_ID,
    CONF_WPU_CONTROLS,
    COOK_PRESETS,
    DOMAIN,
    TIMER_PRESETS,
    is_autotemp_device,
    is_demandflow_device,
    is_fan_device,
    is_heatpump_device,
    is_hru_device,
)

# Unique id suffixes of the entities on the add-on's device that only one device type gets.
HEATPUMP_ONLY_SUFFIXES = ("wpu_fault", "wpu_current_fault", "wpu_mode", "wpu_compressor", "wpu_element")
# The experimental heat pump controls, removed when the option is off
WPU_CONTROL_SUFFIXES = ("wpu_outside_temp", "wpu_low_tariff", "wpu_block_heating", "wpu_block_cooling")
# A trailing "*" matches every unique id with that prefix (the room sub-devices).
AUTOTEMP_ONLY_SUFFIXES = ("autotemp_room_warnings", "autotemp_overview", "autotemp_room_*")
DEMANDFLOW_ONLY_SUFFIXES = ("demandflow_status", "demandflow_plenum_co2", "demandflow_overview", "demandflow_zone_*")
FAN_ONLY_SUFFIXES = (
    "fan",
    "fan_demand",
    "timer_duration",
    "start_timer",
    "last_command",
    "timer_remaining",
    "low",
    "medium",
    "high",
    "auto",
    "autonight",
    *TIMER_PRESETS,
    *COOK_PRESETS,
)
from .coordinator import (
    IthoAutotempRoomsCoordinator,
    IthoDemandFlowZonesCoordinator,
    IthoDeviceInfoCoordinator,
    IthoKwhMetersCoordinator,
    IthoRemotesCoordinator,
    IthoRFStatusCoordinator,
    IthoSettingsCoordinator,
    IthoStatusCoordinator,
    IthoWpuFaultsCoordinator,
    joined_rf_source_ids,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.CLIMATE,
    Platform.FAN,
    Platform.SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SWITCH,
    Platform.UPDATE,
]


FRONTEND_URL = "/itho_wifi_frontend"
FRONTEND_FILES = ("itho-heatpump-card.js", "itho-autotemp-card.js", "itho-hru-card.js", "itho-demandflow-card.js")


async def _async_register_frontend(hass: HomeAssistant) -> None:
    """Serve the integration's Lovelace cards and load them in the frontend, once per start."""
    if hass.data.get(f"{DOMAIN}_frontend"):
        return
    hass.data[f"{DOMAIN}_frontend"] = True
    folder = Path(__file__).parent / "frontend"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(FRONTEND_URL, str(folder), cache_headers=False)]
    )
    version = await _async_version(hass)
    for name in FRONTEND_FILES:
        add_extra_js_url(hass, f"{FRONTEND_URL}/{name}?v={version}")


async def _async_version(hass: HomeAssistant) -> str:
    """Integration version from the manifest, for cache busting of the frontend files."""
    from homeassistant.loader import async_get_integration

    integration = await async_get_integration(hass, DOMAIN)
    return str(integration.version or "0")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up IthoWiFi from a config entry."""
    await _async_register_frontend(hass)
    host = entry.data[CONF_HOST]
    username = entry.data.get(CONF_USERNAME)
    password = entry.data.get(CONF_PASSWORD)

    session = async_get_clientsession(hass)
    api = IthoWiFiApi(host, session, username, password)

    # Create coordinators — device info first to detect standalone mode
    device_coordinator = IthoDeviceInfoCoordinator(hass, api)
    await device_coordinator.async_config_entry_first_refresh()

    # Register the add-on's own device first: the sub-devices (remotes, RF devices,
    # kWh meters, Spiders) link to it by registry id.
    addon_info = addon_device_info(device_coordinator.data, host)
    # DeviceInfo is a dataclass in newer HA, a dict before; both unpack via a dict.
    addon_fields = addon_info.as_dict() if hasattr(addon_info, "as_dict") else addon_info
    main_device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, **addon_fields
    )
    device_coordinator.main_device_id = main_device.id

    # Entities of another device type (the add-on moved, or the type was unknown at the
    # first setup) are removed instead of lingering as unavailable.
    devtype = device_coordinator.data.get("itho_devtype")
    stale: list[str] = []
    if not is_fan_device(devtype):
        stale += FAN_ONLY_SUFFIXES
    if not is_heatpump_device(devtype):
        stale += HEATPUMP_ONLY_SUFFIXES
    if not is_autotemp_device(devtype):
        stale += AUTOTEMP_ONLY_SUFFIXES
    if not is_hru_device(devtype) and device_coordinator.data.get("itho_rf_standalone", 0) != 1:
        stale += ("hru_overview",)
    if not is_demandflow_device(devtype):
        stale += DEMANDFLOW_ONLY_SUFFIXES
    if not is_heatpump_device(devtype) or not entry.options.get(CONF_WPU_CONTROLS, False):
        stale += WPU_CONTROL_SUFFIXES
    _remove_stale_entities(
        hass, entry, device_coordinator.data.get("add-on_hwid", "itho"), stale, main_device.id
    )

    rf_standalone = (
        device_coordinator.data.get("itho_rf_standalone", 0) == 1
        or device_coordinator.data.get("itho_devtype") in ("Unknown", "Unkown device type", "Generic Itho device")
    )
    rf_source_name = entry.options.get(CONF_RF_SOURCE)
    rf_source_id = entry.options.get(CONF_RF_SOURCE_ID)

    # Use RF commands when in standalone mode or RF CO2 control interface
    use_rf_commands = (
        rf_standalone
        or device_coordinator.data.get("itho_control_interface", 0) == 1
    )

    _LOGGER.debug(
        "IthoWiFi setup: use_rf_commands=%s rf_standalone=%s "
        "itho_devtype=%r itho_rf_standalone=%r itho_control_interface=%r "
        "deviceinfo=%r",
        use_rf_commands,
        rf_standalone,
        device_coordinator.data.get("itho_devtype"),
        device_coordinator.data.get("itho_rf_standalone"),
        device_coordinator.data.get("itho_control_interface"),
        device_coordinator.data,
    )

    status_coordinator = IthoStatusCoordinator(
        hass,
        api,
        rf_standalone=rf_standalone,
        rf_source_name=rf_source_name,
        rf_source_id=rf_source_id,
    )
    status_coordinator.use_rf_commands = use_rf_commands
    await status_coordinator.async_config_entry_first_refresh()

    # Remotes coordinator drives per-remote fan entities. First refresh is
    # allowed to fail (empty data) — this is an additive feature and the
    # main fan / sensors / update entity should still work even if the
    # remotes endpoint is unreachable.
    remotes_coordinator = IthoRemotesCoordinator(hass, api)
    try:
        await remotes_coordinator.async_config_entry_first_refresh()
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Initial remotes fetch failed: %s", err)

    # Sensors of a device joined through an RF SEND remote (e.g. an HRU next to
    # a WPU on I2C). First fetch here so its entities exist right after setup.
    rfstatus_coordinator = IthoRFStatusCoordinator(hass, api)
    if joined_rf_source_ids(remotes_coordinator.data):
        await rfstatus_coordinator.async_refresh()

    # RF kWh meters (Itho/Klimaatgarant) the add-on polls over RF. First fetch
    # may fail (older firmware, no RF module): the entities then simply stay away.
    kwh_coordinator = IthoKwhMetersCoordinator(hass, api)
    try:
        await kwh_coordinator.async_refresh()
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Initial kWh meters fetch failed: %s", err)

    # Heat pump faults (firmware 3.4.0 or newer). Only on a heat pump: the endpoint
    # answers with a failure on any other unit. First fetch may fail (older
    # firmware): the entities then simply stay away.
    wpu_faults_coordinator: IthoWpuFaultsCoordinator | None = None
    if is_heatpump_device(device_coordinator.data.get("itho_devtype")):
        wpu_faults_coordinator = IthoWpuFaultsCoordinator(hass, api)
        try:
            await wpu_faults_coordinator.async_refresh()
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Initial heat pump faults fetch failed: %s", err)

    # Autotemp room configuration (firmware 3.4.0 or newer): one sub-device per room.
    rooms_coordinator: IthoAutotempRoomsCoordinator | None = None
    if is_autotemp_device(devtype):
        rooms_coordinator = IthoAutotempRoomsCoordinator(hass, api)
        try:
            await rooms_coordinator.async_refresh()
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Initial Autotemp rooms fetch failed: %s", err)

    # DemandFlow / QualityFlow zones (firmware 3.4.0-beta3 or newer): one sub-device per zone.
    zones_coordinator: IthoDemandFlowZonesCoordinator | None = None
    if is_demandflow_device(devtype):
        zones_coordinator = IthoDemandFlowZonesCoordinator(hass, api)
        try:
            await zones_coordinator.async_refresh()
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Initial DemandFlow zones fetch failed: %s", err)

    # Itho settings activated for writing on the add-on (firmware 3.4.0-beta2): numbers per setting.
    settings_coordinator = IthoSettingsCoordinator(hass, api)
    try:
        await settings_coordinator.async_refresh()
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Initial settings fetch failed: %s", err)

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "api": api,
        "status_coordinator": status_coordinator,
        "device_coordinator": device_coordinator,
        "remotes_coordinator": remotes_coordinator,
        "rfstatus_coordinator": rfstatus_coordinator,
        "kwh_coordinator": kwh_coordinator,
        "settings_coordinator": settings_coordinator,
    }
    if wpu_faults_coordinator is not None:
        hass.data[DOMAIN][entry.entry_id]["wpu_faults_coordinator"] = wpu_faults_coordinator
    if rooms_coordinator is not None:
        hass.data[DOMAIN][entry.entry_id]["autotemp_rooms_coordinator"] = rooms_coordinator
    if zones_coordinator is not None:
        hass.data[DOMAIN][entry.entry_id]["demandflow_zones_coordinator"] = zones_coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Offer Itho Spider thermostats the add-on knows about as climate entities
    # (a fixable Repairs issue per Spider not added yet), now and on every poll.
    async_check_spider_issues(hass, entry, remotes_coordinator.data)
    entry.async_on_unload(
        remotes_coordinator.async_add_listener(
            lambda: async_check_spider_issues(hass, entry, remotes_coordinator.data)
        )
    )

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    return True


def _remove_stale_entities(
    hass: HomeAssistant, entry: ConfigEntry, hwid: str, suffixes: list[str], keep_device_id: str
) -> None:
    """Drop registry entries whose unique id is hwid plus one of the suffixes.

    Sub-devices (a trailing "*" suffix) that end up without entities are dropped too.
    """
    if not suffixes:
        return
    registry = er.async_get(hass)
    exact = {f"{hwid}_{s}" for s in suffixes if not s.endswith("*")}
    prefixes = tuple(f"{hwid}_{s[:-1]}" for s in suffixes if s.endswith("*"))
    devices: set[str] = set()
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        uid = reg_entry.unique_id or ""
        if uid in exact or (prefixes and uid.startswith(prefixes)):
            _LOGGER.debug("Removing %s: not for this device type", reg_entry.entity_id)
            if reg_entry.device_id:
                devices.add(reg_entry.device_id)
            registry.async_remove(reg_entry.entity_id)
    dev_reg = dr.async_get(hass)
    for device_id in devices:
        if device_id != keep_device_id and not er.async_entries_for_device(
            registry, device_id, include_disabled_entities=True
        ):
            dev_reg.async_remove_device(device_id)


async def _async_update_listener(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(
        entry, PLATFORMS
    ):
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok
