## New features

- **Heat pump overview card.** The integration now ships a Lovelace card, `custom:itho-heatpump-card`, with the system overview of the add-on's landing page: ground source or outdoor unit, heat pump with compressor and element, house with room temperature and setpoint, hot water tank, the live temperatures, flows and pumps, the mode badge, the fault badge and the refrigerant and energy tiles. It is loaded by the integration, so there is nothing to install: pick **Itho heat pump** in the card picker, the first heat pump is used, or set `device_id` in YAML. Works for WPU 4G/5G and air to water heat pumps; values a unit does not report are left out.
- **Heat pump mode, compressor and element.** A **Mode** sensor with the text of the unit's status (Heating, Hot water, Cooling, ...) and **Compressor** and **Electric element** binary sensors, derived from the status the same way the landing page does.

## Changes

- **Heat pump sensor default.** A heat pump reports well over a hundred values. At setup only the ones of the system overview (the landing page and the card) are preselected now, about 25; all others stay available in the sensor list and in the options. Existing entries keep their selection.
- A status sensor deselected in the options is removed instead of staying behind as unavailable.

- Status sensors carry the add-on's status key as the `itho_key` attribute, which is how the card finds the values of a device.
- Entities a previous device type left behind on the room devices of an Autotemp are removed too.
