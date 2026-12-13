"""Data coordinator for IthoWiFi integration."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any, TypeVar

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import IthoWiFiApi, IthoWiFiApiError, IthoWiFiConnectionError, IthoWiFiNotFoundError
from .const import (
    DOMAIN,
    UPDATE_INTERVAL_DEVICEINFO,
    UPDATE_INTERVAL_KWHMETERS,
    UPDATE_INTERVAL_REMOTES,
    UPDATE_INTERVAL_STATUS,
    UPDATE_INTERVAL_WPU_FAULTS,
    UPDATE_INTERVAL_AUTOTEMP_ROOMS,
    UPDATE_INTERVAL_AUTOTEMP_ROOMS_READING,
    UPDATE_INTERVAL_DEMANDFLOW_ZONES,
    UPDATE_INTERVAL_SETTINGS,
)

_LOGGER = logging.getLogger(__name__)

REMFUNC_SEND = 5

# Failed polls in a row before entities go unavailable; until then the last data stays.
MAX_FAILED_POLLS = 3

_DataT = TypeVar("_DataT")


class IthoCoordinator(DataUpdateCoordinator[_DataT]):
    """Coordinator that keeps its last data when a poll fails on a weak connection."""

    _failed_polls = 0

    async def _async_fetch(self) -> _DataT:
        raise NotImplementedError

    async def _async_update_data(self) -> _DataT:
        try:
            data = await self._async_fetch()
        except UpdateFailed as err:
            self._failed_polls += 1
            if (
                isinstance(err.__cause__, IthoWiFiConnectionError)
                and self.data is not None
                and self._failed_polls < MAX_FAILED_POLLS
            ):
                _LOGGER.debug("%s: %s, keeping last data", self.name, err)
                return self.data
            raise
        self._failed_polls = 0
        return data


class IthoStatusCoordinator(IthoCoordinator[dict[str, Any]]):
    """Coordinator for frequent status updates (speed, sensors)."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: IthoWiFiApi,
        rf_standalone: bool = False,
        rf_source_name: str | None = None,
        rf_source_id: str | None = None,
    ) -> None:
        """Initialize the status coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_status",
            update_interval=timedelta(seconds=UPDATE_INTERVAL_STATUS),
        )
        self.api = api
        self.rf_standalone = rf_standalone
        self.rf_source_name = rf_source_name
        self.rf_source_id = rf_source_id
        self.use_rf_commands = False  # set by __init__.py
        self.ota_in_progress = False

    async def _async_fetch(self) -> dict[str, Any]:
        """Fetch status data from the device."""
        if self.ota_in_progress:
            return self.data or {}
        try:
            speed_data = await self.api.get_speed()
            lastcmd_data = await self.api.get_lastcmd()

            if self.rf_standalone and (self.rf_source_id or self.rf_source_name):
                # Entries from before rf_source_id only have the name
                status_data = await self.api.get_rfstatus(
                    name=self.rf_source_name, source_id=self.rf_source_id
                )
            else:
                status_data = await self.api.get_status()

            return {
                "speed": speed_data,
                "status": status_data,
                "lastcmd": lastcmd_data,
            }
        except IthoWiFiConnectionError as err:
            raise UpdateFailed(f"Connection error: {err}") from err
        except IthoWiFiApiError as err:
            raise UpdateFailed(f"API error: {err}") from err


class IthoDeviceInfoCoordinator(IthoCoordinator[dict[str, Any]]):
    """Coordinator for infrequent device info updates."""

    def __init__(self, hass: HomeAssistant, api: IthoWiFiApi) -> None:
        """Initialize the device info coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_deviceinfo",
            update_interval=timedelta(seconds=UPDATE_INTERVAL_DEVICEINFO),
        )
        self.api = api
        self.ota_in_progress = False
        self.main_device_id: str | None = None  # registry id of the add-on's device

    async def _async_fetch(self) -> dict[str, Any]:
        """Fetch device info from the device."""
        if self.ota_in_progress:
            return self.data or {}
        try:
            return await self.api.get_deviceinfo()
        except IthoWiFiConnectionError as err:
            raise UpdateFailed(f"Connection error: {err}") from err
        except IthoWiFiApiError as err:
            raise UpdateFailed(f"API error: {err}") from err


class IthoRemotesCoordinator(IthoCoordinator[dict[str, Any]]):
    """Coordinator for per-remote state (RF + virtual) used by per-remote fans.

    Polls /api/v2/remotes and /api/v2/vremotes and stores the result as
    {"rf": [...], "vr": [...]} with each entry being a dict with index,
    name, remtype, remtypename, remfunc, remfuncname, last_cmd, and
    isEmptySlot (computed locally).
    """

    def __init__(self, hass: HomeAssistant, api: IthoWiFiApi) -> None:
        """Initialize the remotes coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_remotes",
            update_interval=timedelta(seconds=UPDATE_INTERVAL_REMOTES),
        )
        self.api = api
        # True if the firmware exposes /api/v2/vremotes. Older firmware
        # (<3.1.0-beta3) exists but returned an empty object and doesn't
        # populate last_cmd. On 404, the coordinator keeps its last data
        # and stops polling the missing endpoint.
        self.vremotes_available: bool = True

    # Set to True by IthoFirmwareUpdate while an OTA install is in
    # progress. All coordinators check this and skip their update cycle
    # to avoid heap-exhaustion crashes on the device during download.
    ota_in_progress: bool = False

    async def _async_fetch(self) -> dict[str, Any]:
        """Fetch both remote lists from the device."""
        if self.ota_in_progress:
            return self.data or {"rf": [], "vr": []}

        rf_list: list[dict[str, Any]] = []
        vr_list: list[dict[str, Any]] = []

        try:
            rf_list = await self.api.get_remotes()
        except IthoWiFiNotFoundError:
            rf_list = []
        except IthoWiFiConnectionError as err:
            raise UpdateFailed(f"Connection error: {err}") from err
        except IthoWiFiApiError as err:
            raise UpdateFailed(f"API error: {err}") from err

        if self.vremotes_available:
            try:
                vr_list = await self.api.get_vremotes()
            except IthoWiFiNotFoundError:
                self.vremotes_available = False
            except IthoWiFiConnectionError as err:
                raise UpdateFailed(f"Connection error: {err}") from err
            except IthoWiFiApiError:
                # Tolerate a transient vremotes failure — keep rf data.
                pass

        return {"rf": rf_list, "vr": vr_list}


def joined_rf_source_ids(remotes_data: dict[str, Any] | None) -> set[str]:
    """Return the RF status source ids of devices joined through an RF SEND remote.

    A successful join stores the target's id as the remote's `destid`, and the
    add-on tracks that target as an RF status source with the same id.
    """
    ids: set[str] = set()
    for remote in (remotes_data or {}).get("rf", []):
        if remote.get("remfunc") != REMFUNC_SEND:
            continue
        dest = remote.get("destid") or [0, 0, 0]
        if len(dest) == 3 and any(dest):
            ids.add(f"{dest[0]:02X}:{dest[1]:02X}:{dest[2]:02X}")
    return ids


class IthoRFStatusCoordinator(IthoCoordinator[dict[str, dict[str, Any]]]):
    """Polls /api/v2/rfstatus for devices joined through an RF SEND remote.

    Data is keyed by source id. A coordinator only polls while it has
    listeners, so this adds no requests without such a device.
    """

    def __init__(self, hass: HomeAssistant, api: IthoWiFiApi) -> None:
        """Initialize the RF status coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_rfstatus",
            update_interval=timedelta(seconds=UPDATE_INTERVAL_STATUS),
        )
        self.api = api
        self.ota_in_progress = False

    async def _async_fetch(self) -> dict[str, dict[str, Any]]:
        """Fetch the tracked RF status sources."""
        if self.ota_in_progress:
            return self.data or {}
        try:
            rfstatus = await self.api.get_rfstatus()
        except (IthoWiFiConnectionError, IthoWiFiApiError) as err:
            raise UpdateFailed(f"RF status error: {err}") from err
        return {src["id"]: src for src in rfstatus.get("sources", []) if src.get("id")}


class IthoKwhMetersCoordinator(IthoCoordinator[dict[str, Any]]):
    """Polls /api/v2/kwhmeters: the RF kWh meters the add-on reads (firmware 3.4.0 or newer).

    Data: {"enabled": 0|1, "interval": s, "kwhmeters": {id: {id, name, e1_kwh, e2_kwh,
    e3_kwh, lastseen, frames, configured}}}. Older firmware has no endpoint: the
    coordinator then reports `supported = False` and stays idle.
    """

    def __init__(self, hass: HomeAssistant, api: IthoWiFiApi) -> None:
        """Initialize the kWh meters coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_kwhmeters",
            update_interval=timedelta(seconds=UPDATE_INTERVAL_KWHMETERS),
        )
        self.api = api
        self.ota_in_progress = False
        self.supported = True

    async def _async_fetch(self) -> dict[str, Any]:
        """Fetch the kWh meters."""
        if self.ota_in_progress:
            return self.data or {}
        try:
            data = await self.api.get_kwhmeters()
        except IthoWiFiNotFoundError:
            self.supported = False
            self.update_interval = None
            return {}
        except (IthoWiFiConnectionError, IthoWiFiApiError) as err:
            raise UpdateFailed(f"kWh meters error: {err}") from err
        return data or {}


class IthoWpuFaultsCoordinator(IthoCoordinator[dict[str, Any]]):
    """Polls /api/v2/wpu/faults on a heat pump (firmware 3.4.0 or newer).

    Data: {"state": "ok"|"fault"|"unknown", "fault": text, "active": [{code, text}],
    "reported": [{code, text}], "list_version": n, "age": s}. Older firmware has no
    endpoint: the coordinator then reports `supported = False` and stays idle.
    """

    def __init__(self, hass: HomeAssistant, api: IthoWiFiApi) -> None:
        """Initialize the heat pump faults coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_wpufaults",
            update_interval=timedelta(seconds=UPDATE_INTERVAL_WPU_FAULTS),
        )
        self.api = api
        self.ota_in_progress = False
        self.supported = True

    async def _async_fetch(self) -> dict[str, Any]:
        """Fetch the heat pump faults."""
        if self.ota_in_progress:
            return self.data or {}
        try:
            data = await self.api.get_wpu_faults()
        except IthoWiFiNotFoundError:
            self.supported = False
            self.update_interval = None
            return {}
        except IthoWiFiConnectionError as err:
            raise UpdateFailed(f"Connection error: {err}") from err
        except IthoWiFiApiError as err:
            # "status busy" while the add-on reads the unit: keep the last faults
            if self.data:
                _LOGGER.debug("%s: %s, keeping last data", self.name, err)
                return self.data
            raise UpdateFailed(f"Heat pump faults error: {err}") from err
        return data or {}


class IthoAutotempRoomsCoordinator(IthoCoordinator[dict[str, Any]]):
    """Polls /api/v2/autotemp/rooms on an Autotemp (firmware 3.4.0 or newer).

    The add-on reads the room configuration from the unit once and serves it from its
    cache; the first poll asks for that read when it has not happened yet and polls
    faster until it is done. Older firmware has no endpoint: `supported = False`.
    """

    def __init__(self, hass: HomeAssistant, api: IthoWiFiApi) -> None:
        """Initialize the Autotemp rooms coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_autotemp_rooms",
            update_interval=timedelta(seconds=UPDATE_INTERVAL_AUTOTEMP_ROOMS),
        )
        self.api = api
        self.ota_in_progress = False
        self.supported = True
        self._refresh_requested = False

    async def _async_fetch(self) -> dict[str, Any]:
        """Fetch the room configuration, starting a read on the add-on when needed."""
        if self.ota_in_progress:
            return self.data or {}
        try:
            data = await self.api.get_autotemp_rooms()
            state = data.get("state")
            if state == "none" and not self._refresh_requested:
                self._refresh_requested = True
                try:
                    await self.api.refresh_autotemp_rooms()
                except IthoWiFiApiError as err:  # 409: a read is already running
                    _LOGGER.debug("%s: refresh not started: %s", self.name, err)
                state = "reading"
        except IthoWiFiNotFoundError:
            self.supported = False
            self.update_interval = None
            return {}
        except IthoWiFiConnectionError as err:
            raise UpdateFailed(f"Connection error: {err}") from err
        except IthoWiFiApiError as err:
            if self.data:
                _LOGGER.debug("%s: %s, keeping last data", self.name, err)
                return self.data
            raise UpdateFailed(f"Autotemp rooms error: {err}") from err
        self.update_interval = timedelta(
            seconds=UPDATE_INTERVAL_AUTOTEMP_ROOMS_READING
            if state in ("none", "reading")
            else UPDATE_INTERVAL_AUTOTEMP_ROOMS
        )
        return data or {}


def autotemp_rooms(data: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Rooms with valves from a finished read, empty while reading or unsupported."""
    if not data or data.get("state") not in ("ok", "partial"):
        return []
    return [r for r in data.get("rooms") or [] if isinstance(r, dict) and r.get("letter") and r.get("n")]


class IthoDemandFlowZonesCoordinator(IthoCoordinator[dict[str, Any]]):
    """Polls /api/v2/demandflow/zones on a DemandFlow / QualityFlow (firmware 3.4.0-beta3 or newer).

    The add-on serves the zones from its status cache, no I2C traffic. Older firmware has
    no endpoint: `supported = False`.
    """

    def __init__(self, hass: HomeAssistant, api: IthoWiFiApi) -> None:
        """Initialize the DemandFlow zones coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_demandflow_zones",
            update_interval=timedelta(seconds=UPDATE_INTERVAL_DEMANDFLOW_ZONES),
        )
        self.api = api
        self.ota_in_progress = False
        self.supported = True

    async def _async_fetch(self) -> dict[str, Any]:
        """Fetch the zones."""
        if self.ota_in_progress:
            return self.data or {}
        try:
            return await self.api.get_demandflow_zones() or {}
        except IthoWiFiNotFoundError:
            self.supported = False
            self.update_interval = None
            return {}
        except IthoWiFiConnectionError as err:
            raise UpdateFailed(f"Connection error: {err}") from err
        except IthoWiFiApiError as err:
            if self.data:
                _LOGGER.debug("%s: %s, keeping last data", self.name, err)
                return self.data
            raise UpdateFailed(f"DemandFlow zones error: {err}") from err


def demandflow_zones(data: dict[str, Any] | None, with_values: bool = True) -> list[dict[str, Any]]:
    """Zones from the last poll; with_values keeps only zones the unit reports a value for."""
    out: list[dict[str, Any]] = []
    for z in (data or {}).get("zones") or []:
        if not isinstance(z, dict) or not z.get("zone"):
            continue
        if with_values and not any(z.get(k) for k in ("co2", "valve", "flow", "rh")):
            continue
        out.append(z)
    return out


class IthoSettingsCoordinator(IthoCoordinator[dict[str, Any]]):
    """Polls the Itho settings the add-on has activated for writing (firmware 3.4.0-beta2).

    Data: {"settings_api": 0|1, "settings": {index: {index, label, current, minimum, maximum}}}.
    Each setting is one I2C read on the unit, so the interval is long and a failed single read
    keeps that setting's last values. Older firmware has no list: `supported = False`.
    """

    def __init__(self, hass: HomeAssistant, api: IthoWiFiApi) -> None:
        """Initialize the settings coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_settings",
            update_interval=timedelta(seconds=UPDATE_INTERVAL_SETTINGS),
        )
        self.api = api
        self.ota_in_progress = False
        self.supported = True

    async def _async_fetch(self) -> dict[str, Any]:
        """Fetch the activated list and the current value of every activated setting."""
        if self.ota_in_progress:
            return self.data or {}
        try:
            listing = await self.api.get_settings_activated()
        except IthoWiFiNotFoundError:
            self.supported = False
            self.update_interval = None
            return {}
        except IthoWiFiConnectionError as err:
            raise UpdateFailed(f"Connection error: {err}") from err
        except IthoWiFiApiError as err:
            # firmware before 3.4.0-beta2 answers "missing required parameter: index"
            if "index" in str(err):
                self.supported = False
                self.update_interval = None
                return {}
            raise UpdateFailed(f"Settings list error: {err}") from err

        previous = (self.data or {}).get("settings") or {}
        settings: dict[int, dict[str, Any]] = {}
        for item in listing.get("activated") or []:
            index = item.get("index")
            if index is None:
                continue
            index = int(index)
            try:
                settings[index] = await self.api.get_setting(index)
            except (IthoWiFiConnectionError, IthoWiFiApiError) as err:
                _LOGGER.debug("%s: setting %s not read: %s", self.name, index, err)
                if index in previous:
                    settings[index] = previous[index]
                else:
                    settings[index] = {"index": index, "label": item.get("label")}
        return {"settings_api": int(listing.get("settings_api", 0) or 0), "settings": settings}

    async def async_refresh_setting(self, index: int) -> None:
        """Re-read one setting after a write and notify the entities."""
        try:
            value = await self.api.get_setting(index)
        except (IthoWiFiConnectionError, IthoWiFiApiError):
            return
        data = dict(self.data or {})
        settings = dict(data.get("settings") or {})
        settings[index] = value
        data["settings"] = settings
        self.async_set_updated_data(data)


def configured_kwh_meters(data: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Return the configured meters keyed by id, empty when the feature is off."""
    if not data or int(data.get("enabled", 0) or 0) != 1:
        return {}
    return {
        mid: m
        for mid, m in (data.get("kwhmeters") or {}).items()
        if isinstance(m, dict) and m.get("configured", True)
    }
