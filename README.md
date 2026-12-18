# IthoWiFi - Home Assistant Integration

Home Assistant integration for the [IthoWiFi add-on](https://github.com/arjenhiemstra/ithowifi), providing local control of Itho Daalderop ventilation units via the REST API.

## Features

- **Automatic discovery** of add-ons on your network (mDNS); a known add-on that gets a new IP address is updated automatically
- **Fan entity** with speed control and preset modes (low, medium, high, auto, autonight, away)
- **Sensors** dynamically created based on your device type (temperature, humidity, fan speed, CO2, bypass position, etc.)
- **Per-remote sensors** (opt-in, selectable in setup/options like the per-remote fans) for RF/virtual remotes that report data — a _receive_ remote (e.g. an RFT CO2) appears as its own sub-device with CO2, temperature, humidity, battery, last command and last-command-time sensors
- **Itho Spider thermostats** as climate entities (room temperature, setpoint, heating on/off). Discover the Spider on the add-on's RF devices page first (firmware 3.3.0 or newer); Home Assistant then offers it under **Settings** > **Repairs**, or select it in the options flow
- **RF kWh meters** (Itho/Klimaatgarant, add-on with RF module, firmware 3.4.0 or newer): every meter configured on the add-on's kWh meters page becomes its own sub-device with an energy sensor per counter (total increasing, usable in the Energy dashboard) and a last-reply time
- **Autotemp rooms** (firmware 3.4.0 or newer): every room the Autotemp has valves for becomes its own sub-device with temperature, setpoint and heating power, the valves as attributes, plus a **Room configuration warnings** diagnostic sensor on the add-on with the texts
- **Autotemp overview card** (firmware 3.4.0 or newer): the integration ships the Lovelace card `custom:itho-autotemp-card`, the same system overview as the add-on's landing page (heat source, one manifold per distributor with its valves, the rooms with temperature, setpoint and heating power). An Autotemp with sub distributors shows all of them in one card. See [Autotemp card](#autotemp-card)
- **HRU overview card**: the integration ships the Lovelace card `custom:itho-hru-card` for heat recovery units, the same system overview as the add-on's landing page (heat exchanger, the four air flows with their temperatures, fans, bypass, frost valve, calculated heat recovery). See [HRU card](#hru-card)
- **DemandFlow / QualityFlow overview card** (firmware 3.4.0-beta3 or newer): the Lovelace card `custom:itho-demandflow-card`, the same system overview as the add-on's landing page (fan unit, plenum, the twelve valves and their rooms with CO2, airflow and humidity). See [DemandFlow card](#demandflow-card)
- **Heat pump overview card** (WPU and air to water): the integration ships the Lovelace card `custom:itho-heatpump-card`, the same system overview as the add-on's landing page (source, heat pump, house and hot water tank with live values, mode and fault badges, refrigerant and energy tiles), drawn from the entities of the device. Add it from the card picker ("Itho heat pump") or in YAML, see [Heat pump card](#heat-pump-card)
- **Heat pump mode, compressor and element**: a **Mode** sensor (Heating, Hot water, Cooling, ...) and **Compressor** and **Electric element** binary sensors, derived from the status like the landing page does
- **Itho settings as numbers** (firmware 3.4.0-beta2 or newer): every setting index you activate under "Activate settings indexes" on the add-on (with the settings API on) becomes a number entity with the label, current value and range the unit reports. Writes go through the add-on, which checks the list and the range. Nothing to configure in Home Assistant, the add-on's list is the whitelist
- **Heat pump controls, experimental** (WPU, off by default, switch on under **Configure**): an **Outside temperature** number that feeds the unit an outside temperature (for units without an outdoor sensor, needs the settings API enabled on the add-on; decimals from firmware 3.4.0-beta2, older firmware rounds down to whole degrees), and **Low tariff**, **Block heating** and **Block cooling** switches that use the unit's manual operation. The thermostat shows a fault while manual operation is active and the unit ends it after its "Max manual operation time" setting
- **Heat pump faults** (WPU, firmware 3.4.0 or newer): a **Fault** problem binary sensor and a **Current fault** text sensor with the decoded fault texts; the active and reported fault lists (code and text) are attributes of both
- **Diagnostic sensors** for error codes, operation hours, startup counter, and more
- **Timer buttons** for timer1, timer2, timer3 (cook30/cook60 for DemandFlow/QualityFlow devices)
- **Timer with a free duration** (firmware 3.4.0 or newer): a **Timer duration** number and a **Start timer** button on the device, and the `itho_wifi.set_timer` action for automations, 1 to 255 minutes on any fan entity
- **Fan demand slider** for direct speed control (not on a DemandFlow: its remote has no demand, medium or auto, so those controls are left out)
- **Reboot button**
- **Sensor selection** during setup — choose which sensors and diagnostics to include; a heat pump preselects the values of the system overview, the rest stays available
- **Options flow** to change sensor selection after setup

## Heat pump card

The card is loaded by the integration itself, nothing to install. In the dashboard editor pick **Itho heat pump** from the card list, or add it in YAML:

```yaml
type: custom:itho-heatpump-card
device_id: <device id of the add-on>   # optional, the first heat pump is used otherwise
title: Heat pump                        # optional
tiles: true                             # optional, hide the refrigerant and energy tiles with false
animation: true                         # optional, false gives a still drawing
```

The card reads the status sensors of the device, so keep them selected in the integration options (they are selected by default). Values the unit does not report are left out, the same way as on the add-on's landing page.

The heat pump, HRU and DemandFlow cards have a visual editor with the same options. Their animations pause while the card is out of view, while the dashboard is scrolled and when the device asks for reduced motion, because a running animation costs a phone noticeable effort. Switch **Animate** off in the card editor (or `animation: false`) for a drawing that never moves.

## Autotemp card

Also loaded by the integration itself. Pick **Itho Autotemp** from the card list, or add it in YAML:

```yaml
type: custom:itho-autotemp-card
entity: sensor.itho_autotemp_system_overview   # optional, the first Autotemp is used otherwise
title: Autotemp                                 # optional
```

The card needs only the **System overview** diagnostic sensor of the add-on, which carries the distributors, the rooms and the live values as attributes (not recorded in the history). It does not depend on the sensor selection. A master Autotemp with sub distributors is one device: every distributor gets its own manifold row. Valve positions after the last valve in use are left out, so a small system gives a narrow drawing. The room names are the names given on the add-on's landing page.

## HRU card

Also loaded by the integration itself. Pick **Itho heat recovery unit** from the card list, or add it in YAML:

```yaml
type: custom:itho-hru-card
entity: sensor.itho_hru_350_system_overview   # optional, the first heat recovery unit is used otherwise
title: Heat recovery unit                      # optional
tiles: true                                    # optional, false hides the tiles below the drawing
animation: true                                # optional, false gives a still drawing
```

The card needs only the **System overview** diagnostic sensor of the add-on (values as attributes, not recorded in the history), so it does not depend on the sensor selection. Parts the unit does not report are left out. The heat recovery percentage is calculated from the outdoor, supply and extract temperatures and is shown only with the bypass closed and at least 3 degrees between inside and outside.

A heat recovery unit the add-on reaches over RF only (RF standalone: HRU 400, Orcon heat recovery units) gets the same card, drawn from the RF status of the chosen RF source. The sensor is created when that source reports a supply temperature; reload the integration when the unit was not heard yet at startup.

## DemandFlow card

Also loaded by the integration itself. Pick **Itho DemandFlow / QualityFlow** from the card list, or add it in YAML:

```yaml
type: custom:itho-demandflow-card
entity: sensor.itho_demandflow_system_overview   # optional, the first DemandFlow is used otherwise
title: DemandFlow / QualityFlow                   # optional
unused_zones: true                                # optional, false hides the zones without values
animation: true                                   # optional, false gives a still drawing
```

The card needs only the **System overview** diagnostic sensor of the add-on (zones and values as attributes, not recorded in the history). Zone names are the names given on the add-on's landing page, or the unit's own zone names. The CO2 value is green below 800 ppm, orange below 1200 ppm and red above.

## Requirements

- [IthoWiFi add-on](https://github.com/arjenhiemstra/ithowifi) firmware **v3.0.0-beta1** or newer (REST API v2 required)
- The add-on must be reachable on your local network

## Installation

### Marketplace (Home Assistant 2026.11 or newer, recommended)

Since Home Assistant 2026.11 HACS is built in as the **Marketplace** (**Settings** > **Marketplace**). The first time you open it, accept the warning and connect your GitHub account when asked.

1. Go to **Settings** > **Marketplace**
2. Click **Add from link** (top right)
3. Enter `arjenhiemstra/ithowifi-ha-integration` and click **Add** (choose type **Integration** if asked)
4. Select **IthoWiFi** in the list and click **Install**, then confirm the version
5. Restart Home Assistant if the Marketplace asks for it

If you installed this integration through HACS before, the Marketplace takes it over during the update, including updates.

### HACS (Home Assistant 2026.10 or older)

1. Open HACS in Home Assistant
2. Go to **Integrations**
3. Click the three-dot menu (top right) and select **Custom repositories**
4. Add `arjenhiemstra/ithowifi-ha-integration` with category **Integration**
5. Click **Add**, then find **IthoWiFi** and click **Download**
6. Restart Home Assistant

### Manual

1. Copy the `custom_components/itho_wifi` folder to your Home Assistant `config/custom_components/` directory
2. Restart Home Assistant

## Configuration

Home Assistant finds add-ons on your network by itself: they show up under **Discovered** on **Settings** > **Devices & Services**. Click **Add** and continue with step 4 below. Add-ons with the default `nrg-itho-*` host name are found with any firmware; firmware 3.3.0-beta10 or newer is also found with another host name.

To add an add-on by hand:

1. Go to **Settings** > **Devices & Services** > **Add Integration**
2. Search for **IthoWiFi**
3. Enter the IP address or hostname of your IthoWiFi add-on
4. Optionally enter credentials (only needed if API security is enabled on the device)
5. Select which sensors and diagnostic items to include
6. Click **Submit**

Sensor selection can be changed later via **Configure** on the integration card.

## Supported devices

This integration works with all Itho Daalderop ventilation units supported by the IthoWiFi add-on, including:

- CVE ECO 2
- CVE ECO RFT
- CVE-S ECO / PAK / Optima / CO2
- HRU ECO 150 / 200 / 250 / 300 / 350
- HRU ECO LE / HE / LP / HP BAL
- HRU 3 (3) and HRU 3 (2)
- HRU 300V / 375V / 400 R
- DemandFlow / QualityFlow
- WPU 4G / 5G

Sensors are created dynamically based on what your specific device reports, so different device types automatically get the appropriate entities.

## How it works

This integration communicates with the IthoWiFi add-on over your local network using the REST API v2. No MQTT broker or cloud connection is required. The add-on polls the device every 10 seconds for status updates and every 5 minutes for device information.

## Troubleshooting

- **Cannot connect**: Verify the IP address and that the device is reachable from your HA instance
- **Authentication failed**: Check that username/password match the API security settings on the device
- **Missing sensors**: Some sensors only appear for specific device types. Use the **Configure** button to review available sensors.

## License

This project is licensed under the GPL-3.0 license. See the [LICENSE](LICENSE) file for details.
